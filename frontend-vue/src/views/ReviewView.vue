<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { apiError, http } from '../api/client'
import { ensurePropositionOffsets } from '../utils/charIndex'
import { taskStatusLabel, taskStatusTagType } from '../utils/status'

type Task = { task_id: number; name: string; document_content: string; status: string }
type MarkedProposition = { text: string; type_code: string; subtype_code?: string; char_start?: number; char_end?: number }
type AnnotationPayload = { propositions: MarkedProposition[]; relations: unknown[] }
type Annotation = { annotation_id: number; user_id: number; payload: AnnotationPayload }
const route = useRoute()
const tasks = ref<Task[]>([])
const activeTask = ref<Task | null>(null)
const annotations = ref<Annotation[]>([])
const selectedId = ref<number | null>(null)
const payloadText = ref('')
const expertNote = ref('')
const error = ref('')
const busy = ref(false)
const current = computed(() => annotations.value.find((item) => item.annotation_id === selectedId.value))
function propositionDiffers(annotation: Annotation, index: number) {
  const proposition = annotation.payload.propositions[index]
  return annotations.value.some((other) => {
    if (other.annotation_id === annotation.annotation_id) return false
    const compared = other.payload.propositions[index]
    return !compared || compared.text !== proposition?.text || compared.type_code !== proposition?.type_code || compared.subtype_code !== proposition?.subtype_code
  })
}
async function loadTasks() {
  try {
    tasks.value = (await http.get<Task[]>('/review/tasks')).data
    const queryId = Number(route.query.task)
    const task = tasks.value.find((item) => item.task_id === queryId) ?? tasks.value[0]
    if (task) await openTask(task)
  } catch (reason) { error.value = String(apiError(reason)) }
}
async function openTask(task: Task) {
  activeTask.value = task
  error.value = ''
  try {
    const data = (await http.get(`/review/task/${task.task_id}`)).data
    if (activeTask.value?.task_id !== task.task_id) return // 连续切换任务时丢弃过期响应
    const normalize = (payload: { propositions?: MarkedProposition[]; relations?: unknown[] } | null | undefined) => ({
      ...payload,
      propositions: ensurePropositionOffsets(payload?.propositions ?? [], task.document_content),
      relations: payload?.relations ?? [],
    })
    annotations.value = data.annotations.map((annotation: Annotation) => ({
      ...annotation,
      payload: normalize(annotation.payload) as AnnotationPayload,
    }))
    expertNote.value = data.final?.expert_note ?? ''
    const source = data.final?.payload ? normalize(data.final.payload) as AnnotationPayload : annotations.value[0]?.payload ?? { propositions: [], relations: [] }
    selectedId.value = data.final ? null : annotations.value[0]?.annotation_id ?? null
    payloadText.value = JSON.stringify(source, null, 2)
  } catch (reason) { error.value = String(apiError(reason)) }
}
function choose(annotation: Annotation) { selectedId.value = annotation.annotation_id; payloadText.value = JSON.stringify(annotation.payload, null, 2) }
/** 校验并规范化终版 JSON 文本；返回规范化后的载荷或可读错误。 */
function parseFinalPayload(documentContent: string): { payload?: AnnotationPayload; error?: string } {
  let parsed: unknown
  try { parsed = JSON.parse(payloadText.value) } catch { return { error: '终版 JSON 格式无效，请检查括号与引号' } }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return { error: '终版 JSON 必须是对象，例如 {"propositions": [], "relations": []}' }
  }
  const edited = parsed as { propositions?: unknown; relations?: unknown }
  if (edited.propositions !== undefined && !Array.isArray(edited.propositions)) {
    return { error: '终版 JSON 中 propositions 必须是数组' }
  }
  if (edited.relations !== undefined && !Array.isArray(edited.relations)) {
    return { error: '终版 JSON 中 relations 必须是数组' }
  }
  const propositions = edited.propositions ?? []
  if (propositions.some((item) => !item || typeof item !== 'object')) {
    return { error: '终版 JSON 中每个要素必须是对象（至少包含 text 与 type_code）' }
  }
  return {
    payload: {
      propositions: ensurePropositionOffsets(propositions as MarkedProposition[], documentContent),
      relations: (edited.relations ?? []) as unknown[],
    },
  }
}
async function finalize() {
  if (!activeTask.value || busy.value) return
  busy.value = true
  error.value = ''
  try {
    const parsed = parseFinalPayload(activeTask.value.document_content)
    if (!parsed.payload) {
      error.value = parsed.error ?? '终版 JSON 无效'
      ElMessage.error(error.value)
      return
    }
    const result = await http.post(`/review/task/${activeTask.value.task_id}/final`, {
      source_annotation_id: selectedId.value,
      payload: parsed.payload,
      expert_note: expertNote.value,
    })
    activeTask.value.status = result.data.status
    ElMessage.success('终版已入库')
    await openTask(activeTask.value)
  } catch (reason) {
    const message = String(apiError(reason))
    error.value = message
    ElMessage.error(message)
  } finally { busy.value = false }
}
onMounted(loadTasks)
// 同一个 /review 路由下仅 query.task 变化时组件会被复用，需同步切换任务
watch(() => route.query.task, (value) => {
  const id = Number(value)
  const task = tasks.value.find((item) => item.task_id === id)
  if (task && task.task_id !== activeTask.value?.task_id) void openTask(task)
})
</script>

<template>
  <div class="page-column review-page">
    <div class="page-heading"><div><span class="section-label">CONFLICT RESOLUTION</span><h1>冲突裁定</h1><p>需要附加裁定权限且任务已分配当前账号，服务端才会返回该任务的标注版本。</p></div><el-tag type="warning" effect="plain">review_permit</el-tag></div>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <div class="review-layout"><aside class="surface review-queue"><div class="surface-heading"><div><span class="surface-index">QUEUE</span><h2>待裁任务</h2></div><span class="muted">{{ tasks.length }}</span></div><button v-for="task in tasks" :key="task.task_id" class="queue-item" :class="{ active: task.task_id === activeTask?.task_id }" @click="openTask(task)"><b>{{ task.name }}</b><small>#{{ task.task_id }} · {{ taskStatusLabel(task.status) }}</small></button><el-empty v-if="!tasks.length" description="当前没有分配给您的裁定任务" :image-size="60"/></aside>
      <section v-if="activeTask" class="review-detail"><div class="surface"><div class="surface-heading"><div><span class="surface-index">SOURCE</span><h2>{{ activeTask.name }}</h2></div><div class="heading-tags"><el-tag :type="taskStatusTagType(activeTask.status)" effect="plain">{{ taskStatusLabel(activeTask.status) }}</el-tag><el-tag effect="plain">原文</el-tag></div></div><p class="review-source">{{ activeTask.document_content }}</p></div>
        <div class="review-compare"><section class="surface version-list"><div class="surface-heading"><div><span class="surface-index">VERSIONS</span><h2>标注版本</h2></div><span class="muted">{{ annotations.length }} 份</span></div><button v-for="(annotation, index) in annotations" :key="annotation.annotation_id" class="version-choice" :class="{ chosen: selectedId === annotation.annotation_id }" @click="choose(annotation)"><span>版本 {{ index + 1 }}</span><small>账号 #{{ annotation.user_id }} · {{ annotation.payload.propositions?.length ?? 0 }} 命题</small><span v-if="selectedId === annotation.annotation_id" class="chosen-mark">已选</span></button><el-empty v-if="!annotations.length" description="尚无标注版本" :image-size="52"/></section>
          <section class="surface final-editor"><div class="surface-heading"><div><span class="surface-index">FINAL VERSION</span><h2>最终定稿编辑器</h2></div><el-button v-if="current" link type="primary" @click="payloadText = JSON.stringify(current.payload, null, 2)">载入所选版本</el-button></div><el-input v-model="payloadText" type="textarea" :rows="16" spellcheck="false" class="json-editor"/><el-form-item label="专家备注" class="note-field"><el-input v-model="expertNote" type="textarea" :rows="3" placeholder="记录冲突判断依据与最终采纳理由" /></el-form-item><div class="final-actions"><span class="muted">修改载荷会在提交前由服务端验证</span><el-button type="primary" :loading="busy" @click="finalize">确认终版入库</el-button></div></section>
        </div>
        <section v-if="annotations.length" class="surface compare-surface"><div class="surface-heading"><div><span class="surface-index">SIDE BY SIDE</span><h2>版本差异对照</h2></div><span class="muted">不同文本或标签已高亮</span></div><div class="diff-columns"><article v-for="(annotation, annotationIndex) in annotations" :key="annotation.annotation_id" class="diff-version"><header><b>版本 {{ annotationIndex + 1 }}</b><small>账号 #{{ annotation.user_id }}</small></header><div v-for="(proposition, index) in annotation.payload.propositions" :key="index" class="diff-proposition" :class="{ 'diff-highlight': propositionDiffers(annotation, index) }"><span>P{{ index + 1 }}</span><div>{{ proposition.text }}<small>{{ proposition.type_code }}{{ proposition.subtype_code ? ` · ${proposition.subtype_code}` : '' }}</small></div></div><p v-if="!annotation.payload.propositions.length" class="muted">此版本尚无命题</p></article></div></section>
      </section><el-empty v-else description="选择左侧裁定任务" />
    </div>
  </div>
</template>

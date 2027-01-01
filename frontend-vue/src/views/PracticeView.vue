<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { apiError, http } from '../api/client'
import { GM_SUBTYPES, LABELS, SM_SUBTYPES } from '../constants/taxonomy'
import {
  buildHighlightSegments, ensurePropositionOffsets, isValidRange,
  locateText, selectionCodePointRange, trimRange,
} from '../utils/charIndex'

interface Proposition { text: string; type_code: string; subtype_code?: string; char_start?: number; char_end?: number }
type PracticeCase = { case_id: number; title: string; document_content: string }
const cases = ref<PracticeCase[]>([])
const activeId = ref<number | null>(null)
const activeCase = ref<PracticeCase | null>(null)
const props = ref<Proposition[]>([])
const standardAnswer = ref<Proposition[]>([])
const selectedText = ref('')
const selectedRange = ref<{ start: number; end: number } | null>(null)
const activePropIndex = ref<number | null>(null)
const sourceEl = ref<HTMLElement | null>(null)
const label = ref('SF')
const subtype = ref('')
const submitted = ref(false)
const error = ref('')
const loading = ref(false)
const labels = LABELS
const sourceSegments = computed(() => buildHighlightSegments(activeCase.value?.document_content ?? '', props.value))
const sameProposition = (left: Proposition, right: Proposition) =>
  left.text === right.text && left.type_code === right.type_code && (left.subtype_code ?? '') === (right.subtype_code ?? '')
// 以标准答案为准统计命中数：学生重复添加同一文本不会让匹配数超过答案总数
const matchCount = computed(() => standardAnswer.value.filter((answer) => props.value.some((prop) => sameProposition(prop, answer))).length)

watch(label, (code) => {
  if (code === 'GM') {
    subtype.value = GM_SUBTYPES.some((item) => item.code === subtype.value) ? subtype.value : GM_SUBTYPES[0]?.code ?? ''
  } else if (code === 'SM') {
    subtype.value = SM_SUBTYPES.some((item) => item.code === subtype.value) ? subtype.value : ''
  } else {
    subtype.value = ''
  }
})

async function loadCases() {
  try { cases.value = (await http.get<PracticeCase[]>('/practice/cases')).data; if (cases.value[0]) await openCase(cases.value[0].case_id) }
  catch (reason) { error.value = String(apiError(reason)) }
}
async function openCase(id: number) {
  activeId.value = id
  activeCase.value = null
  props.value = []
  submitted.value = false
  standardAnswer.value = []
  selectedText.value = ''
  selectedRange.value = null
  activePropIndex.value = null
  error.value = ''
  try {
    const data = (await http.get(`/practice/case/${id}`)).data
    if (activeId.value !== id) return // 连续切换案例时丢弃过期响应
    activeCase.value = data
    props.value = ensurePropositionOffsets(data.payload.propositions ?? [], data.document_content)
    submitted.value = data.submitted
    standardAnswer.value = ensurePropositionOffsets(data.standard_answer?.propositions ?? [], data.document_content)
  } catch (reason) { if (activeId.value === id) error.value = String(apiError(reason)) }
}
function resolveRange(text: string): { start: number; end: number } | null {
  const documentContent = activeCase.value?.document_content ?? ''
  const current = selectedRange.value
  if (current && isValidRange(documentContent, { text, char_start: current.start, char_end: current.end })) return current
  if (current) {
    const near = locateText(documentContent, text, current.start)
    if (near) return near
  }
  return locateText(documentContent, text)
}
function addProp() {
  if (submitted.value) return
  const text = selectedText.value.trim()
  if (!text) return
  const range = resolveRange(text)
  if (!range) { error.value = '要素文本必须来自练习原文，请重新拖选'; return }
  error.value = ''
  let sub: string | undefined
  if (label.value === 'GM') sub = subtype.value || GM_SUBTYPES[0]?.code
  else if (label.value === 'SM' && subtype.value === 'SM-C') sub = 'SM-C'
  const proposition: Proposition = { text, type_code: label.value, char_start: range.start, char_end: range.end }
  if (sub) proposition.subtype_code = sub
  const insertAt = props.value.findIndex((item) => (item.char_start ?? Number.MAX_SAFE_INTEGER) > range.start)
  const index = insertAt === -1 ? props.value.length : insertAt
  props.value.splice(index, 0, proposition)
  selectedText.value = ''
  selectedRange.value = null
  focusProp(index)
}
function removeProp(index: number) {
  if (submitted.value) return
  props.value.splice(index, 1)
  activePropIndex.value = null
}
async function putPractice(list: Proposition[], submit: boolean) {
  if (!activeId.value) return null
  const caseId = activeId.value
  loading.value = true
  error.value = ''
  try {
    return (await http.put(`/practice/case/${caseId}`, { payload: { propositions: list, relations: [] }, submitted: submit })).data
  } catch (reason) {
    const message = String(apiError(reason))
    error.value = message
    ElMessage.error(message)
    return null
  } finally { loading.value = false }
}
async function save(submit = false) {
  if (submitted.value) return
  const data = await putPractice(props.value, submit)
  if (!data) return
  submitted.value = submit
  if (submit) {
    standardAnswer.value = ensurePropositionOffsets(data.standard_answer?.propositions ?? [], activeCase.value?.document_content ?? '')
    ElMessage.success('练习已提交，标准答案已显示')
  } else {
    ElMessage.success('草稿已保存')
  }
}
async function resetPractice() {
  if (loading.value) return
  try {
    await ElMessageBox.confirm('重新练习将清空当前作答并重新显示空白练习，确认继续？', '重新练习', {
      confirmButtonText: '清空并重新练习', cancelButtonText: '取消', type: 'warning',
    })
  } catch {
    return
  }
  const data = await putPractice([], false)
  if (!data) return
  props.value = []
  submitted.value = false
  standardAnswer.value = []
  selectedText.value = ''
  selectedRange.value = null
  activePropIndex.value = null
  ElMessage.success('已重置，可重新作答')
}
function captureSelection() {
  if (submitted.value || !sourceEl.value) return
  const range = selectionCodePointRange(sourceEl.value)
  if (!range) return
  const trimmed = trimRange(sourceEl.value.textContent ?? '', range)
  if (!trimmed) return
  selectedText.value = trimmed.text
  selectedRange.value = { start: trimmed.start, end: trimmed.end }
}
function focusProp(index: number) {
  activePropIndex.value = index
  nextTick(() => {
    const target = sourceEl.value?.querySelector(`[data-prop~="${index}"]`) as HTMLElement | null
    target?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  })
}
onMounted(loadCases)
</script>

<template>
  <div class="page-column practice-page">
    <div class="page-heading"><div><span class="section-label">ISOLATED PRACTICE</span><h1>学生练习</h1><p>练习数据使用独立数据表，不会进入正式标注、裁定或导出流程。</p></div><el-tag type="success" effect="plain">practice_drafts</el-tag></div>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <div class="practice-case-tabs"><el-button v-for="item in cases" :key="item.case_id" :type="activeId === item.case_id ? 'primary' : 'default'" plain @click="openCase(item.case_id)">{{ item.title }}</el-button></div>
    <div v-if="activeCase" class="practice-grid">
      <section class="surface">
        <div class="surface-heading"><div><span class="surface-index">CASE</span><h2>{{ activeCase.title }}</h2></div><el-tag v-if="submitted" type="success" effect="plain">已提交 · 只读</el-tag><el-tag v-else effect="plain">字符偏移已记录</el-tag></div>
        <article ref="sourceEl" class="practice-original" @mouseup="captureSelection"><span v-for="(seg, segIndex) in sourceSegments" :key="segIndex" :class="{ 'prop-highlight': seg.indices.length > 0, 'prop-highlight-active': activePropIndex !== null && seg.indices.includes(activePropIndex) }" :data-label="seg.indices.length ? seg.indices.map((i) => `P${i + 1}`).join(' ') : undefined" :data-prop="seg.indices.length ? seg.indices.join(' ') : undefined">{{ seg.text }}</span></article>
        <template v-if="!submitted">
          <el-input v-model="selectedText" placeholder="在原文中拖选片段，或输入与原文一致的命题文本" />
          <div class="practice-controls"><el-select v-model="label"><el-option v-for="item in labels" :key="item.code" :label="`${item.code} · ${item.name}`" :value="item.code"/></el-select><el-select v-if="label === 'GM'" v-model="subtype"><el-option v-for="item in GM_SUBTYPES" :key="item.code" :label="`${item.code} · ${item.name}`" :value="item.code"/></el-select><el-select v-else-if="label === 'SM'" v-model="subtype"><el-option label="SM · 普通个别规范判断" value="" /><el-option v-for="item in SM_SUBTYPES" :key="item.code" :label="`${item.code} · ${item.name}`" :value="item.code"/></el-select><el-button type="primary" :disabled="!selectedText.trim()" @click="addProp">添加要素</el-button></div>
        </template>
        <div class="practice-prop-list"><div v-for="(prop, index) in props" :key="`${prop.text}-${index}`" class="practice-prop-row" :class="{ 'active-row': activePropIndex === index }" @click="focusProp(index)"><span>P{{ index + 1 }}</span><b>{{ prop.type_code }}{{ prop.subtype_code ? ` · ${prop.subtype_code}` : '' }}</b><p>{{ prop.text }}</p><el-button v-if="!submitted" link type="danger" @click.stop="removeProp(index)">删除</el-button></div><el-empty v-if="!props.length" :description="submitted ? '本次未添加要素' : '拖选原文并选择标签后添加要素'" :image-size="52"/></div>
        <template v-if="!submitted">
          <el-button type="primary" :loading="loading" :disabled="!props.length" @click="save(true)">提交练习并比对</el-button>
          <el-button :loading="loading" @click="save(false)">保存草稿</el-button>
        </template>
        <template v-else>
          <el-button :loading="loading" @click="resetPractice">重新练习</el-button>
        </template>
      </section>
      <section class="surface">
        <div class="surface-heading"><div><span class="surface-index">REFERENCE</span><h2>标准答案</h2></div><el-tag v-if="submitted" type="success" effect="plain">匹配 {{ matchCount }} / {{ standardAnswer.length }}</el-tag><el-tag v-else effect="plain">提交后显示</el-tag></div>
        <div v-if="submitted" class="answer-list"><div v-for="(answer, index) in standardAnswer" :key="index" class="answer-row" :class="{ matched: props.some((prop) => sameProposition(prop, answer)) }"><span>P{{ index + 1 }}</span><b>{{ answer.type_code }}{{ answer.subtype_code ? ` · ${answer.subtype_code}` : '' }}</b><p>{{ answer.text }}</p></div><el-empty v-if="!standardAnswer.length" description="本案例暂无标准答案" :image-size="52"/></div>
        <el-empty v-else description="完成标注后提交练习查看标准答案"/>
        <p class="isolation-note">草稿与答案仅限当前学生账号读取；提交后可点击「重新练习」清空作答重新开始。</p>
      </section>
    </div>
  </div>
</template>

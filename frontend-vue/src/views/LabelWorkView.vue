<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { apiError, http } from '../api/client'

interface Proposition { text: string; type_code: string; subtype_code?: string }
type RelationArg = number | Relation
interface Relation { type: string; args: RelationArg[] }
interface Payload { propositions: Proposition[]; relations: Relation[] }
interface Task { task_id: number; name: string; document_content: string }
const route = useRoute()
const taskId = Number(route.params.taskId)
const task = ref<Task | null>(null)
const payload = reactive<Payload>({ propositions: [], relations: [] })
const submitted = ref(false)
const selectedText = ref('')
const typeCode = ref('SF')
const subtypeCode = ref('GM-L')
const fromIndex = ref('p:0')
const toIndex = ref('p:1')
const relationType = ref('S')
const busy = ref(false)
const error = ref('')
const savedAt = ref('')
const widths = reactive({ left: 48, top: 52 })
const undoStack = ref<string[]>([])
const redoStack = ref<string[]>([])
const graphNodes = ref<{ x: number; y: number }[]>([])
const formatRelation = (relation: Relation): string => `${relation.type}(${relation.args.map((arg) => typeof arg === 'number' ? `P${arg + 1}` : formatRelation(arg)).join(',')})`
const expression = computed(() => payload.relations.map(formatRelation).join('　'))
const graphRelations = computed(() => payload.relations.map((relation) => {
  const indexes: number[] = []
  const collect = (item: RelationArg) => typeof item === 'number' ? indexes.push(item) : item.args.forEach(collect)
  relation.args.forEach(collect)
  return { type: relation.type, from: graphNodes.value[indexes[0]], to: graphNodes.value[indexes[indexes.length - 1]] }
}).filter((relation) => relation.from && relation.to))
const labels = [
  { code: 'SF', title: 'SF', name: '个别事实判断' }, { code: 'GF', title: 'GF', name: '一般事实判断' },
  { code: 'SM', title: 'SM', name: '个别规范判断' }, { code: 'GM', title: 'GM', name: '一般规范判断' },
  { code: 'IS', title: 'IS', name: '争议焦点' }, { code: 'AS', title: 'AS', name: '态度声明' },
  { code: 'SS', title: 'SS', name: '总结性陈述' }, { code: 'JG', title: 'JG', name: '判决依据' },
  { code: 'JD', title: 'JD', name: '判决结果' }, { code: 'Non-O', title: 'Non-O', name: '其它非论证成分' },
]
const relNames: Record<string, string> = { S: '支持', A: '反对', J: '组合', M: '匹配', I: '同一' }
function remember() { undoStack.value.push(JSON.stringify(payload)); if (undoStack.value.length > 50) undoStack.value.shift(); redoStack.value = [] }
function restore(json: string) { const state = JSON.parse(json) as Payload; payload.propositions = state.propositions; payload.relations = state.relations; syncNodes() }
function undo() { const previous = undoStack.value.pop(); if (!previous) return; redoStack.value.push(JSON.stringify(payload)); restore(previous) }
function redo() { const next = redoStack.value.pop(); if (!next) return; undoStack.value.push(JSON.stringify(payload)); restore(next) }
function syncNodes() { graphNodes.value = payload.propositions.map((_, index) => graphNodes.value[index] ?? ({ x: 90 + (index % 3) * 210, y: 80 + Math.floor(index / 3) * 125 })) }
async function load() {
  try {
    const response = await http.get(`/label/task/${taskId}`)
    task.value = response.data.task
    payload.propositions = response.data.payload.propositions ?? []
    payload.relations = response.data.payload.relations ?? []
    submitted.value = response.data.submitted
    syncNodes()
  } catch (reason) { error.value = String(apiError(reason)) }
}
function addProp() {
  if (!selectedText.value.trim()) return
  remember()
  payload.propositions.push({ text: selectedText.value.trim(), type_code: typeCode.value, ...(typeCode.value === 'GM' ? { subtype_code: subtypeCode.value } : {}) })
  selectedText.value = ''
  syncNodes()
}
function removeProp(index: number) {
  remember()
  payload.propositions.splice(index, 1)
  const remap = (relation: Relation): Relation | null => {
    const args = relation.args.map((arg): RelationArg | null => {
      if (typeof arg !== 'number') return remap(arg)
      if (arg === index) return null
      return arg > index ? arg - 1 : arg
    })
    if (args.some((arg) => arg === null)) return null
    return { type: relation.type, args: args as RelationArg[] }
  }
  payload.relations = payload.relations.map(remap).filter((relation): relation is Relation => relation !== null)
  syncNodes()
}
function addRelation() {
  const resolve = (value: string): RelationArg => {
    const [kind, rawIndex] = value.split(':')
    const index = Number(rawIndex)
    return kind === 'r' ? JSON.parse(JSON.stringify(payload.relations[index])) as Relation : index
  }
  if (fromIndex.value === toIndex.value || payload.propositions.length < 2) return
  remember()
  payload.relations.push({ type: relationType.value, args: [resolve(fromIndex.value), resolve(toIndex.value)] })
}
function removeRelation(index: number) {
  remember()
  payload.relations.splice(index, 1)
}
async function save(submit = false) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await http.put(`/label/task/${taskId}`, { payload: { propositions: payload.propositions, relations: payload.relations }, submitted: submit })
    submitted.value = submit
    savedAt.value = new Date().toLocaleTimeString()
  } catch (reason) { error.value = String(apiError(reason)) } finally { busy.value = false }
}
let dragAxis: 'x' | 'y' | null = null
function startResize(axis: 'x' | 'y', event: PointerEvent) {
  dragAxis = axis
  const origin = axis === 'x' ? event.clientX : event.clientY
  const start = axis === 'x' ? widths.left : widths.top
  const move = (next: PointerEvent) => {
    if (!dragAxis) return
    const bounds = document.querySelector('.label-workbench')?.getBoundingClientRect()
    if (!bounds) return
    const size = axis === 'x' ? bounds.width : bounds.height
    const offset = axis === 'x' ? next.clientX - origin : next.clientY - origin
    const value = Math.max(25, Math.min(75, start + offset / size * 100))
    if (axis === 'x') widths.left = value
    else widths.top = value
  }
  const stop = () => { dragAxis = null; window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', stop) }
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', stop)
}
function beginNodeDrag(index: number, event: PointerEvent) {
  const svg = event.currentTarget as SVGElement
  const bounds = svg.ownerSVGElement?.getBoundingClientRect()
  if (!bounds) return
  const startX = event.clientX
  const startY = event.clientY
  const origin = { ...graphNodes.value[index] }
  const move = (next: PointerEvent) => {
    graphNodes.value[index] = { x: Math.max(55, origin.x + next.clientX - startX), y: Math.max(40, origin.y + next.clientY - startY) }
  }
  const stop = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', stop) }
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', stop)
}
function captureSelection() { selectedText.value = window.getSelection()?.toString().trim() ?? '' }
onMounted(load)
</script>

<template>
  <div class="label-page">
    <div class="page-heading compact-heading"><div><span class="section-label">ANNOTATION WORKSPACE</span><h1>{{ task?.name || '标注作业' }}</h1></div><div class="work-actions"><span class="save-caption">{{ submitted ? '已提交 · 只读' : savedAt ? `已保存 ${savedAt}` : '未保存' }}</span><el-button @click="undo" :disabled="submitted || !undoStack.length">撤销</el-button><el-button @click="redo" :disabled="submitted || !redoStack.length">重做</el-button><el-button v-if="!submitted" @click="save(false)" :loading="busy">保存草稿</el-button><el-button v-if="!submitted" type="primary" @click="save(true)" :loading="busy">提交标注</el-button></div></div>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <div class="label-workbench" :style="{ '--left-width': `${widths.left}%`, '--top-height': `${widths.top}%` }">
      <section class="work-pane source-pane"><header class="pane-header"><div><small>01 / SOURCE</small><h2>裁判理由原文</h2></div><el-tag effect="plain">{{ submitted ? '已提交只读' : '拖选文本以生成命题' }}</el-tag></header><article class="source-scroll" @mouseup="captureSelection">{{ task?.document_content }}</article><div v-if="!submitted" class="select-tools"><el-input v-model="selectedText" placeholder="选中文本会填入此处，也可手动编辑" /><el-select v-model="typeCode" class="type-select"><el-option v-for="item in labels" :key="item.code" :label="`${item.title} · ${item.name}`" :value="item.code" /></el-select><el-select v-if="typeCode === 'GM'" v-model="subtypeCode" class="subtype-select"><el-option v-for="item in ['GM-L','GM-I','GM-U','GM-M','GM-O']" :key="item" :label="item" :value="item" /></el-select><el-button type="primary" :disabled="!selectedText.trim()" @click="addProp">＋ 命题</el-button></div><div class="taxonomy-strip"><span v-for="item in labels" :key="item.code"><b>{{ item.title }}</b>{{ item.name }}</span></div></section>
      <div class="resize-bar vertical" role="separator" aria-label="调整左右区域" @pointerdown="startResize('x', $event)" />
      <section class="work-pane relation-pane"><header class="pane-header"><div><small>03 / RELATION</small><h2>关系操作</h2></div><span class="relation-hint">S 支持 · A 反对 · J 组合 · M 匹配 · I 同一</span></header><div v-if="!submitted" class="relation-form"><el-select v-model="fromIndex" placeholder="命题 / 子关系 A"><el-option v-for="(prop, index) in payload.propositions" :key="`p-${index}`" :label="`P${index + 1} · ${prop.text.slice(0, 16)}`" :value="`p:${index}`"/><el-option v-for="(relation, index) in payload.relations" :key="`r-${index}`" :label="`R${index + 1} · ${formatRelation(relation)}`" :value="`r:${index}`"/></el-select><el-select v-model="relationType" class="relation-type"><el-option v-for="(name, code) in relNames" :key="code" :label="`${code} ${name}`" :value="code" /></el-select><el-select v-model="toIndex" placeholder="命题 / 子关系 B"><el-option v-for="(prop, index) in payload.propositions" :key="`p-${index}`" :label="`P${index + 1} · ${prop.text.slice(0, 16)}`" :value="`p:${index}`"/><el-option v-for="(relation, index) in payload.relations" :key="`r-${index}`" :label="`R${index + 1} · ${formatRelation(relation)}`" :value="`r:${index}`"/></el-select><el-button type="primary" plain @click="addRelation">建立关系</el-button></div><div class="expression-title">关系表达式 · 可引用前序关系形成嵌套</div><div v-if="payload.relations.length" class="expression-list"><div v-for="(relation, index) in payload.relations" :key="index" class="expression-item"><span class="relation-node" :class="`rel-${relation.type}`">{{ relation.type }}</span><code>{{ formatRelation(relation) }}</code><small>{{ relNames[relation.type] }}</small><el-button v-if="!submitted" link type="danger" @click="removeRelation(index)">移除</el-button></div></div><el-empty v-else description="选择命题或已有子关系建立组合" :image-size="58"/><div v-if="expression" class="expression-preview"><small>实时表达</small><code>{{ expression }}</code></div></section>
      <div class="resize-bar horizontal" role="separator" aria-label="调整上下区域" @pointerdown="startResize('y', $event)" />
      <section class="work-pane proposition-pane"><header class="pane-header"><div><small>02 / PROPOSITIONS</small><h2>命题列表</h2></div><span class="count-chip">{{ payload.propositions.length }} ITEMS</span></header><div class="proposition-list"><div v-for="(prop, index) in payload.propositions" :key="`${prop.text}-${index}`" class="proposition-row"><span class="prop-order">P{{ index + 1 }}</span><span class="prop-content">{{ prop.text }}</span><span class="label-chip" :class="`label-${prop.type_code}`">{{ prop.type_code }}{{ prop.subtype_code ? ` · ${prop.subtype_code}` : '' }}</span><el-button v-if="!submitted" link type="danger" @click="removeProp(index)">删除</el-button></div><el-empty v-if="!payload.propositions.length" description="原文选择文字后在上方添加命题" :image-size="58"/></div></section>
      <section class="work-pane graph-pane"><header class="pane-header"><div><small>04 / ARGUMENT GRAPH</small><h2>论证图示</h2></div><span class="graph-live">● 实时同步 · 拖动节点调整布局</span></header><div class="graph-canvas"><svg viewBox="0 0 760 460" role="img" aria-label="论证关系图"><defs><marker id="arrow" markerWidth="10" markerHeight="8" refX="8" refY="4" orient="auto"><path d="M0 0 L10 4 L0 8 z" fill="#66788a" /></marker></defs><g v-for="(rel, relIndex) in graphRelations" :key="`line-${relIndex}`"><line :x1="rel.from!.x" :y1="rel.from!.y" :x2="rel.to!.x" :y2="rel.to!.y" stroke="#66788a" stroke-width="2" marker-end="url(#arrow)"/><circle :cx="(rel.from!.x + rel.to!.x)/2" :cy="(rel.from!.y + rel.to!.y)/2" r="18" :class="`graph-relation rel-${rel.type}`"/><text :x="(rel.from!.x + rel.to!.x)/2" :y="(rel.from!.y + rel.to!.y)/2 + 5" text-anchor="middle" class="graph-rel-label">{{ rel.type }}</text></g><g v-for="(prop, index) in payload.propositions" :key="`node-${index}`" class="graph-prop" @pointerdown="beginNodeDrag(index, $event)"><rect :x="graphNodes[index]?.x - 76" :y="graphNodes[index]?.y - 28" width="152" height="56" rx="8" :class="`graph-box label-${prop.type_code}`"/><text :x="graphNodes[index]?.x" :y="graphNodes[index]?.y - 4" text-anchor="middle" class="graph-pid">P{{ index + 1 }} · {{ prop.type_code }}</text><text :x="graphNodes[index]?.x" :y="graphNodes[index]?.y + 14" text-anchor="middle" class="graph-ptext">{{ prop.text.slice(0, 13) }}{{ prop.text.length > 13 ? '…' : '' }}</text></g></svg><div v-if="!payload.propositions.length" class="graph-empty">添加命题后，论证结构将在此呈现</div></div></section>
    </div>
  </div>
</template>

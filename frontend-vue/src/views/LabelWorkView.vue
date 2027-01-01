<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { apiError, http } from '../api/client'
import { GM_SUBTYPES, LABELS, REL_NAMES, SM_SUBTYPES } from '../constants/taxonomy'
import {
  buildHighlightSegments, ensurePropositionOffsets, isValidRange,
  locateText, selectionCodePointRange, trimRange,
} from '../utils/charIndex'

interface Proposition { text: string; type_code: string; subtype_code?: string; char_start?: number; char_end?: number }
type RelationArg = number | Relation
interface Relation { type: string; args: RelationArg[] }
interface Payload { propositions: Proposition[]; relations: Relation[] }
interface Task { task_id: number; name: string; document_content: string }
interface Suggestion {
  text: string
  char_start: number
  char_end: number
  type_code: string
  subtype_code?: string
  confidence: string
  reason: string
}
interface RelationSuggestion {
  type: string
  from_index: number
  to_index: number
  confidence: string
  reason: string
}
type SuggestionState = 'pending' | 'adopted' | 'ignored'
interface CounterfactualSupporter { expression: string; premises: number[]; attacked: boolean }
interface CounterfactualConclusion {
  index: number
  seq: number
  text: string
  type_code: string
  status: string
  support_count: number
  supporters: CounterfactualSupporter[]
}
interface CounterfactualScenario {
  action: { kind: string; index: number }
  before: { seq: number; status: string; support_count: number }[]
  after: { seq: number; status: string; support_count: number }[]
  lost_support: { seq: number; text: string; reason: string }[]
  explanation: string
}
interface CounterfactualResult {
  conclusions: CounterfactualConclusion[]
  critical_propositions: { index: number; seq: number; text: string; affects: number[] }[]
  substitutable_propositions: { index: number; seq: number; text: string; targets: number[] }[]
  critical_relations: { index: number; expression: string; affects: number[] }[]
  single_point_conclusions: number[]
  teaching_notes: string[]
  disclaimer: string
  scenario?: CounterfactualScenario | null
}
interface CommentaryItem { text: string; refs: number[] }
interface CommentarySection { id: string; title: string; items: CommentaryItem[] }
interface CommentaryResult {
  mode: string
  llm_used: boolean
  llm_available: boolean
  llm_model?: string
  fallback_reason?: string
  sections: CommentarySection[]
  disclaimer: string
}
interface LlmConfigView {
  configured: boolean
  source: 'user' | 'env' | 'none'
  base_url: string
  model: string
  timeout_sec: number
  api_key_set: boolean
  user_saved: boolean
}
interface EvalLabelRow {
  label: string
  total: number
  adopted: number
  label_modified: number
  ignored: number
  acceptance_rate: number
}
interface SuggestionEvaluationResult {
  elements: {
    total: number
    adopted: number
    label_modified: number
    ignored: number
    acceptance_rate: number
    modification_rate: number
    by_label: EvalLabelRow[]
  }
  relations: { total: number; adopted: number; ignored: number; acceptance_rate: number }
  manual_extras: number
}
const route = useRoute()
const taskId = computed(() => Number(route.params.taskId))
const task = ref<Task | null>(null)
const payload = reactive<Payload>({ propositions: [], relations: [] })
const submitted = ref(false)
const selectedText = ref('')
const selectedRange = ref<{ start: number; end: number } | null>(null)
const activePropIndex = ref<number | null>(null)
const sourceEl = ref<HTMLElement | null>(null)
const typeCode = ref('SF')
const subtypeCode = ref('')
const fromIndex = ref('p:0')
const toIndex = ref('p:1')
const relationType = ref('S')
const busy = ref(false)
const error = ref('')
const savedAt = ref('')
const dirty = ref(false)
const widths = reactive({ left: 48, top: 52 })
const undoStack = ref<string[]>([])
const redoStack = ref<string[]>([])
const graphNodes = ref<{ x: number; y: number }[]>([])
const suggestVisible = ref(false)
const suggestLoading = ref(false)
type SuggestEngine = 'rules' | 'llm'
const suggestEngine = ref<SuggestEngine>('rules')
const suggestModel = ref('')
const suggestFallback = ref('')
const suggestions = ref<Suggestion[]>([])
const relationSuggestions = ref<RelationSuggestion[]>([])
const suggestionStates = reactive<Record<number, SuggestionState>>({})
const relationStates = reactive<Record<number, SuggestionState>>({})
const cfVisible = ref(false)
const cfLoading = ref(false)
const cfScenarioLoading = ref(false)
const cfResult = ref<CounterfactualResult | null>(null)
const cfScenario = ref<CounterfactualScenario | null>(null)
const cfActionKind = ref<'proposition' | 'relation'>('proposition')
const cfActionIndex = ref(0)
const commentaryVisible = ref(false)
const commentaryLoading = ref(false)
const commentary = ref<CommentaryResult | null>(null)
const llmConfigVisible = ref(false)
const llmConfigLoading = ref(false)
const llmConfigSaving = ref(false)
const llmConfigMeta = ref<LlmConfigView | null>(null)
const llmConfigPendingAction = ref<'commentary' | 'suggestions' | null>(null)
const llmConfig = reactive({ base_url: '', model: '', api_key: '', timeout_sec: 15 })
const evalVisible = ref(false)
const evalLoading = ref(false)
const evaluation = ref<SuggestionEvaluationResult | null>(null)
const labels = LABELS
const relNames = REL_NAMES
const formatRelation = (relation: Relation): string => `${relation.type}(${relation.args.map((arg) => typeof arg === 'number' ? `P${arg + 1}` : formatRelation(arg)).join(',')})`
const expression = computed(() => payload.relations.map(formatRelation).join('　'))
const GRAPH_COLUMNS = 3
// 要素较多时按行数扩展 viewBox 高度，避免第 4 行起的节点被 SVG 边界裁掉
const graphHeight = computed(() => {
  const rows = Math.max(1, Math.ceil(payload.propositions.length / GRAPH_COLUMNS))
  return Math.max(460, 80 + (rows - 1) * 125 + 56 + 10)
})
const graphViewBox = computed(() => `0 0 760 ${graphHeight.value}`)
const sourceSegments = computed(() => buildHighlightSegments(task.value?.document_content ?? '', payload.propositions))
const pendingCount = computed(() => suggestions.value.filter((_, index) => (suggestionStates[index] ?? 'pending') === 'pending').length)
const pendingRelationCount = computed(() => relationSuggestions.value.filter((_, index) => (relationStates[index] ?? 'pending') === 'pending').length)
const suggestEngineText = computed(() => (suggestEngine.value === 'llm'
  ? `大模型生成${suggestModel.value ? ' · ' + suggestModel.value : ''}`
  : '规则引擎'))
const hasPending = computed(() => pendingCount.value > 0)
const hasPendingRelations = computed(() => pendingRelationCount.value > 0)
const graphRelations = computed(() => payload.relations.map((relation) => {
  const indexes: number[] = []
  const collect = (item: RelationArg) => typeof item === 'number' ? indexes.push(item) : item.args.forEach(collect)
  relation.args.forEach(collect)
  return { type: relation.type, from: graphNodes.value[indexes[0]], to: graphNodes.value[indexes[indexes.length - 1]] }
}).filter((relation) => relation.from && relation.to))

watch(typeCode, (code) => {
  if (code === 'GM') {
    subtypeCode.value = GM_SUBTYPES.some((item) => item.code === subtypeCode.value)
      ? subtypeCode.value : GM_SUBTYPES[0]?.code ?? ''
  } else if (code === 'SM') {
    subtypeCode.value = SM_SUBTYPES.some((item) => item.code === subtypeCode.value) ? subtypeCode.value : ''
  } else {
    subtypeCode.value = ''
  }
})

function nodePosition(index: number) { return { x: 90 + (index % 3) * 210, y: 80 + Math.floor(index / 3) * 125 } }
function remember() { undoStack.value.push(JSON.stringify(payload)); if (undoStack.value.length > 50) undoStack.value.shift(); redoStack.value = []; dirty.value = true }
function restore(json: string) {
  const state = JSON.parse(json) as Payload
  payload.propositions = state.propositions
  payload.relations = state.relations
  activePropIndex.value = null
  dirty.value = true
  resetRelationSelects()
  syncNodes()
  syncSuggestionStates()
}
function undo() { const previous = undoStack.value.pop(); if (!previous) return; redoStack.value.push(JSON.stringify(payload)); restore(previous) }
function redo() { const next = redoStack.value.pop(); if (!next) return; undoStack.value.push(JSON.stringify(payload)); restore(next) }
function syncNodes() { graphNodes.value = payload.propositions.map((_, index) => graphNodes.value[index] ?? nodePosition(index)) }
async function load() {
  try {
    const response = await http.get(`/label/task/${taskId.value}`)
    task.value = response.data.task
    const documentContent = response.data.task.document_content as string
    payload.propositions = ensurePropositionOffsets(response.data.payload.propositions ?? [], documentContent)
    payload.relations = response.data.payload.relations ?? []
    submitted.value = response.data.submitted
    dirty.value = false
    undoStack.value = []
    redoStack.value = []
    resetRelationSelects()
    syncNodes()
  } catch (reason) { error.value = String(apiError(reason)) }
}
function resetWorkState() {
  selectedText.value = ''
  selectedRange.value = null
  activePropIndex.value = null
  suggestions.value = []
  relationSuggestions.value = []
  resetSuggestionStates()
  cfResult.value = null
  cfScenario.value = null
  commentary.value = null
  evaluation.value = null
  suggestVisible.value = false
  cfVisible.value = false
  commentaryVisible.value = false
  evalVisible.value = false
  llmConfigVisible.value = false
  llmConfigPendingAction.value = null
  suggestEngine.value = 'rules'
  suggestModel.value = ''
  suggestFallback.value = ''
}
async function reload() {
  error.value = ''
  resetWorkState()
  await load()
}
// 同一路由记录下切换 taskId 时组件会被复用，需要主动重新加载
watch(() => route.params.taskId, (next, previous) => { if (next !== previous) void reload() })
function resolveRange(text: string): { start: number; end: number } | null {
  const documentContent = task.value?.document_content ?? ''
  const current = selectedRange.value
  if (current && isValidRange(documentContent, { text, char_start: current.start, char_end: current.end })) return current
  // 手动编辑选区文本后：优先从原选区起点向后找，避免总是命中文中第一个重复片段
  if (current) {
    const near = locateText(documentContent, text, current.start)
    if (near) return near
  }
  return locateText(documentContent, text)
}
function shiftInsertedRefs(relations: Relation[], at: number) {
  const shift = (arg: RelationArg): RelationArg => typeof arg === 'number'
    ? (arg >= at ? arg + 1 : arg)
    : { type: arg.type, args: arg.args.map(shift) }
  relations.forEach((relation) => { relation.args = relation.args.map(shift) })
}
function relationSelectOptions(): string[] {
  return [
    ...payload.propositions.map((_, index) => `p:${index}`),
    ...payload.relations.map((_, index) => `r:${index}`),
  ]
}
function defaultSelectPair(): [string, string] {
  const propValues = payload.propositions.map((_, index) => `p:${index}`)
  const values = relationSelectOptions()
  if (propValues.length >= 2) return [propValues[0], propValues[1]]
  if (values.length >= 2) return [values[0], values[1]]
  const only = values[0] ?? 'p:0'
  return [only, only]
}
function resetRelationSelects() {
  const [from, to] = defaultSelectPair()
  fromIndex.value = from
  toIndex.value = to
}
function repairRelationSelects() {
  const values = new Set(relationSelectOptions())
  const [from, to] = defaultSelectPair()
  if (!values.has(fromIndex.value)) fromIndex.value = from
  if (!values.has(toIndex.value)) toIndex.value = to
}
function suggestionAlreadyAdopted(item: Suggestion): boolean {
  return payload.propositions.some((prop) =>
    prop.char_start === item.char_start && prop.char_end === item.char_end && prop.text === item.text)
}
function relationAlreadyExists(relation: RelationSuggestion): boolean {
  const from = suggestionPropositionIndex(relation.from_index)
  const to = suggestionPropositionIndex(relation.to_index)
  return from >= 0 && to >= 0 && payload.relations.some((item) =>
    item.type === relation.type && item.args.length === 2 && item.args[0] === from && item.args[1] === to)
}
function syncSuggestionStates() {
  suggestions.value.forEach((item, index) => {
    if (suggestionStates[index] === 'adopted' && !suggestionAlreadyAdopted(item)) suggestionStates[index] = 'pending'
  })
  relationSuggestions.value.forEach((relation, index) => {
    if (relationStates[index] === 'adopted' && !relationAlreadyExists(relation)) relationStates[index] = 'pending'
  })
}
function insertProposition(proposition: Proposition, record = true): number {
  if (record) remember()
  const insertAt = payload.propositions.findIndex((prop) => (prop.char_start ?? Number.MAX_SAFE_INTEGER) > (proposition.char_start ?? 0))
  const index = insertAt === -1 ? payload.propositions.length : insertAt
  if (index < payload.propositions.length) shiftInsertedRefs(payload.relations, index)
  payload.propositions.splice(index, 0, proposition)
  graphNodes.value.splice(index, 0, nodePosition(index))
  // 至少两个命题后，关系选择框默认给出一对不同的命题
  if (fromIndex.value === toIndex.value) resetRelationSelects()
  return index
}
function addProp() {
  const text = selectedText.value.trim()
  if (!text) return
  const range = resolveRange(text)
  if (!range) { error.value = '要素文本必须来自裁判理由原文，请重新拖选原文片段'; return }
  error.value = ''
  let subtype: string | undefined
  if (typeCode.value === 'GM') subtype = subtypeCode.value || GM_SUBTYPES[0]?.code
  else if (typeCode.value === 'SM' && subtypeCode.value === 'SM-C') subtype = 'SM-C'
  const proposition: Proposition = { text, type_code: typeCode.value, char_start: range.start, char_end: range.end }
  if (subtype) proposition.subtype_code = subtype
  const index = insertProposition(proposition)
  selectedText.value = ''
  selectedRange.value = null
  focusProposition(index)
}
function confidenceText(confidence: string): string {
  if (confidence === 'high') return '高置信'
  if (confidence === 'medium') return '中置信'
  return '低置信'
}
function confidenceTagType(confidence: string): 'success' | 'warning' | 'info' {
  if (confidence === 'high') return 'success'
  if (confidence === 'medium') return 'warning'
  return 'info'
}
function resetSuggestionStates() {
  for (const key of Object.keys(suggestionStates)) delete suggestionStates[Number(key)]
  for (const key of Object.keys(relationStates)) delete relationStates[Number(key)]
}
async function loadSuggestions(engine: SuggestEngine = 'rules') {
  if (submitted.value || suggestLoading.value) return
  if (engine === 'llm') {
    // 大模型预标注复用当前账号的 LLM 配置；未配置时先弹配置窗口，保存后再生成
    try {
      const view = (await http.get<LlmConfigView>('/llm/config')).data
      if (!view.configured) {
        suggestEngine.value = 'rules'
        await openLlmConfig('suggestions')
        return
      }
    } catch (reason) {
      const message = String(apiError(reason))
      error.value = message
      ElMessage.error(message)
      return
    }
  }
  suggestLoading.value = true
  error.value = ''
  try {
    const data = (await http.get(`/label/task/${taskId.value}/suggestions`, {
      params: engine === 'llm' ? { use_llm: true } : {},
    })).data
    suggestions.value = data.elements ?? []
    relationSuggestions.value = data.relations ?? []
    resetSuggestionStates()
    const actualEngine: SuggestEngine = data.engine === 'llm' ? 'llm' : 'rules'
    suggestEngine.value = actualEngine
    suggestModel.value = actualEngine === 'llm' ? String(data.llm_model || '') : ''
    suggestFallback.value = String(data.fallback_reason || '')
    suggestions.value.forEach((item, index) => {
      suggestionStates[index] = suggestionAlreadyAdopted(item) ? 'adopted' : 'pending'
    })
    relationSuggestions.value.forEach((relation, index) => {
      relationStates[index] = relationAlreadyExists(relation) ? 'adopted' : 'pending'
    })
    suggestVisible.value = true
  } catch (reason) {
    const message = String(apiError(reason))
    error.value = message
    ElMessage.error(message)
  } finally { suggestLoading.value = false }
}
function onSuggestEngineChange(value: string | number | boolean) {
  void loadSuggestions(value ? 'llm' : 'rules')
}
function suggestionPropositionIndex(index: number): number {
  const item = suggestions.value[index]
  if (!item) return -1
  return payload.propositions.findIndex((prop) =>
    prop.char_start === item.char_start && prop.char_end === item.char_end && prop.text === item.text)
}
function adoptSuggestion(item: Suggestion, index: number, record = true): number {
  suggestionStates[index] = 'adopted'
  const existing = suggestionPropositionIndex(index)
  if (existing >= 0) {
    activePropIndex.value = existing
    return existing
  }
  const proposition: Proposition = {
    text: item.text, type_code: item.type_code,
    char_start: item.char_start, char_end: item.char_end,
  }
  if (item.subtype_code) proposition.subtype_code = item.subtype_code
  const inserted = insertProposition(proposition, record)
  activePropIndex.value = inserted
  return inserted
}
function canAdoptRelation(relation: RelationSuggestion): boolean {
  const from = suggestionPropositionIndex(relation.from_index)
  const to = suggestionPropositionIndex(relation.to_index)
  return from >= 0 && to >= 0 && from !== to
}
function adoptRelation(relation: RelationSuggestion, index: number, record = true): boolean {
  const from = suggestionPropositionIndex(relation.from_index)
  const to = suggestionPropositionIndex(relation.to_index)
  if (from < 0 || to < 0 || from === to) return false
  const duplicate = payload.relations.some((item) =>
    item.type === relation.type && item.args.length === 2 && item.args[0] === from && item.args[1] === to)
  if (!duplicate) {
    if (record) remember()
    payload.relations.push({ type: relation.type, args: [from, to] })
  }
  relationStates[index] = 'adopted'
  return true
}
function onCfKindChange() {
  cfActionIndex.value = 0
  cfScenario.value = null
}
function onCfIndexChange() {
  cfScenario.value = null
}

function percent(rate: number): string {
  return `${Math.round((Number(rate) || 0) * 100)}%`
}
function conclusionStatusText(status: string): string {
  if (status === 'supported') return '有支撑'
  if (status === 'contested') return '被反对'
  return '无支持'
}
function conclusionStatusType(status: string): 'success' | 'warning' | 'info' {
  if (status === 'supported') return 'success'
  if (status === 'contested') return 'warning'
  return 'info'
}
async function runCounterfactual() {
  if (!payload.propositions.length || cfLoading.value) return
  cfLoading.value = true
  error.value = ''
  try {
    const data = (await http.post(`/label/task/${taskId.value}/counterfactual`, {
      payload: { propositions: payload.propositions, relations: payload.relations },
    })).data as CounterfactualResult
    cfResult.value = data
    cfScenario.value = null
    cfActionKind.value = 'proposition'
    cfActionIndex.value = data.critical_propositions[0]?.index ?? 0
    cfVisible.value = true
  } catch (reason) {
    const message = String(apiError(reason))
    error.value = message
    ElMessage.error(message)
  } finally { cfLoading.value = false }
}
async function simulateCounterfactual() {
  if (!cfResult.value || cfScenarioLoading.value) return
  const available = cfActionKind.value === 'proposition' ? payload.propositions.length : payload.relations.length
  if (!available) return
  cfScenarioLoading.value = true
  error.value = ''
  try {
    const data = (await http.post(`/label/task/${taskId.value}/counterfactual`, {
      payload: { propositions: payload.propositions, relations: payload.relations },
      action: { kind: cfActionKind.value, index: cfActionIndex.value },
    })).data as CounterfactualResult
    cfResult.value = data
    cfScenario.value = data.scenario ?? null
  } catch (reason) {
    const message = String(apiError(reason))
    error.value = message
    ElMessage.error(message)
  } finally { cfScenarioLoading.value = false }
}
async function runCommentary(useLlm = false) {
  if (commentaryLoading.value) return
  commentaryLoading.value = true
  commentaryVisible.value = true
  commentary.value = null
  error.value = ''
  try {
    const data = (await http.post(`/label/task/${taskId.value}/commentary`, {
      payload: { propositions: payload.propositions, relations: payload.relations },
      use_llm: useLlm,
    })).data as CommentaryResult
    commentary.value = data
  } catch (reason) {
    const message = String(apiError(reason))
    error.value = message
    ElMessage.error(message)
    commentaryVisible.value = false
  } finally { commentaryLoading.value = false }
}
function applyLlmConfigView(view: LlmConfigView) {
  llmConfigMeta.value = view
  llmConfig.base_url = view.base_url ?? ''
  llmConfig.model = view.model ?? ''
  llmConfig.api_key = ''
  llmConfig.timeout_sec = view.timeout_sec || 15
}
async function openLlmConfig(pendingAction: 'commentary' | 'suggestions' | null = null) {
  llmConfigPendingAction.value = pendingAction
  llmConfigVisible.value = true
  llmConfigLoading.value = true
  try {
    const data = (await http.get<LlmConfigView>('/llm/config')).data
    applyLlmConfigView(data)
  } catch (reason) {
    ElMessage.error(String(apiError(reason)))
    llmConfigVisible.value = false
  } finally { llmConfigLoading.value = false }
}
async function saveLlmConfig(useAfter = false) {
  if (llmConfigSaving.value) return
  const baseUrl = llmConfig.base_url.trim().replace(/\/+$/, '')
  const model = llmConfig.model.trim()
  if (!/^https?:\/\//i.test(baseUrl)) { ElMessage.warning('接口地址需以 http:// 或 https:// 开头'); return }
  if (!model) { ElMessage.warning('请填写模型名称'); return }
  llmConfigSaving.value = true
  try {
    const body: Record<string, unknown> = {
      base_url: baseUrl,
      model,
      timeout_sec: Math.min(120, Math.max(3, Math.round(Number(llmConfig.timeout_sec) || 15))),
    }
    // API Key 留空表示沿用账号已保存的 Key（或环境变量中的 Key）
    if (llmConfig.api_key.trim()) body.api_key = llmConfig.api_key.trim()
    const data = (await http.put<LlmConfigView>('/llm/config', body)).data
    applyLlmConfigView(data)
    ElMessage.success('大模型配置已保存到当前账号')
    llmConfigVisible.value = false
    const pending = llmConfigPendingAction.value
    llmConfigPendingAction.value = null
    if (useAfter || pending) {
      if (pending === 'suggestions') await loadSuggestions('llm')
      else await runCommentary(true)
    }
  } catch (reason) {
    ElMessage.error(String(apiError(reason)))
  } finally { llmConfigSaving.value = false }
}
async function clearLlmConfig() {
  if (llmConfigSaving.value) return
  llmConfigSaving.value = true
  try {
    const data = (await http.delete<LlmConfigView>('/llm/config')).data
    applyLlmConfigView(data)
    llmConfigPendingAction.value = null
    ElMessage.success(data.configured ? '已清除账号配置，将沿用环境变量配置' : '已清除当前账号的大模型配置')
  } catch (reason) {
    ElMessage.error(String(apiError(reason)))
  } finally { llmConfigSaving.value = false }
}
/** 点「使用大模型增强」：当前账号尚未配置时先弹出配置窗口，保存后再发起大模型请求。 */
async function enhanceWithLlm() {
  if (commentaryLoading.value) return
  try {
    const view = (await http.get<LlmConfigView>('/llm/config')).data
    if (!view.configured) {
      await openLlmConfig('commentary')
      return
    }
    await runCommentary(true)
  } catch (reason) {
    ElMessage.error(String(apiError(reason)))
  }
}
async function copyCommentary() {
  if (!commentary.value) return
  const text = commentary.value.sections.map((section) => {
    const lines = section.items.map((item) => `${item.text}${item.refs.length ? `（${item.refs.map((seq) => `P${seq}`).join('、')}）` : ''}`)
    return `【${section.title}】\n${lines.join('\n')}`
  }).join('\n\n')
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
    } else {
      const area = document.createElement('textarea')
      area.value = text
      area.setAttribute('readonly', '')
      area.style.position = 'fixed'
      area.style.opacity = '0'
      document.body.appendChild(area)
      area.select()
      const copied = document.execCommand('copy')
      document.body.removeChild(area)
      if (!copied) throw new Error('copy failed')
    }
    ElMessage.success('讲评已复制')
  } catch {
    ElMessage.warning('复制失败，请手动选择文本复制')
  }
}
async function runEvaluation() {
  if (!payload.propositions.length || evalLoading.value) return
  evalLoading.value = true
  error.value = ''
  try {
    const data = (await http.post(`/label/task/${taskId.value}/suggestion-evaluation`, {
      payload: { propositions: payload.propositions, relations: payload.relations },
    })).data as SuggestionEvaluationResult
    evaluation.value = data
    evalVisible.value = true
  } catch (reason) {
    const message = String(apiError(reason))
    error.value = message
    ElMessage.error(message)
  } finally { evalLoading.value = false }
}
function handleAiCommand(command: string) {
  if (command === 'commentary') void runCommentary(false)
  else if (command === 'counterfactual') void runCounterfactual()
  else if (command === 'evaluation') void runEvaluation()
  else if (command === 'llm-settings') void openLlmConfig(null)
}
function ignoreAllSuggestions() {
  suggestions.value.forEach((_, index) => {
    if ((suggestionStates[index] ?? 'pending') === 'pending') suggestionStates[index] = 'ignored'
  })
  relationSuggestions.value.forEach((_, index) => {
    if ((relationStates[index] ?? 'pending') === 'pending') relationStates[index] = 'ignored'
  })
}
function adoptAllSuggestions() {
  const pendingElements = suggestions.value.map((_, index) => index)
    .filter((index) => (suggestionStates[index] ?? 'pending') === 'pending')
  const pendingRelations = relationSuggestions.value.map((_, index) => index)
    .filter((index) => (relationStates[index] ?? 'pending') === 'pending')
  if (!pendingElements.length && !pendingRelations.length) return
  error.value = ''
  remember()
  pendingElements.forEach((index) => { adoptSuggestion(suggestions.value[index], index, false) })
  pendingRelations.forEach((index) => {
    if (adoptRelation(relationSuggestions.value[index], index, false)) relationStates[index] = 'adopted'
  })
  activePropIndex.value = null
}
function removeProp(index: number) {
  remember()
  payload.propositions.splice(index, 1)
  graphNodes.value.splice(index, 1)
  const remap = (relation: Relation): Relation | null => {
    const args = relation.args.map((arg): RelationArg | null => {
      if (typeof arg !== 'number') return remap(arg)
      if (arg === index) return null
      return arg > index ? arg - 1 : arg
    })
    if (args.some((arg) => arg === null)) return null
    return { type: relation.type, args: args as RelationArg[] }
  }
  const kept: Relation[] = []
  const relationMap = new Map<number, number>()
  payload.relations.forEach((relation, oldIndex) => {
    const next = remap(relation)
    if (next !== null) {
      relationMap.set(oldIndex, kept.length)
      kept.push(next)
    }
  })
  payload.relations = kept
  // 修复关系选择框：命题下标前移、被级联删除的关系置空，再回退到有效默认值
  const fix = (value: string): string | null => {
    const [kind, raw] = value.split(':')
    if (kind === 'p') {
      const position = Number(raw)
      if (position === index) return null
      return `p:${position > index ? position - 1 : position}`
    }
    if (kind === 'r') {
      const mapped = relationMap.get(Number(raw))
      return mapped === undefined ? null : `r:${mapped}`
    }
    return value
  }
  fromIndex.value = fix(fromIndex.value) ?? ''
  toIndex.value = fix(toIndex.value) ?? ''
  repairRelationSelects()
  if (activePropIndex.value === index) activePropIndex.value = null
  else if (activePropIndex.value !== null && activePropIndex.value > index) activePropIndex.value -= 1
  syncNodes()
  syncSuggestionStates()
}
function addRelation() {
  if (payload.propositions.length < 2 && payload.relations.length === 0) {
    ElMessage.warning('至少需要两个命题或已有子关系才能建立关系')
    return
  }
  if (fromIndex.value === toIndex.value) {
    ElMessage.warning('关系的两个参数不能是同一项')
    return
  }
  const options = relationSelectOptions()
  if (!options.includes(fromIndex.value) || !options.includes(toIndex.value)) {
    ElMessage.warning('所选命题或子关系已不存在，请重新选择')
    repairRelationSelects()
    return
  }
  const resolve = (value: string): RelationArg => {
    const [kind, rawIndex] = value.split(':')
    const index = Number(rawIndex)
    return kind === 'r' ? JSON.parse(JSON.stringify(payload.relations[index])) as Relation : index
  }
  remember()
  payload.relations.push({ type: relationType.value, args: [resolve(fromIndex.value), resolve(toIndex.value)] })
  syncSuggestionStates()
}
function removeRelation(index: number) {
  remember()
  payload.relations.splice(index, 1)
  const fix = (value: string): string | null => {
    const [kind, raw] = value.split(':')
    if (kind !== 'r') return value
    const position = Number(raw)
    if (position === index) return null
    return `r:${position > index ? position - 1 : position}`
  }
  fromIndex.value = fix(fromIndex.value) ?? ''
  toIndex.value = fix(toIndex.value) ?? ''
  repairRelationSelects()
  syncSuggestionStates()
}
async function save(submit = false) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await http.put(`/label/task/${taskId.value}`, { payload: { propositions: payload.propositions, relations: payload.relations }, submitted: submit })
    submitted.value = submit
    savedAt.value = new Date().toLocaleTimeString()
    dirty.value = false
    ElMessage.success(submit ? '已提交标注，已锁定为只读' : '草稿已保存')
  } catch (reason) {
    const message = String(apiError(reason))
    error.value = message
    ElMessage.error(message)
  } finally { busy.value = false }
}
async function submitLabel() {
  if (busy.value || submitted.value) return
  try {
    await ElMessageBox.confirm(
      '提交后该标注将锁定为只读，不能再修改或撤回。确认提交？',
      '提交标注',
      { confirmButtonText: '确认提交', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  await save(true)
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
  if (!bounds || !bounds.width || !bounds.height) return
  // SVG 使用 viewBox 坐标（760×460），需按显示尺寸换算指针位移
  const scaleX = 760 / bounds.width
  const scaleY = 460 / bounds.height
  const startX = event.clientX
  const startY = event.clientY
  const origin = { ...graphNodes.value[index] }
  const maxY = graphHeight.value - 28
  const move = (next: PointerEvent) => {
    graphNodes.value[index] = {
      x: Math.min(760 - 76, Math.max(76, origin.x + (next.clientX - startX) * scaleX)),
      y: Math.min(maxY, Math.max(28, origin.y + (next.clientY - startY) * scaleY)),
    }
  }
  const stop = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', stop) }
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', stop)
}
function captureSelection() {
  if (!sourceEl.value) return
  const range = selectionCodePointRange(sourceEl.value)
  if (!range) return
  const trimmed = trimRange(sourceEl.value.textContent ?? '', range)
  if (!trimmed) return
  selectedText.value = trimmed.text
  selectedRange.value = { start: trimmed.start, end: trimmed.end }
}
function focusProposition(index: number) {
  activePropIndex.value = index
  nextTick(() => {
    const target = sourceEl.value?.querySelector(`[data-prop~="${index}"]`) as HTMLElement | null
    target?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  })
}
onMounted(load)
</script>

<template>
  <div class="label-page">
    <div class="page-heading compact-heading"><div><span class="section-label">ANNOTATION WORKSPACE</span><h1>{{ task?.name || '标注作业' }}</h1></div><div class="work-actions"><span class="save-caption">{{ submitted ? '已提交 · 只读' : dirty ? '有未保存的修改' : savedAt ? `已保存 ${savedAt}` : '未保存' }}</span><el-button v-if="!submitted" type="primary" plain :loading="suggestLoading" @click="loadSuggestions('rules')">智能预标注</el-button><el-dropdown trigger="click" @command="handleAiCommand"><el-button type="primary" plain>智能辅助 ▾</el-button><template #dropdown><el-dropdown-menu><el-dropdown-item command="commentary">论证讲评</el-dropdown-item><el-dropdown-item command="counterfactual" :disabled="!payload.propositions.length">反事实分析</el-dropdown-item><el-dropdown-item command="evaluation" :disabled="!payload.propositions.length">预标注评测</el-dropdown-item><el-dropdown-item command="llm-settings" divided>大模型配置…</el-dropdown-item></el-dropdown-menu></template></el-dropdown><el-button @click="undo" :disabled="submitted || !undoStack.length">撤销</el-button><el-button @click="redo" :disabled="submitted || !redoStack.length">重做</el-button><el-button v-if="!submitted" @click="save(false)" :loading="busy">保存草稿</el-button><el-button v-if="!submitted" type="primary" @click="submitLabel" :loading="busy">提交标注</el-button></div></div>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <div class="label-workbench" :style="{ '--left-width': `${widths.left}%`, '--top-height': `${widths.top}%` }">
      <section class="work-pane source-pane"><header class="pane-header"><div><small>01 / SOURCE</small><h2>裁判理由原文</h2></div><el-tag effect="plain">{{ submitted ? '已提交只读' : '拖选文本以生成要素' }}</el-tag></header><article ref="sourceEl" class="source-scroll" @mouseup="captureSelection"><span v-for="(seg, segIndex) in sourceSegments" :key="segIndex" :class="{ 'prop-highlight': seg.indices.length > 0, 'prop-highlight-active': activePropIndex !== null && seg.indices.includes(activePropIndex) }" :data-label="seg.indices.length ? seg.indices.map((i) => `P${i + 1}`).join(' ') : undefined" :data-prop="seg.indices.length ? seg.indices.join(' ') : undefined">{{ seg.text }}</span></article><div v-if="!submitted" class="select-tools"><el-input v-model="selectedText" placeholder="选中文本会填入此处，也可手动编辑" /><el-select v-model="typeCode" class="type-select"><el-option v-for="item in labels" :key="item.code" :label="`${item.code} · ${item.name}`" :value="item.code" /></el-select><el-select v-if="typeCode === 'GM'" v-model="subtypeCode" class="subtype-select"><el-option v-for="item in GM_SUBTYPES" :key="item.code" :label="`${item.code} · ${item.name}`" :value="item.code" /></el-select><el-select v-else-if="typeCode === 'SM'" v-model="subtypeCode" class="subtype-select"><el-option label="SM · 普通个别规范判断" value="" /><el-option v-for="item in SM_SUBTYPES" :key="item.code" :label="`${item.code} · ${item.name}`" :value="item.code" /></el-select><el-button type="primary" :disabled="!selectedText.trim()" @click="addProp">＋ 要素</el-button></div><div class="taxonomy-strip"><span v-for="item in labels" :key="item.code"><b>{{ item.code }}</b>{{ item.name }}</span></div></section>
      <div class="resize-bar vertical" role="separator" aria-label="调整左右区域" @pointerdown="startResize('x', $event)" />
      <section class="work-pane relation-pane"><header class="pane-header"><div><small>03 / RELATION</small><h2>关系操作</h2></div><span class="relation-hint">S 支持 · A 反对 · J 组合 · M 匹配 · I 同一</span></header><div v-if="!submitted" class="relation-form"><el-select v-model="fromIndex" placeholder="命题 / 子关系 A"><el-option v-for="(prop, index) in payload.propositions" :key="`p-${index}`" :label="`P${index + 1} · ${prop.text.slice(0, 16)}`" :value="`p:${index}`"/><el-option v-for="(relation, index) in payload.relations" :key="`r-${index}`" :label="`R${index + 1} · ${formatRelation(relation)}`" :value="`r:${index}`"/></el-select><el-select v-model="relationType" class="relation-type"><el-option v-for="(name, code) in relNames" :key="code" :label="`${code} ${name}`" :value="code" /></el-select><el-select v-model="toIndex" placeholder="命题 / 子关系 B"><el-option v-for="(prop, index) in payload.propositions" :key="`p-${index}`" :label="`P${index + 1} · ${prop.text.slice(0, 16)}`" :value="`p:${index}`"/><el-option v-for="(relation, index) in payload.relations" :key="`r-${index}`" :label="`R${index + 1} · ${formatRelation(relation)}`" :value="`r:${index}`"/></el-select><el-button type="primary" plain @click="addRelation">建立关系</el-button></div><div class="expression-title">关系表达式 · 可引用前序关系形成嵌套</div><div v-if="payload.relations.length" class="expression-list"><div v-for="(relation, index) in payload.relations" :key="index" class="expression-item"><span class="relation-node" :class="`rel-${relation.type}`">{{ relation.type }}</span><code>{{ formatRelation(relation) }}</code><small>{{ relNames[relation.type] }}</small><el-button v-if="!submitted" link type="danger" @click="removeRelation(index)">移除</el-button></div></div><el-empty v-else description="选择命题或已有子关系建立组合" :image-size="58"/><div v-if="expression" class="expression-preview"><small>实时表达</small><code>{{ expression }}</code></div></section>
      <div class="resize-bar horizontal" role="separator" aria-label="调整上下区域" @pointerdown="startResize('y', $event)" />
      <section class="work-pane proposition-pane"><header class="pane-header"><div><small>02 / ELEMENTS</small><h2>要素列表</h2></div><span class="count-chip">{{ payload.propositions.length }} ITEMS</span></header><div class="proposition-list"><div v-for="(prop, index) in payload.propositions" :key="`${prop.text}-${index}`" class="proposition-row" :class="{ 'active-row': activePropIndex === index }" @click="focusProposition(index)"><span class="prop-order">P{{ index + 1 }}</span><span class="prop-content">{{ prop.text }}</span><span class="label-chip" :class="`label-${prop.type_code}`">{{ prop.type_code }}{{ prop.subtype_code ? ` · ${prop.subtype_code}` : '' }}</span><el-button v-if="!submitted" link type="danger" @click.stop="removeProp(index)">删除</el-button></div><el-empty v-if="!payload.propositions.length" description="原文选择文字后在上方添加要素" :image-size="58"/></div></section>
      <section class="work-pane graph-pane"><header class="pane-header"><div><small>04 / ARGUMENT GRAPH</small><h2>论证图示</h2></div><span class="graph-live">● 实时同步 · 拖动节点调整布局</span></header><div class="graph-canvas"><svg :viewBox="graphViewBox" role="img" aria-label="论证关系图"><defs><marker id="arrow" markerWidth="10" markerHeight="8" refX="8" refY="4" orient="auto"><path d="M0 0 L10 4 L0 8 z" fill="#66788a" /></marker></defs><g v-for="(rel, relIndex) in graphRelations" :key="`line-${relIndex}`"><line :x1="rel.from!.x" :y1="rel.from!.y" :x2="rel.to!.x" :y2="rel.to!.y" stroke="#66788a" stroke-width="2" marker-end="url(#arrow)"/><circle :cx="(rel.from!.x + rel.to!.x)/2" :cy="(rel.from!.y + rel.to!.y)/2" r="18" :class="`graph-relation rel-${rel.type}`"/><text :x="(rel.from!.x + rel.to!.x)/2" :y="(rel.from!.y + rel.to!.y)/2 + 5" text-anchor="middle" class="graph-rel-label">{{ rel.type }}</text></g><g v-for="(prop, index) in payload.propositions" :key="`node-${index}`" class="graph-prop" @pointerdown="beginNodeDrag(index, $event)"><rect :x="graphNodes[index]?.x - 76" :y="graphNodes[index]?.y - 28" width="152" height="56" rx="8" :class="`graph-box label-${prop.type_code}`"/><text :x="graphNodes[index]?.x" :y="graphNodes[index]?.y - 4" text-anchor="middle" class="graph-pid">P{{ index + 1 }} · {{ prop.type_code }}</text><text :x="graphNodes[index]?.x" :y="graphNodes[index]?.y + 14" text-anchor="middle" class="graph-ptext">{{ prop.text.slice(0, 13) }}{{ prop.text.length > 13 ? '…' : '' }}</text></g></svg><div v-if="!payload.propositions.length" class="graph-empty">添加要素后，论证结构将在此呈现</div></div></section>
    </div>
    <el-dialog v-model="suggestVisible" title="智能预标注建议" width="min(880px, 94vw)" append-to-body>
      <div class="suggest-intro">
        <div><span class="section-label">ANNOTATION ASSISTANT</span><p>默认由规则引擎按 v1.2 颗粒度与关键词生成候选；可开启「使用大模型生成候选」，使用当前账号的大模型配置，失败自动回退规则引擎。仅作建议：未采纳前不会修改标注，采纳后仍可撤销、编辑或删除。</p></div>
        <el-tag type="info" effect="plain">共 {{ suggestions.length }} 条候选 · 待处理 {{ pendingCount }} 条</el-tag>
      </div>
      <div class="suggest-engine-bar">
        <el-switch :model-value="suggestEngine === 'llm'" :loading="suggestLoading" active-text="使用大模型生成候选" @change="onSuggestEngineChange" />
        <el-tag :type="suggestEngine === 'llm' ? 'success' : 'info'" size="small" effect="plain">{{ suggestEngineText }}</el-tag>
      </div>
      <el-alert v-if="suggestFallback" :title="suggestFallback" type="warning" show-icon :closable="false" />
      <div v-if="suggestions.length" class="suggest-list">
        <div v-for="(item, index) in suggestions" :key="`${item.char_start}-${item.char_end}`" class="suggest-row" :class="{ 'suggest-adopted': suggestionStates[index] === 'adopted', 'suggest-ignored': suggestionStates[index] === 'ignored' }">
          <div class="suggest-main">
            <div class="suggest-text">{{ item.text }}</div>
            <div class="suggest-meta">
              <span class="label-chip" :class="`label-${item.type_code}`">{{ item.type_code }}{{ item.subtype_code ? ` · ${item.subtype_code}` : '' }}</span>
              <el-tag size="small" :type="confidenceTagType(item.confidence)" effect="plain">{{ confidenceText(item.confidence) }}</el-tag>
              <small>{{ item.reason }}</small>
            </div>
          </div>
          <div class="suggest-actions">
            <el-tag v-if="suggestionStates[index] === 'adopted'" type="success" effect="plain">已采纳</el-tag>
            <el-tag v-else-if="suggestionStates[index] === 'ignored'" type="info" effect="plain">已忽略</el-tag>
            <template v-else>
              <el-button type="primary" size="small" @click="adoptSuggestion(item, index)">采纳</el-button>
              <el-button size="small" @click="suggestionStates[index] = 'ignored'">忽略</el-button>
            </template>
          </div>
        </div>
      </div>
      <el-empty v-else description="当前文本未识别出候选要素" :image-size="60" />
      <div v-if="relationSuggestions.length" class="suggest-relations">
        <div class="expression-title">关系建议（两端要素均采纳后可一键添加）</div>
        <div v-for="(relation, index) in relationSuggestions" :key="`${relation.from_index}-${relation.to_index}-${relation.type}`" class="suggest-row">
          <div class="suggest-main">
            <div class="suggest-text"><span class="relation-node" :class="`rel-${relation.type}`">{{ relation.type }}</span> {{ suggestions[relation.from_index]?.text }} <b>→</b> {{ suggestions[relation.to_index]?.text }}</div>
            <div class="suggest-meta">
              <el-tag size="small" :type="confidenceTagType(relation.confidence)" effect="plain">{{ confidenceText(relation.confidence) }}</el-tag>
              <small>{{ relation.reason }}</small>
            </div>
          </div>
          <div class="suggest-actions">
            <el-tag v-if="relationStates[index] === 'adopted'" type="success" effect="plain">已添加</el-tag>
            <el-tag v-else-if="relationStates[index] === 'ignored'" type="info" effect="plain">已忽略</el-tag>
            <el-button v-else type="primary" size="small" :disabled="!canAdoptRelation(relation)" @click="adoptRelation(relation, index)">添加关系</el-button>
          </div>
        </div>
      </div>
      <template #footer>
        <div class="suggest-footer">
          <span class="suggest-footer-hint">采纳后请记得保存草稿 / 提交标注</span>
          <div class="suggest-footer-actions">
            <el-button @click="suggestVisible = false">关闭</el-button>
            <el-button :disabled="!hasPending && !hasPendingRelations" @click="ignoreAllSuggestions">全部忽略</el-button>
            <el-button type="primary" :disabled="!hasPending && !hasPendingRelations" @click="adoptAllSuggestions">全部采纳</el-button>
          </div>
        </div>
      </template>
    </el-dialog>
    <el-dialog v-model="cfVisible" title="论证反事实分析" width="min(920px, 94vw)" append-to-body>
      <template v-if="cfResult">
        <div class="ai-head">
          <div><span class="section-label">COUNTERFACTUAL ANALYSIS</span><p>模拟移除要素或支持关系，观察哪些结论失去支撑；仅基于标注结构，不构成法律评价。</p></div>
          <el-tag type="info" effect="plain">关键前提 {{ cfResult.critical_propositions.length }} · 可替代 {{ cfResult.substitutable_propositions.length }}</el-tag>
        </div>
        <div class="ai-section">
          <h3>结论状态</h3>
          <div v-if="cfResult.conclusions.length" class="cf-conclusion-list">
            <div v-for="conclusion in cfResult.conclusions" :key="conclusion.seq" class="cf-conclusion">
              <div class="cf-conclusion-head">
                <button type="button" class="prop-order cf-link" @click="focusProposition(conclusion.index); cfVisible = false">P{{ conclusion.seq }}</button>
                <span class="label-chip" :class="`label-${conclusion.type_code}`">{{ conclusion.type_code }}</span>
                <el-tag size="small" :type="conclusionStatusType(conclusion.status)" effect="plain">{{ conclusionStatusText(conclusion.status) }}</el-tag>
                <small>支持来源 {{ conclusion.support_count }} 条</small>
              </div>
              <p>{{ conclusion.text }}</p>
              <div v-if="conclusion.supporters.length" class="cf-supporters">
                <span v-for="(supporter, sIndex) in conclusion.supporters" :key="sIndex" class="cf-support-chip" :class="{ 'cf-attacked': supporter.attacked }">
                  {{ supporter.expression }}<small v-if="supporter.attacked">被反对</small>
                </span>
              </div>
            </div>
          </div>
          <el-empty v-else description="当前还没有结论性要素" :image-size="56" />
        </div>
        <div class="ai-section">
          <h3>关键前提与可替代前提</h3>
          <div class="cf-summary">
            <div v-if="cfResult.critical_propositions.length">
              <b>关键前提：</b>
              <span v-for="item in cfResult.critical_propositions" :key="item.seq" class="cf-chip cf-chip-critical" @click="focusProposition(item.index); cfVisible = false">P{{ item.seq }}<small>影响 P{{ item.affects.join('、P') }}</small></span>
            </div>
            <div v-if="cfResult.substitutable_propositions.length">
              <b>可替代前提：</b>
              <span v-for="item in cfResult.substitutable_propositions" :key="item.seq" class="cf-chip" @click="focusProposition(item.index); cfVisible = false">P{{ item.seq }}<small>仍支持 P{{ item.targets.join('、P') }}</small></span>
            </div>
            <div v-if="cfResult.critical_relations.length">
              <b>关键关系：</b>
              <span v-for="item in cfResult.critical_relations" :key="item.index" class="cf-chip cf-chip-critical">{{ item.expression }}<small>影响 P{{ item.affects.join('、P') }}</small></span>
            </div>
            <div v-if="!cfResult.critical_propositions.length && !cfResult.critical_relations.length" class="muted">未发现单点依赖的关键前提，结构较为稳健。</div>
          </div>
          <ul v-if="cfResult.teaching_notes.length" class="cf-teaching">
            <li v-for="(note, index) in cfResult.teaching_notes" :key="index">{{ note }}</li>
          </ul>
        </div>
        <div class="ai-section">
          <h3>模拟移除（反事实）</h3>
          <div class="cf-simulator">
            <el-radio-group v-model="cfActionKind" size="small" @change="onCfKindChange">
              <el-radio-button value="proposition">移除要素</el-radio-button>
              <el-radio-button value="relation">移除关系</el-radio-button>
            </el-radio-group>
            <el-select v-if="cfActionKind === 'proposition'" v-model="cfActionIndex" size="small" class="cf-select" @change="onCfIndexChange">
              <el-option v-for="(prop, index) in payload.propositions" :key="index" :label="`P${index + 1} · ${prop.text.slice(0, 18)}`" :value="index" />
            </el-select>
            <el-select v-else v-model="cfActionIndex" size="small" class="cf-select" @change="onCfIndexChange">
              <el-option v-for="(relation, index) in payload.relations" :key="index" :label="`R${index + 1} · ${formatRelation(relation)}`" :value="index" />
            </el-select>
            <el-button type="primary" size="small" :loading="cfScenarioLoading" :disabled="cfActionKind === 'proposition' ? !payload.propositions.length : !payload.relations.length" @click="simulateCounterfactual">模拟移除</el-button>
          </div>
          <el-alert v-if="cfScenario" :title="cfScenario.explanation" :type="cfScenario.lost_support.length ? 'warning' : 'success'" :closable="false" show-icon class="cf-scenario-alert" />
          <div v-if="cfScenario?.lost_support.length" class="cf-lost">
            <div v-for="item in cfScenario.lost_support" :key="item.seq"><b>P{{ item.seq }}</b> 失去支撑：{{ item.reason }}</div>
          </div>
        </div>
        <p class="ai-disclaimer">{{ cfResult.disclaimer }}</p>
      </template>
      <template #footer><el-button @click="cfVisible = false">关闭</el-button></template>
    </el-dialog>
    <el-dialog v-model="commentaryVisible" title="论证讲评" width="min(880px, 94vw)" append-to-body>
      <div v-if="commentaryLoading" class="ai-loading">正在生成讲评…</div>
      <template v-else-if="commentary">
        <div class="ai-head">
          <div><span class="section-label">ARGUMENT COMMENTARY</span><p>基于当前标注结构生成带 P 编号引用的讲评与改进建议，仅供教学参考。</p></div>
          <div class="commentary-head-actions">
            <el-tag :type="commentary.llm_used ? 'success' : 'info'" effect="plain">{{ commentary.llm_used ? `大模型生成${commentary.llm_model ? ' · ' + commentary.llm_model : ''}` : '离线模板' }}</el-tag>
            <el-button v-if="!commentary.llm_used" size="small" :loading="commentaryLoading" @click="enhanceWithLlm">使用大模型增强</el-button>
            <el-button size="small" link type="primary" @click="openLlmConfig(null)">大模型设置</el-button>
          </div>
        </div>
        <p v-if="!commentary.llm_used && !commentary.llm_available" class="muted llm-config-tip">当前账号尚未配置大模型：点击「使用大模型增强」会先弹出配置窗口；配置按账号保存，下次直接生效。</p>
        <el-alert v-if="commentary.fallback_reason" :title="commentary.fallback_reason" type="warning" :closable="false" show-icon />
        <div class="commentary-sections">
          <section v-for="(section, sectionIndex) in commentary.sections" :key="`${section.id}-${sectionIndex}`" class="commentary-section">
            <h3>{{ section.title }}</h3>
            <div v-for="(item, index) in section.items" :key="index" class="commentary-item">
              <p>{{ item.text }}<span v-if="item.refs.length" class="commentary-refs"><el-button v-for="seq in item.refs" :key="seq" link type="primary" size="small" @click="focusProposition(seq - 1); commentaryVisible = false">P{{ seq }}</el-button></span></p>
            </div>
          </section>
        </div>
        <p class="ai-disclaimer">{{ commentary.disclaimer }}</p>
      </template>
      <el-empty v-else description="暂无讲评内容" :image-size="60" />
      <template #footer>
        <div class="suggest-footer">
          <span class="suggest-footer-hint">讲评仅作结构/教学参考，不会修改标注</span>
          <div class="suggest-footer-actions">
            <el-button :disabled="!commentary" @click="copyCommentary">复制讲评</el-button>
            <el-button type="primary" @click="commentaryVisible = false">关闭</el-button>
          </div>
        </div>
      </template>
    </el-dialog>
    <el-dialog v-model="llmConfigVisible" title="大模型配置（当前账号）" width="min(580px, 94vw)" append-to-body>
      <div v-loading="llmConfigLoading">
        <p class="llm-config-intro">用于「论证讲评 → 使用大模型增强」与「智能预标注 → 使用大模型生成候选」。配置按当前登录账号保存在本机后端数据库，其他账号互不影响；API Key 不会回显，也不会写入讲评或候选结果。</p>
        <el-alert v-if="llmConfigMeta && !llmConfigMeta.configured" title="当前账号尚未配置大模型：填写并保存后即可使用大模型增强与候选生成" type="info" :closable="false" show-icon />
        <el-alert v-else-if="llmConfigMeta?.source === 'env'" title="当前生效的是环境变量配置；保存后将改为当前账号的专属配置" type="info" :closable="false" show-icon />
        <el-alert v-else-if="llmConfigMeta?.source === 'user'" :title="`当前生效：账号配置（${llmConfigMeta.base_url} · ${llmConfigMeta.model}）`" type="success" :closable="false" show-icon />
        <el-form label-position="top" class="llm-config-form" @submit.prevent="saveLlmConfig()">
          <el-form-item label="接口地址（OpenAI 兼容 Base URL）">
            <el-input v-model="llmConfig.base_url" placeholder="例如 https://api.deepseek.com/v1 或 http://127.0.0.1:11434/v1" />
          </el-form-item>
          <el-form-item label="模型名称">
            <el-input v-model="llmConfig.model" placeholder="例如 deepseek-chat / gpt-4o-mini / qwen2.5:7b" />
          </el-form-item>
          <el-form-item :label="llmConfigMeta?.api_key_set ? 'API Key（已保存，留空则保持不变）' : 'API Key（本地 Ollama 等可留空）'">
            <el-input v-model="llmConfig.api_key" type="password" show-password autocomplete="off" :placeholder="llmConfigMeta?.api_key_set ? '已保存，留空保持不变' : '例如 sk-...（可留空）'" />
          </el-form-item>
          <el-form-item label="超时时间（秒）">
            <el-input-number v-model="llmConfig.timeout_sec" :min="3" :max="120" />
          </el-form-item>
        </el-form>
        <p class="muted llm-config-hint">后端会以 POST {接口地址}/chat/completions 调用模型；失败或超时会自动回退离线模板 / 规则引擎并提示原因。接口地址需以 http:// 或 https:// 开头。若需更换 Key 或改用无需 Key 的服务，可先点「清除账号配置」再保存。</p>
      </div>
      <template #footer>
        <div class="suggest-footer">
          <el-button v-if="llmConfigMeta?.user_saved" :loading="llmConfigSaving" @click="clearLlmConfig">清除账号配置</el-button>
          <span v-else class="suggest-footer-hint">配置仅影响当前登录账号，保存后下次直接生效</span>
          <div class="suggest-footer-actions">
            <el-button @click="llmConfigVisible = false">取消</el-button>
            <el-button :loading="llmConfigSaving" @click="saveLlmConfig(false)">保存</el-button>
            <el-button type="primary" :loading="llmConfigSaving" @click="saveLlmConfig(true)">保存并使用</el-button>
          </div>
        </div>
      </template>
    </el-dialog>
    <el-dialog v-model="evalVisible" title="预标注评测" width="min(860px, 94vw)" append-to-body>
      <template v-if="evaluation">
        <div class="ai-head">
          <div><span class="section-label">PRE-ANNOTATION EVALUATION</span><p>对比“智能预标注建议”与“当前标注”，统计采纳、改标与忽略情况；保存后刷新可重新评测。</p></div>
        </div>
        <div class="eval-stats">
          <div><b>{{ evaluation.elements.total }}</b><small>建议要素</small></div>
          <div><b>{{ percent(evaluation.elements.acceptance_rate) }}</b><small>要素采纳率</small></div>
          <div><b>{{ evaluation.elements.label_modified }}</b><small>改标数</small></div>
          <div><b>{{ evaluation.elements.ignored }}</b><small>忽略数</small></div>
          <div><b>{{ percent(evaluation.relations.acceptance_rate) }}</b><small>关系命中率</small></div>
          <div><b>{{ evaluation.manual_extras }}</b><small>人工新增</small></div>
        </div>
        <div class="ai-section">
          <h3>按建议标签统计</h3>
          <el-table :data="evaluation.elements.by_label" size="small" stripe>
            <el-table-column prop="label" label="建议标签" width="120" />
            <el-table-column prop="total" label="总数" width="80" />
            <el-table-column prop="adopted" label="采纳" width="80" />
            <el-table-column prop="label_modified" label="改标" width="80" />
            <el-table-column prop="ignored" label="忽略" width="80" />
            <el-table-column label="采纳率" min-width="110"><template #default="scope">{{ percent(scope.row.acceptance_rate) }}</template></el-table-column>
            <template #empty><el-empty description="当前文本没有可评测的预标注建议" :image-size="56" /></template>
          </el-table>
        </div>
        <div class="ai-section">
          <h3>关系建议</h3>
          <p class="muted">关系建议 {{ evaluation.relations.total }} 条，命中 {{ evaluation.relations.adopted }} 条，未采纳 {{ evaluation.relations.ignored }} 条，采纳率 {{ percent(evaluation.relations.acceptance_rate) }}。</p>
        </div>
        <p class="ai-disclaimer">指标口径：按字符区间与文本对齐；同区间不同标签记为改标，未出现在当前标注中记为忽略。</p>
      </template>
      <el-empty v-else description="暂无评测结果" :image-size="60" />
      <template #footer><el-button @click="evalVisible = false">关闭</el-button></template>
    </el-dialog>
  </div>
</template>

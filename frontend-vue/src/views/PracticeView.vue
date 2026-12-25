<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { apiError, http } from '../api/client'

type PracticeCase = { case_id: number; title: string; document_content: string }
type Proposition = { text: string; type_code: string; subtype_code?: string }
const cases = ref<PracticeCase[]>([])
const activeId = ref<number | null>(null)
const activeCase = ref<PracticeCase | null>(null)
const props = ref<Proposition[]>([])
const standardAnswer = ref<Proposition[]>([])
const selectedText = ref('')
const label = ref('SF')
const subtype = ref('GM-L')
const submitted = ref(false)
const error = ref('')
const loading = ref(false)
const matchCount = computed(() => props.value.filter((prop) => standardAnswer.value.some((answer) => answer.text === prop.text && answer.type_code === prop.type_code && answer.subtype_code === prop.subtype_code)).length)
async function loadCases() {
  try { cases.value = (await http.get<PracticeCase[]>('/practice/cases')).data; if (cases.value[0]) await openCase(cases.value[0].case_id) }
  catch (reason) { error.value = String(apiError(reason)) }
}
async function openCase(id: number) {
  activeId.value = id
  submitted.value = false
  standardAnswer.value = []
  try {
    const data = (await http.get(`/practice/case/${id}`)).data
    activeCase.value = data
    props.value = data.payload.propositions ?? []
    submitted.value = data.submitted
    standardAnswer.value = data.standard_answer?.propositions ?? []
  } catch (reason) { error.value = String(apiError(reason)) }
}
function addProp() {
  if (!selectedText.value.trim()) return
  props.value.push({ text: selectedText.value.trim(), type_code: label.value, ...(label.value === 'GM' ? { subtype_code: subtype.value } : {}) })
  selectedText.value = ''
}
async function save(submit = false) {
  if (!activeId.value) return
  loading.value = true
  error.value = ''
  try {
    const data = (await http.put(`/practice/case/${activeId.value}`, { payload: { propositions: props.value, relations: [] }, submitted: submit })).data
    submitted.value = submit
    if (submit) standardAnswer.value = data.standard_answer.propositions ?? []
  } catch (reason) { error.value = String(apiError(reason)) } finally { loading.value = false }
}
function captureSelection() { selectedText.value = window.getSelection()?.toString().trim() || '' }
onMounted(loadCases)
</script>

<template>
  <div class="page-column practice-page">
    <div class="page-heading"><div><span class="section-label">ISOLATED PRACTICE</span><h1>学生练习</h1><p>练习数据使用独立数据表，不会进入正式标注、裁定或导出流程。</p></div><el-tag type="success" effect="plain">practice_drafts</el-tag></div>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <div class="practice-case-tabs"><el-button v-for="item in cases" :key="item.case_id" :type="activeId === item.case_id ? 'primary' : 'default'" plain @click="openCase(item.case_id)">{{ item.title }}</el-button></div>
    <div v-if="activeCase" class="practice-grid"><section class="surface"><div class="surface-heading"><div><span class="surface-index">CASE</span><h2>{{ activeCase.title }}</h2></div></div><article class="practice-original" @mouseup="captureSelection">{{ activeCase.document_content }}</article><el-input v-model="selectedText" placeholder="选取原文片段或输入命题"/><div class="practice-controls"><el-select v-model="label"><el-option v-for="code in ['SF','GF','SM','GM','IS','AS','SS','JG','JD','Non-O']" :key="code" :label="code" :value="code"/></el-select><el-select v-if="label === 'GM'" v-model="subtype"><el-option v-for="code in ['GM-L','GM-I','GM-U','GM-M','GM-O']" :key="code" :label="code" :value="code"/></el-select><el-button type="primary" @click="addProp">添加命题</el-button></div><div class="practice-prop-list"><div v-for="(prop, index) in props" :key="`${prop.text}-${index}`"><span>P{{ index + 1 }}</span><b>{{ prop.type_code }}{{ prop.subtype_code ? ` · ${prop.subtype_code}` : '' }}</b><p>{{ prop.text }}</p><el-button link type="danger" @click="props.splice(index, 1)">删除</el-button></div></div><el-button type="primary" :loading="loading" :disabled="!props.length" @click="save(true)">提交练习并比对</el-button><el-button :loading="loading" @click="save(false)">保存草稿</el-button></section>
      <section class="surface"><div class="surface-heading"><div><span class="surface-index">REFERENCE</span><h2>标准答案</h2></div><el-tag v-if="submitted" type="success" effect="plain">匹配 {{ matchCount }} / {{ standardAnswer.length }}</el-tag><el-tag v-else effect="plain">提交后显示</el-tag></div><div v-if="submitted" class="answer-list"><div v-for="(answer, index) in standardAnswer" :key="index" class="answer-row" :class="{ matched: props.some((prop) => prop.text === answer.text && prop.type_code === answer.type_code && prop.subtype_code === answer.subtype_code) }"><span>P{{ index + 1 }}</span><b>{{ answer.type_code }}{{ answer.subtype_code ? ` · ${answer.subtype_code}` : '' }}</b><p>{{ answer.text }}</p></div></div><el-empty v-else description="完成标注后提交练习查看标准答案"/><p class="isolation-note">草稿与答案仅限当前学生账号读取。</p></section></div>
  </div>
</template>

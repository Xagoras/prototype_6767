<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { apiError, http } from '../api/client'

type Task = { task_id: number; name: string; status: string }
type ExportRecord = { export_id: number; task_id: number; format: string; created_at: string }
const tasks = ref<Task[]>([])
const records = ref<ExportRecord[]>([])
const error = ref('')
const loading = ref(false)
async function load() {
  try {
    const [taskData, recordData] = await Promise.all([http.get<Task[]>('/task'), http.get<ExportRecord[]>('/export/records')])
    tasks.value = taskData.data
    records.value = recordData.data
  } catch (reason) { error.value = String(apiError(reason)) }
}
async function exportTask(task: Task) {
  loading.value = true
  error.value = ''
  try {
    const response = await http.post(`/export/task/${task.task_id}?format=json`, null, { responseType: 'blob' })
    const url = URL.createObjectURL(response.data)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `task-${task.task_id}.json`
    anchor.click()
    URL.revokeObjectURL(url)
    await load()
  } catch (reason) { error.value = String(apiError(reason)) } finally { loading.value = false }
}
onMounted(load)
</script>

<template>
  <div class="page-column"><div class="page-heading"><div><span class="section-label">FINAL DATA OUTPUT</span><h1>导出中心</h1><p>仅导出已入库终版；每次导出操作会记录到审计列表。</p></div><el-tag effect="plain">JSON</el-tag></div>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <section class="surface"><div class="surface-heading"><div><span class="surface-index">01</span><h2>可导出任务</h2></div></div><el-table :data="tasks" stripe><el-table-column prop="name" label="任务" min-width="250"/><el-table-column prop="status" label="流程状态" width="150"/><el-table-column label="操作" width="150"><template #default="scope"><el-button type="primary" plain :loading="loading" :disabled="scope.row.status !== 'finalized'" @click="exportTask(scope.row)">导出 JSON</el-button></template></el-table-column></el-table><el-empty v-if="!tasks.length" description="暂无可管理任务"/></section>
    <section class="surface"><div class="surface-heading"><div><span class="surface-index">02</span><h2>导出记录</h2></div><span class="muted">{{ records.length }} 条</span></div><el-table :data="records" stripe><el-table-column prop="export_id" label="记录" width="90"/><el-table-column prop="task_id" label="任务 ID" width="120"/><el-table-column prop="format" label="格式" width="120"/><el-table-column label="导出时间" min-width="220"><template #default="scope">{{ new Date(scope.row.created_at).toLocaleString() }}</template></el-table-column></el-table><el-empty v-if="!records.length" description="导出记录将在这里显示"/></section>
  </div>
</template>

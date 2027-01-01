<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { apiError, blobApiError, http } from '../api/client'
import { taskStatusLabel, taskStatusTagType } from '../utils/status'

type Task = { task_id: number; name: string; status: string }
type ExportRecord = { export_id: number; task_id: number; format: string; created_at: string }
interface EvalRow {
  label: string
  total: number
  adopted: number
  label_modified: number
  ignored: number
  acceptance_rate: number
}
interface EvalTaskRow {
  task_id: number
  task_name: string
  element_total: number
  element_adopted: number
  element_modified: number
  element_ignored: number
  acceptance_rate: number
  modification_rate: number
  relation_total: number
  relation_adopted: number
  relation_ignored: number
  relation_acceptance_rate: number
  manual_extras: number
}
interface EvalSummary {
  overview: {
    total_tasks: number
    element_total: number
    element_adopted: number
    element_modified: number
    element_ignored: number
    relation_total: number
    relation_adopted: number
    relation_ignored: number
    manual_extras: number
    acceptance_rate: number
    modification_rate: number
    relation_acceptance_rate: number
  }
  by_label: EvalRow[]
  tasks: EvalTaskRow[]
}
const tasks = ref<Task[]>([])
const records = ref<ExportRecord[]>([])
const evaluation = ref<EvalSummary | null>(null)
const evalError = ref('')
const error = ref('')
const loading = ref(false)
const exportingId = ref<number | null>(null)
const percent = (rate: number) => `${Math.round((Number(rate) || 0) * 100)}%`
async function loadEvaluation() {
  evalError.value = ''
  try {
    evaluation.value = (await http.get<EvalSummary>('/evaluation/suggestions')).data
  } catch (reason) {
    // 评测区块失败不影响导出主流程
    evalError.value = String(apiError(reason))
  }
}
async function load() {
  loading.value = true
  error.value = ''
  try {
    const [taskData, recordData] = await Promise.all([http.get<Task[]>('/task'), http.get<ExportRecord[]>('/export/records')])
    tasks.value = taskData.data
    records.value = recordData.data
  } catch (reason) { error.value = String(apiError(reason)) } finally { loading.value = false }
  await loadEvaluation()
}
async function exportTask(task: Task) {
  if (exportingId.value !== null) return
  exportingId.value = task.task_id
  error.value = ''
  try {
    const response = await http.post(`/export/task/${task.task_id}?format=json`, null, { responseType: 'blob' })
    const url = URL.createObjectURL(response.data)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `task-${task.task_id}.json`
    anchor.style.display = 'none'
    document.body.appendChild(anchor)
    anchor.click()
    document.body.removeChild(anchor)
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    ElMessage.success('导出已开始，记录已写入导出列表')
    await load()
  } catch (reason) {
    // 响应是 Blob，需先解析其中的 JSON detail（如 409“尚无确认终版”）
    const message = await blobApiError(reason)
    error.value = message
    ElMessage.error(message)
  } finally { exportingId.value = null }
}
onMounted(load)
</script>

<template>
  <div class="page-column"><div class="page-heading"><div><span class="section-label">FINAL DATA OUTPUT</span><h1>导出中心</h1><p>仅导出已入库终版；每次导出操作会记录到审计列表。</p></div><el-tag effect="plain">JSON</el-tag></div>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <section class="surface"><div class="surface-heading"><div><span class="surface-index">01</span><h2>可导出任务</h2></div><span class="muted">仅「已定稿」任务可导出</span></div><el-table :data="tasks" stripe v-loading="loading"><el-table-column prop="name" label="任务" min-width="250"/><el-table-column label="流程状态" width="150"><template #default="scope"><el-tag :type="taskStatusTagType(scope.row.status)" effect="plain">{{ taskStatusLabel(scope.row.status) }}</el-tag></template></el-table-column><el-table-column label="操作" width="170"><template #default="scope"><el-button type="primary" plain :loading="exportingId === scope.row.task_id" :disabled="scope.row.status !== 'finalized' || (exportingId !== null && exportingId !== scope.row.task_id)" :title="scope.row.status !== 'finalized' ? '需先在冲突裁定中完成终版入库' : ''" @click="exportTask(scope.row)">导出 JSON</el-button></template></el-table-column><template #empty><el-empty description="暂无可管理任务" :image-size="56" /></template></el-table></section>
    <section class="surface"><div class="surface-heading"><div><span class="surface-index">02</span><h2>导出记录</h2></div><span class="muted">{{ records.length }} 条</span></div><el-table :data="records" stripe><el-table-column prop="export_id" label="记录" width="90"/><el-table-column prop="task_id" label="任务 ID" width="120"/><el-table-column prop="format" label="格式" width="120"/><el-table-column label="导出时间" min-width="220"><template #default="scope">{{ new Date(scope.row.created_at).toLocaleString() }}</template></el-table-column><template #empty><el-empty description="导出记录将在这里显示" :image-size="56" /></template></el-table></section>
    <section class="surface">
      <div class="surface-heading"><div><span class="surface-index">03</span><h2>预标注效果评测</h2></div><span class="muted">{{ evaluation ? `${evaluation.overview.total_tasks} 个已定稿任务` : '' }}</span></div>
      <el-alert v-if="evalError" :title="`评测数据加载失败：${evalError}`" type="warning" show-icon :closable="false" />
      <template v-if="evaluation">
        <div class="eval-stats">
          <div><b>{{ percent(evaluation.overview.acceptance_rate) }}</b><small>要素采纳率</small></div>
          <div><b>{{ percent(evaluation.overview.modification_rate) }}</b><small>改标率</small></div>
          <div><b>{{ percent(evaluation.overview.relation_acceptance_rate) }}</b><small>关系命中率</small></div>
          <div><b>{{ evaluation.overview.element_total }}</b><small>建议要素总数</small></div>
          <div><b>{{ evaluation.overview.element_adopted }}</b><small>被采纳</small></div>
          <div><b>{{ evaluation.overview.manual_extras }}</b><small>人工新增</small></div>
        </div>
        <el-table :data="evaluation.tasks" stripe size="small">
          <el-table-column prop="task_name" label="已定稿任务" min-width="200" />
          <el-table-column prop="element_total" label="建议" width="66" />
          <el-table-column prop="element_adopted" label="采纳" width="66" />
          <el-table-column prop="element_modified" label="改标" width="66" />
          <el-table-column prop="element_ignored" label="忽略" width="66" />
          <el-table-column label="采纳率" width="84"><template #default="scope">{{ percent(scope.row.acceptance_rate) }}</template></el-table-column>
          <el-table-column label="关系命中率" width="100"><template #default="scope">{{ percent(scope.row.relation_acceptance_rate) }}</template></el-table-column>
          <el-table-column prop="manual_extras" label="人工新增" width="86" />
          <template #empty><el-empty description="尚无已定稿任务可评测" :image-size="56" /></template>
        </el-table>
        <template v-if="evaluation.by_label.length">
          <h3 class="eval-subtitle">按建议标签汇总</h3>
          <el-table :data="evaluation.by_label" stripe size="small">
            <el-table-column prop="label" label="建议标签" width="120" />
            <el-table-column prop="total" label="总数" width="80" />
            <el-table-column prop="adopted" label="采纳" width="80" />
            <el-table-column prop="label_modified" label="改标" width="80" />
            <el-table-column prop="ignored" label="忽略" width="80" />
            <el-table-column label="采纳率" min-width="110"><template #default="scope">{{ percent(scope.row.acceptance_rate) }}</template></el-table-column>
          </el-table>
        </template>
        <p class="muted evaluation-note">口径：按字符区间与文本对齐；同区间不同标签记为改标，未出现在终版中记为忽略。</p>
      </template>
    </section>
  </div>
</template>

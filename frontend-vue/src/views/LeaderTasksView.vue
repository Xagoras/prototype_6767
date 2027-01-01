<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { apiError, http } from '../api/client'
import { useAuthStore } from '../stores/auth'
import { taskStatusLabel, taskStatusTagType } from '../utils/status'

type Task = { task_id: number; name: string; document_content: string; assign_label_users: number[]; assign_review_users: number[]; status: string; created_at: string }
type Person = { user_id: number; username: string; display_name: string; roles: string[]; review_permit: boolean }
const tasks = ref<Task[]>([])
const people = ref<Person[]>([])
const loading = ref(false)
const creating = ref(false)
const saving = ref(false)
const uploading = ref(false)
const deletingId = ref<number | null>(null)
const auth = useAuthStore()
const error = ref('')
const assignError = ref('')
const createForm = reactive({ name: '', document_content: '' })
const assignVisible = ref(false)
const activeTask = ref<Task | null>(null)
const assignment = reactive({ label_user_ids: [] as number[], review_user_ids: [] as number[] })
const uploadInput = ref<HTMLInputElement | null>(null)
const uploadTargetId = ref<number | null>(null)
async function load() {
  loading.value = true
  try {
    const [taskResponse, peopleResponse] = await Promise.all([http.get<Task[]>('/task'), http.get<Person[]>('/task/assignees')])
    tasks.value = taskResponse.data
    people.value = peopleResponse.data
  } catch (reason) { error.value = String(apiError(reason)) } finally { loading.value = false }
}
async function createTask() {
  if (creating.value) return
  if (createForm.name.trim().length === 0 || createForm.document_content.trim().length < 10) {
    error.value = '请填写任务名称，并输入至少 10 个字符的判决理由文本'
    return
  }
  creating.value = true
  error.value = ''
  try {
    await http.post('/task', { name: createForm.name.trim(), document_content: createForm.document_content })
    createForm.name = ''
    createForm.document_content = ''
    ElMessage.success('任务已创建')
    await load()
  } catch (reason) {
    const message = String(apiError(reason))
    error.value = message
    ElMessage.error(message)
  } finally { creating.value = false }
}
function openAssign(task: Task) {
  activeTask.value = task
  assignError.value = ''
  assignment.label_user_ids = [...task.assign_label_users]
  assignment.review_user_ids = [...task.assign_review_users]
  assignVisible.value = true
}
async function saveAssignment() {
  if (!activeTask.value || saving.value) return
  saving.value = true
  assignError.value = ''
  try {
    await http.put(`/task/${activeTask.value.task_id}/assign`, assignment)
    assignVisible.value = false
    ElMessage.success('人员分配已保存')
    await load()
  } catch (reason) {
    assignError.value = String(apiError(reason))
  } finally { saving.value = false }
}
async function deleteTask(task: Task) {
  if (deletingId.value !== null) return
  try {
    await ElMessageBox.confirm(
      `确定删除任务「${task.name}」吗？该任务的标注版本、终版与导出记录将一并删除，且不可恢复。`,
      '删除任务',
      { confirmButtonText: '确认删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  deletingId.value = task.task_id
  error.value = ''
  try {
    await http.delete(`/task/${task.task_id}`)
    ElMessage.success('任务已删除')
    await load()
  } catch (reason) {
    const message = String(apiError(reason))
    error.value = message
    ElMessage.error(message)
  } finally { deletingId.value = null }
}
function pickUpload(task: Task) {
  uploadTargetId.value = task.task_id
  uploadInput.value?.click()
}
async function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = '' // 允许连续选择同一文件再次上传
  if (!file || uploadTargetId.value === null || uploading.value) return
  const task = tasks.value.find((item) => item.task_id === uploadTargetId.value)
  if (!task) return
  if (task.document_content.trim()) {
    try {
      await ElMessageBox.confirm('上传文书将替换该任务当前的全部文本，确认继续？', '上传文书', {
        confirmButtonText: '替换文书', cancelButtonText: '取消', type: 'warning',
      })
    } catch {
      return
    }
  }
  uploading.value = true
  error.value = ''
  try {
    const data = new FormData()
    data.append('file', file)
    const response = await http.post(`/task/${task.task_id}/document`, data)
    ElMessage.success(`文书已上传，共 ${response.data.character_count} 字符`)
    await load()
  } catch (reason) {
    const message = String(apiError(reason))
    error.value = message
    ElMessage.error(message)
  } finally {
    uploading.value = false
    uploadTargetId.value = null
  }
}
onMounted(load)
</script>

<template>
  <div class="page-column">
    <div class="page-heading"><div><span class="section-label">PROJECT OPERATIONS</span><h1>标注任务</h1><p>创建文书任务、导入材料，并为每个任务分别配置标注人与裁定人。</p></div><el-tag type="success" effect="plain">本地 SQLite</el-tag></div>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <section class="surface"><div class="surface-heading"><div><span class="surface-index">01</span><h2>新建正式任务</h2></div><span class="muted">仅负责人可创建</span></div>
      <el-form :model="createForm" label-position="top" class="task-create-grid">
        <el-form-item label="任务名称"><el-input v-model="createForm.name" placeholder="例如：民事合同纠纷标注批次 A" maxlength="160" /></el-form-item>
        <el-form-item label="判决理由文本"><el-input v-model="createForm.document_content" type="textarea" :rows="4" placeholder="粘贴裁判文书理由（至少 10 个字符）；创建后可用「上传文书」导入 PDF / Word / TXT 并替换当前文本" /></el-form-item>
        <el-button type="primary" :loading="creating" :disabled="createForm.document_content.trim().length < 10 || !createForm.name.trim()" @click="createTask">创建任务</el-button>
      </el-form>
    </section>
    <section class="surface"><div class="surface-heading"><div><span class="surface-index">02</span><h2>任务列表</h2></div><span class="muted">{{ tasks.length }} 个项目</span></div>
      <el-table :data="tasks" stripe v-loading="loading">
        <el-table-column label="任务" min-width="240"><template #default="scope"><b>{{ scope.row.name }}</b><small class="table-sub">#{{ scope.row.task_id }} · {{ scope.row.document_content.length }} 字符</small></template></el-table-column>
        <el-table-column label="标注人员" min-width="160"><template #default="scope">{{ scope.row.assign_label_users.length }} 人</template></el-table-column>
        <el-table-column label="裁定人员" min-width="160"><template #default="scope">{{ scope.row.assign_review_users.length }} 人</template></el-table-column>
        <el-table-column label="状态" width="130"><template #default="scope"><el-tag :type="taskStatusTagType(scope.row.status)" effect="plain">{{ taskStatusLabel(scope.row.status) }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="320" fixed="right"><template #default="scope"><el-button link type="primary" @click="openAssign(scope.row)">分配人员</el-button><el-button link :loading="uploading && uploadTargetId === scope.row.task_id" :disabled="scope.row.status === 'finalized'" :title="scope.row.status === 'finalized' ? '任务已定稿，不能替换文书' : ''" @click="pickUpload(scope.row)">上传文书</el-button><RouterLink v-if="auth.isReviewer" class="table-link" :to="`/review?task=${scope.row.task_id}`">裁定队列</RouterLink><el-button link type="danger" :loading="deletingId === scope.row.task_id" :disabled="deletingId !== null && deletingId !== scope.row.task_id" @click="deleteTask(scope.row)">删除</el-button></template></el-table-column>
        <template #empty><el-empty description="还没有任务，先在上方创建" :image-size="60" /></template>
      </el-table>
      <input ref="uploadInput" class="hidden-input" type="file" accept=".pdf,.docx,.txt" @change="onFileChange" />
    </section>
    <el-dialog v-model="assignVisible" title="任务人员分配" width="min(620px, 92vw)">
      <div v-if="activeTask" class="assign-dialog"><p class="muted">{{ activeTask.name }} · 分配清单由后端按账号真实角色验证。</p>
        <el-alert v-if="assignError" :title="assignError" type="error" show-icon :closable="false" />
        <el-form label-position="top"><el-form-item label="标注员"><el-select v-model="assignment.label_user_ids" multiple placeholder="选择标注员"><el-option v-for="person in people.filter((p) => p.roles.includes('labeler'))" :key="person.user_id" :label="`${person.display_name} (${person.username})`" :value="person.user_id" /></el-select></el-form-item><el-form-item label="裁定者（必须有 review_permit）"><el-select v-model="assignment.review_user_ids" multiple placeholder="选择裁定者"><el-option v-for="person in people.filter((p) => p.review_permit)" :key="person.user_id" :label="`${person.display_name} (${person.username})`" :value="person.user_id" /></el-select></el-form-item></el-form>
      </div>
      <template #footer><el-button @click="assignVisible = false">取消</el-button><el-button type="primary" :loading="saving" @click="saveAssignment">保存分配</el-button></template>
    </el-dialog>
  </div>
</template>

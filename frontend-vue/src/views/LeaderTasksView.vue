<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { apiError, http } from '../api/client'
import { useAuthStore } from '../stores/auth'

type Task = { task_id: number; name: string; document_content: string; assign_label_users: number[]; assign_review_users: number[]; status: string; created_at: string }
type Person = { user_id: number; username: string; display_name: string; roles: string[]; review_permit: boolean }
const tasks = ref<Task[]>([])
const people = ref<Person[]>([])
const loading = ref(false)
const auth = useAuthStore()
const error = ref('')
const createForm = reactive({ name: '', document_content: '' })
const assignVisible = ref(false)
const activeTask = ref<Task | null>(null)
const assignment = reactive({ label_user_ids: [] as number[], review_user_ids: [] as number[] })
const uploadInput = ref<HTMLInputElement | null>(null)
async function load() {
  loading.value = true
  try {
    const [taskResponse, peopleResponse] = await Promise.all([http.get<Task[]>('/task'), http.get<Person[]>('/task/assignees')])
    tasks.value = taskResponse.data
    people.value = peopleResponse.data
  } catch (reason) { error.value = String(apiError(reason)) } finally { loading.value = false }
}
async function createTask() {
  error.value = ''
  try { await http.post('/task', createForm); createForm.name = ''; createForm.document_content = ''; await load() }
  catch (reason) { error.value = String(apiError(reason)) }
}
function openAssign(task: Task) {
  activeTask.value = task
  assignment.label_user_ids = [...task.assign_label_users]
  assignment.review_user_ids = [...task.assign_review_users]
  assignVisible.value = true
}
async function saveAssignment() {
  if (!activeTask.value) return
  try {
    await http.put(`/task/${activeTask.value.task_id}/assign`, assignment)
    assignVisible.value = false
    await load()
  } catch (reason) { error.value = String(apiError(reason)) }
}
async function uploadDocument(file?: File) {
  if (!file || !activeTask.value) return
  const data = new FormData()
  data.append('file', file)
  try { await http.post(`/task/${activeTask.value.task_id}/document`, data); await load() }
  catch (reason) { error.value = String(apiError(reason)) }
}
onMounted(load)
</script>

<template>
  <div class="page-column">
    <div class="page-heading"><div><span class="section-label">PROJECT OPERATIONS</span><h1>标注任务</h1><p>创建文书任务、导入材料，并为每个任务分别配置标注人与裁定人。</p></div><el-tag type="success" effect="plain">本地 SQLite</el-tag></div>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <section class="surface"><div class="surface-heading"><div><span class="surface-index">01</span><h2>新建正式任务</h2></div><span class="muted">仅负责人可创建</span></div>
      <el-form :model="createForm" label-position="top" class="task-create-grid">
        <el-form-item label="任务名称"><el-input v-model="createForm.name" placeholder="例如：民事合同纠纷标注批次 A" /></el-form-item>
        <el-form-item label="判决理由文本"><el-input v-model="createForm.document_content" type="textarea" :rows="4" placeholder="粘贴裁判文书理由，或创建后上传 PDF / Word / TXT" /></el-form-item>
        <el-button type="primary" :disabled="createForm.document_content.trim().length < 10 || !createForm.name.trim()" @click="createTask">创建任务</el-button>
      </el-form>
    </section>
    <section class="surface"><div class="surface-heading"><div><span class="surface-index">02</span><h2>任务列表</h2></div><span class="muted">{{ tasks.length }} 个项目</span></div>
      <el-table :data="tasks" stripe v-loading="loading">
        <el-table-column label="任务" min-width="240"><template #default="scope"><b>{{ scope.row.name }}</b><small class="table-sub">#{{ scope.row.task_id }} · {{ scope.row.document_content.length }} 字符</small></template></el-table-column>
        <el-table-column label="标注人员" min-width="160"><template #default="scope">{{ scope.row.assign_label_users.length }} 人</template></el-table-column>
        <el-table-column label="裁定人员" min-width="160"><template #default="scope">{{ scope.row.assign_review_users.length }} 人</template></el-table-column>
        <el-table-column label="状态" width="130"><template #default="scope"><el-tag effect="plain">{{ scope.row.status }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="230" fixed="right"><template #default="scope"><el-button link type="primary" @click="openAssign(scope.row)">分配人员</el-button><el-button link @click="activeTask = scope.row; uploadInput?.click()">上传文书</el-button><RouterLink v-if="auth.isReviewer" class="table-link" :to="`/review?task=${scope.row.task_id}`">裁定队列</RouterLink></template></el-table-column>
      </el-table>
      <input ref="uploadInput" class="hidden-input" type="file" accept=".pdf,.docx,.txt" @change="uploadDocument(($event.target as HTMLInputElement).files?.[0])" />
    </section>
    <el-dialog v-model="assignVisible" title="任务人员分配" width="min(620px, 92vw)">
      <div v-if="activeTask" class="assign-dialog"><p class="muted">{{ activeTask.name }} · 分配清单由后端按账号真实角色验证。</p>
        <el-form label-position="top"><el-form-item label="标注员"><el-select v-model="assignment.label_user_ids" multiple placeholder="选择标注员"><el-option v-for="person in people.filter((p) => p.roles.includes('labeler'))" :key="person.user_id" :label="`${person.display_name} (${person.username})`" :value="person.user_id" /></el-select></el-form-item><el-form-item label="裁定者（必须有 review_permit）"><el-select v-model="assignment.review_user_ids" multiple placeholder="选择裁定者"><el-option v-for="person in people.filter((p) => p.review_permit)" :key="person.user_id" :label="`${person.display_name} (${person.username})`" :value="person.user_id" /></el-select></el-form-item></el-form>
      </div>
      <template #footer><el-button @click="assignVisible = false">取消</el-button><el-button type="primary" @click="saveAssignment">保存分配</el-button></template>
    </el-dialog>
  </div>
</template>

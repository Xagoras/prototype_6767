<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { apiError, http } from '../api/client'
import { taskStatusLabel, taskStatusTagType } from '../utils/status'

type Task = { task_id: number; name: string; document_content: string; status: string; created_at: string }
const tasks = ref<Task[]>([])
const error = ref('')
const loading = ref(false)
onMounted(async () => {
  loading.value = true
  try { tasks.value = (await http.get<Task[]>('/label/tasks')).data }
  catch (reason) { error.value = String(apiError(reason)) }
  finally { loading.value = false }
})
</script>

<template>
  <div class="page-column"><div class="page-heading"><div><span class="section-label">MY ASSIGNED WORK</span><h1>标注作业</h1><p>这里只列出后端按当前账号 ID 分配的正式任务。</p></div><el-tag effect="plain">{{ tasks.length }} 项待办</el-tag></div><el-alert v-if="error" :title="error" type="error" show-icon :closable="false"/><div class="task-cards" v-loading="loading"><article v-for="task in tasks" :key="task.task_id" class="task-card"><div class="task-card-top"><el-tag :type="taskStatusTagType(task.status)" effect="plain">{{ taskStatusLabel(task.status) }}</el-tag><small>#{{ task.task_id }}</small></div><h2>{{ task.name }}</h2><p>{{ task.document_content.slice(0, 170) }}{{ task.document_content.length > 170 ? '…' : '' }}</p><div class="task-card-footer"><span>{{ task.document_content.length }} 字符 · 分配给当前账号</span><RouterLink :to="`/label/tasks/${task.task_id}`">开始标注 <b>→</b></RouterLink></div></article><el-empty v-if="!tasks.length && !loading" description="还没有分配给您的任务"/></div></div>
</template>

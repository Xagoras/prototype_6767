<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { apiError, http } from '../api/client'
import { useAuthStore, type Role } from '../stores/auth'

type Account = { user_id: number; username: string; display_name: string; roles: Role[]; review_permit: boolean; is_active: boolean }
const auth = useAuthStore()
const users = ref<Account[]>([])
const loading = ref(false)
const creating = ref(false)
const error = ref('')
const form = reactive({ username: '', password: '123456', display_name: '', roles: [] as Role[], review_permit: false })
const roleNames: Record<Role, string> = { admin: '系统管理员', project_leader: '项目负责人', labeler: '标注员', student: '练习学生' }
const formValid = () => form.username.trim().length >= 2 && form.password.length >= 6 && (form.roles.length > 0 || form.review_permit)
async function load() {
  loading.value = true
  try { users.value = (await http.get<Account[]>('/user')).data } catch (reason) { error.value = String(apiError(reason)) } finally { loading.value = false }
}
async function create() {
  if (creating.value) return
  if (!formValid()) {
    error.value = '登录账号至少 2 个字符、初始密码至少 6 位，并至少选择一个角色或附加裁定权限'
    return
  }
  creating.value = true
  error.value = ''
  try {
    await http.post('/user', { ...form, username: form.username.trim() })
    Object.assign(form, { username: '', password: '123456', display_name: '', roles: [], review_permit: false })
    ElMessage.success('账号已创建')
    await load()
  } catch (reason) {
    const message = String(apiError(reason))
    error.value = message
    ElMessage.error(message)
  } finally { creating.value = false }
}
async function toggle(account: Account, key: 'is_active' | 'review_permit', value: boolean) {
  error.value = ''
  try {
    await http.patch(`/user/${account.user_id}`, { [key]: value })
    ElMessage.success(key === 'is_active' ? (value ? '账号已启用' : '账号已停用') : (value ? '已授予裁定权限' : '已收回裁定权限'))
    await load()
  } catch (reason) {
    error.value = String(apiError(reason))
    ElMessage.error(error.value)
  }
}
async function rolesChanged(account: Account, roles: Role[]) {
  error.value = ''
  try { await http.patch(`/user/${account.user_id}`, { roles }); await load() }
  catch (reason) { error.value = String(apiError(reason)); ElMessage.error(error.value) }
}
onMounted(load)
</script>

<template>
  <div class="page-column">
    <div class="page-heading"><div><span class="section-label">IDENTITY & ACCESS</span><h1>账号与权限</h1><p>账号可同时拥有多个角色；裁定权由独立开关控制。</p></div><el-tag type="danger" effect="plain">管理员专属</el-tag></div>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <section class="surface"><div class="surface-heading"><div><span class="surface-index">01</span><h2>创建账号</h2></div><span class="muted">密码仅保存 bcrypt 哈希</span></div>
      <el-form :model="form" label-position="top" class="account-form" @submit.prevent="create">
        <el-form-item label="登录账号（至少 2 个字符）"><el-input v-model="form.username" autocomplete="off" maxlength="64" /></el-form-item>
        <el-form-item label="初始密码（至少 6 位）"><el-input v-model="form.password" type="password" show-password maxlength="128" /></el-form-item>
        <el-form-item label="显示名称"><el-input v-model="form.display_name" maxlength="64" /></el-form-item>
        <el-form-item label="组合角色" class="span-all"><el-checkbox-group v-model="form.roles"><el-checkbox v-for="(name, role) in roleNames" :key="role" :value="role">{{ name }}</el-checkbox></el-checkbox-group></el-form-item>
        <el-form-item class="span-all"><el-checkbox v-model="form.review_permit">附加裁定权限</el-checkbox></el-form-item>
        <el-button type="primary" :loading="creating" :disabled="!formValid()" @click="create">新增账号</el-button>
      </el-form>
    </section>
    <section class="surface"><div class="surface-heading"><div><span class="surface-index">02</span><h2>账号目录</h2></div><span class="muted">{{ users.length }} 个账号</span></div>
      <el-table :data="users" stripe v-loading="loading" row-key="user_id">
        <el-table-column label="用户" min-width="180"><template #default="scope"><b>{{ scope.row.display_name || scope.row.username }}</b><small class="table-sub">{{ scope.row.username }}</small></template></el-table-column>
        <el-table-column label="角色" min-width="280"><template #default="scope"><el-select :model-value="scope.row.roles" multiple collapse-tags placeholder="选择角色" :disabled="scope.row.user_id === auth.user?.user_id" @change="(value: Role[]) => rolesChanged(scope.row, value)"><el-option v-for="(name, role) in roleNames" :key="role" :label="name" :value="role" /></el-select></template></el-table-column>
        <el-table-column label="裁定权限" width="145"><template #default="scope"><el-switch :model-value="scope.row.review_permit" :disabled="scope.row.user_id === auth.user?.user_id" @change="(value: boolean | string | number) => toggle(scope.row, 'review_permit', Boolean(value))" /></template></el-table-column>
        <el-table-column label="账号状态" width="125"><template #default="scope"><el-switch :model-value="scope.row.is_active" :disabled="scope.row.user_id === auth.user?.user_id" @change="(value: boolean | string | number) => toggle(scope.row, 'is_active', Boolean(value))" /></template></el-table-column>
      </el-table>
    </section>
  </div>
</template>

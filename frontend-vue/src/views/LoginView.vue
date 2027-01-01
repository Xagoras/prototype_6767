<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { apiError } from '../api/client'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()
const username = ref('leader')
const password = ref('123456')
const busy = ref(false)
const error = ref('')
const demos = [
  { username: 'admin', role: '系统管理员' },
  { username: 'leader', role: '项目负责人 · 裁定' },
  { username: 'labeler', role: '标注员' },
  { username: 'student', role: '练习学生' },
]
async function submit() {
  if (busy.value) return
  error.value = ''
  busy.value = true
  try {
    await auth.login(username.value.trim(), password.value)
    const redirect = route.query.redirect
    const next = typeof redirect === 'string' && redirect.startsWith('/') && !redirect.startsWith('//') ? redirect : auth.homePath
    await router.replace(next)
  } catch (reason) {
    error.value = String(apiError(reason))
  } finally {
    busy.value = false
  }
}
function pickDemo(account: string) {
  username.value = account
  password.value = '123456'
  void submit()
}
</script>

<template>
  <main class="login-screen">
    <div class="login-art"><div class="court-lines"></div><span class="art-kicker">REASONING · EVIDENCE · DECISION</span><div class="art-copy"><span class="seal-large">法</span><h1>让裁判理由<br>结构清晰可见。</h1><p>裁判文书法律论证标注系统</p></div><div class="art-foot">LOCAL DEMO　·　SQLITE　·　NO CLOUD</div></div>
    <section class="login-panel"><div class="login-form-wrap"><span class="section-label">安全工作区</span><h2>登录系统</h2><p class="login-subtitle">使用分配的工作账号继续</p>
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="账号"><el-input v-model="username" size="large" autocomplete="username" /></el-form-item>
        <el-form-item label="密码"><el-input v-model="password" size="large" type="password" show-password autocomplete="current-password" @keyup.enter="submit" /></el-form-item>
        <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
        <el-button type="primary" size="large" class="login-submit" :loading="busy" @click="submit">验证身份 <span>→</span></el-button>
      </el-form>
      <div class="demo-title"><span>演示账号</span><i>统一密码 123456</i></div>
      <button v-for="demo in demos" :key="demo.username" class="demo-row" type="button" :disabled="busy" @click="pickDemo(demo.username)"><span>{{ demo.role }}</span><b>{{ demo.username }} <span>↗</span></b></button>
      <p class="login-note">角色与附加裁定权限由服务端数据库决定，客户端不提交权限声明。</p>
    </div></section>
  </main>
</template>

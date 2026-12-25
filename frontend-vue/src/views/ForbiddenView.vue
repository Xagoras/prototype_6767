<script setup lang="ts">
import { useRouter } from 'vue-router'
const router = useRouter()
</script>

<template>
  <main class="forbidden-screen"><div class="forbidden-number">403</div><span class="section-label">ACCESS DENIED</span><h1>此账号无权访问</h1><p>页面权限只用于导航体验，数据访问仍由服务端独立校验。</p><el-button type="primary" @click="router.back()">返回上一页</el-button><el-button @click="router.replace('/login')">更换账号</el-button></main>
</template>

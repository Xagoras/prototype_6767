<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore, type Role } from '../stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const entries: { title: string; path: string; roles: Role[]; review?: boolean }[] = [
  { title: '账号与权限', path: '/users', roles: ['admin'] },
  { title: '标注任务', path: '/tasks', roles: ['admin', 'project_leader'] },
  { title: '标注作业', path: '/label/tasks', roles: ['labeler'] },
  { title: '冲突裁定', path: '/review', roles: [], review: true },
  { title: '学生练习', path: '/practice', roles: ['student'] },
  { title: '导出中心', path: '/exports', roles: ['admin', 'project_leader'] },
]
const visibleEntries = computed(() => entries.filter((entry) =>
  (entry.roles.length > 0 && auth.hasRole(entry.roles)) || (entry.review && auth.isReviewer),
))
// 品牌区回到当前账号的默认工作区，避免学生/标注员点击后落到无权限页面
const homePath = computed(() => {
  const fallback = visibleEntries.value[0]?.path ?? '/403'
  return visibleEntries.value.some((entry) => entry.path === auth.homePath) ? auth.homePath : fallback
})
const currentTitle = computed(() => entries.find((entry) => route.path.startsWith(entry.path))?.title ?? '工作台')
const exit = () => { auth.logout(); router.push('/login') }
</script>

<template>
  <div class="app-frame">
    <aside class="side-rail">
      <RouterLink class="identity" :to="homePath"><span class="identity-seal">法</span><span><b>裁判文书</b><small>LEGAL REASONING</small></span></RouterLink>
      <div class="nav-overline">工作空间</div>
      <nav class="main-nav">
        <RouterLink v-for="entry in visibleEntries" :key="entry.path" :to="entry.path" :class="{ selected: route.path.startsWith(entry.path) }">
          <span class="nav-dot"></span>{{ entry.title }}
        </RouterLink>
      </nav>
      <div class="account-dock">
        <span class="account-initial">{{ (auth.user?.display_name || auth.user?.username || 'U').slice(0, 1) }}</span>
        <div class="account-meta"><b>{{ auth.user?.display_name || auth.user?.username }}</b><small>{{ auth.user?.roles.join(' / ') }}{{ auth.isReviewer ? ' · 裁定权限' : '' }}</small></div>
        <el-button text circle aria-label="退出登录" title="退出登录" @click="exit">↗</el-button>
      </div>
    </aside>
    <main class="main-stage">
      <header class="top-strip"><div><span class="crumb">工作空间</span><span class="crumb-sep">/</span><strong>{{ currentTitle }}</strong></div><div class="security-stamp"><span></span> 后端权限校验已启用</div></header>
      <section class="view-stage"><RouterView /></section>
    </main>
  </div>
</template>

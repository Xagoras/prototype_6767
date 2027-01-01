import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore, type Role } from '../stores/auth'
import LoginView from '../views/LoginView.vue'
import ForbiddenView from '../views/ForbiddenView.vue'
import AdminUsersView from '../views/AdminUsersView.vue'
import LeaderTasksView from '../views/LeaderTasksView.vue'
import LabelWorkView from '../views/LabelWorkView.vue'
import LabelTasksView from '../views/LabelTasksView.vue'
import ReviewView from '../views/ReviewView.vue'
import PracticeView from '../views/PracticeView.vue'
import ExportsView from '../views/ExportsView.vue'
import AppLayout from '../layout/AppLayout.vue'

declare module 'vue-router' {
  interface RouteMeta { roles?: Role[]; reviewPermit?: boolean; public?: boolean }
}

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: LoginView, meta: { public: true } },
    { path: '/403', component: ForbiddenView, meta: { public: true } },
    {
      path: '/', component: AppLayout, children: [
        { path: 'users', component: AdminUsersView, meta: { roles: ['admin'] } },
        { path: 'tasks', component: LeaderTasksView, meta: { roles: ['admin', 'project_leader'] } },
        { path: 'label/tasks/:taskId', component: LabelWorkView, meta: { roles: ['labeler'] } },
        { path: 'label/tasks', component: LabelTasksView, meta: { roles: ['labeler'] } },
        { path: 'review', component: ReviewView, meta: { reviewPermit: true } },
        { path: 'practice', component: PracticeView, meta: { roles: ['student'] } },
        { path: 'exports', component: ExportsView, meta: { roles: ['admin', 'project_leader'] } },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (to.meta.public) return true
  if (!auth.token) return { path: '/login', query: { redirect: to.fullPath } }
  try {
    if (!auth.profileReady || !auth.user) await auth.loadProfile()
  } catch {
    auth.logout()
    return '/login'
  }
  // 根路径按当前账号角色落到各自默认工作区（学生/标注员不会误入负责人页面）
  if (to.path === '/') return auth.homePath
  if (to.meta.roles?.length && !auth.hasRole(to.meta.roles)) return '/403'
  if (to.meta.reviewPermit && !auth.isReviewer) return '/403'
  return true
})

export default router
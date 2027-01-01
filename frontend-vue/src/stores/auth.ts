import { defineStore } from 'pinia'
import { http } from '../api/client'

export type Role = 'admin' | 'project_leader' | 'labeler' | 'student'
export interface AuthUser {
  user_id: number
  username: string
  display_name: string
  roles: Role[]
  review_permit: boolean
  is_active: boolean
}

export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: localStorage.getItem('access_token') ?? '',
    user: null as AuthUser | null,
    profileReady: false,
  }),
  getters: {
    hasRole: (state) => (roles: Role[]) => roles.some((role) => state.user?.roles.includes(role)),
    isReviewer: (state) => Boolean(state.user?.review_permit),
    /** 当前账号的默认工作区（与侧栏可见入口顺序保持一致）。 */
    homePath: (state): string => {
      const roles = state.user?.roles ?? []
      if (roles.includes('project_leader') || roles.includes('admin')) return '/tasks'
      if (roles.includes('labeler')) return '/label/tasks'
      if (roles.includes('student')) return '/practice'
      if (state.user?.review_permit) return '/review'
      return '/403'
    },
  },
  actions: {
    async login(username: string, password: string) {
      const { data } = await http.post<{ access_token: string }>('/auth/login', { username, password })
      this.token = data.access_token
      localStorage.setItem('access_token', this.token)
      await this.loadProfile()
    },
    async loadProfile() {
      if (!this.token) return
      const { data } = await http.get<AuthUser>('/auth/me')
      this.user = data
      this.profileReady = true
    },
    logout() {
      this.token = ''
      this.user = null
      this.profileReady = true
      localStorage.removeItem('access_token')
    },
  },
})

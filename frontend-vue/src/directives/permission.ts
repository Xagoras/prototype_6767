import type { Directive } from 'vue'
import { useAuthStore, type Role } from '../stores/auth'

export type PermissionValue = Role | 'review_permit' | Role[]

export const permissionDirective: Directive<HTMLElement, PermissionValue> = {
  mounted(element, binding) {
    const auth = useAuthStore()
    const required = Array.isArray(binding.value) ? binding.value : [binding.value]
    const allowed = required.some((permission) => permission === 'review_permit'
      ? auth.user?.review_permit
      : auth.user?.roles.includes(permission))
    if (!allowed) element.remove()
  },
}
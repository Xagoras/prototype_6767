import type { User } from '../types'

export type Permission = 'work' | 'manage' | 'annotate' | 'adjudicate' | 'practice' | 'admin'

const rolesOf = (user: User | null | undefined) => user?.roles ?? []

export function hasPermission(user: User | null | undefined, permission: Permission): boolean {
  if (!user || !user.is_active) return false
  const roles = rolesOf(user)
  const admin = user.is_admin || roles.includes('system_admin')
  const manager = admin || roles.includes('project_manager')
  const adjudicator = admin || user.can_adjudicate

  switch (permission) {
    case 'admin': return admin
    case 'manage': return manager
    case 'annotate': return roles.includes('annotator')
    case 'adjudicate': return adjudicator
    case 'practice': return roles.includes('practice_student')
    case 'work': return manager || roles.includes('annotator') || adjudicator
  }
}

export function homeForUser(user: User | null | undefined): string {
  if (!user) return '/login'
  if (rolesOf(user).includes('practice_student') && !hasPermission(user, 'work')) return '/practice'
  return '/'
}
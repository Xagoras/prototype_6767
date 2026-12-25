import { describe, expect, it } from 'vitest'
import { hasPermission, homeForUser } from './rolePermissions'
import type { User } from '../types'

const user = (overrides: Partial<User>): User => ({
  id: 1, username: 'demo', display_name: '演示账号', is_admin: false,
  roles: [], can_adjudicate: false, is_active: true, created_at: '', ...overrides,
})

describe('多角色菜单权限', () => {
  it('负责人获得管理能力，但不会自动获得标注能力', () => {
    const manager = user({ roles: ['project_manager'] })
    expect(hasPermission(manager, 'manage')).toBe(true)
    expect(hasPermission(manager, 'annotate')).toBe(false)
  })

  it('裁定为附加权限，可单独授予账号', () => {
    const arbiter = user({ can_adjudicate: true })
    expect(hasPermission(arbiter, 'adjudicate')).toBe(true)
    expect(hasPermission(arbiter, 'manage')).toBe(false)
  })

  it('练习学生默认进入本地练习且不能进入正式工作台', () => {
    const student = user({ roles: ['practice_student'] })
    expect(hasPermission(student, 'practice')).toBe(true)
    expect(hasPermission(student, 'work')).toBe(false)
    expect(homeForUser(student)).toBe('/practice')
  })

  it('停用账号不获得任何前端权限', () => {
    expect(hasPermission(user({ is_active: false, is_admin: true }), 'admin')).toBe(false)
  })
})
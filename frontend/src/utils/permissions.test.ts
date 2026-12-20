import { describe, expect, it } from 'vitest'
import { canManageDoc, guideIsReadOnly, hasManageableDoc } from './permissions'

describe('权限收口判定', () => {
  it('can_manage 为真才可导出/定稿', () => {
    expect(canManageDoc({ can_manage: true })).toBe(true)
    expect(canManageDoc({ can_manage: false })).toBe(false)
    expect(canManageDoc(null)).toBe(false)
    expect(canManageDoc(undefined)).toBe(false)
  })

  it('任务内至少一篇可管理才给出导出入口', () => {
    expect(hasManageableDoc([{ can_manage: false }])).toBe(false)
    expect(hasManageableDoc([{ can_manage: false }, { can_manage: true }])).toBe(true)
    expect(hasManageableDoc([])).toBe(false)
  })

  it('指南页非管理员只读', () => {
    expect(guideIsReadOnly({ is_admin: true })).toBe(false)
    expect(guideIsReadOnly({ is_admin: false })).toBe(true)
    expect(guideIsReadOnly(null)).toBe(true)
  })
})

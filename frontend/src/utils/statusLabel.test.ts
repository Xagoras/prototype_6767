import { describe, expect, it } from 'vitest'
import { statusLabel } from './statusLabel'

describe('statusLabel', () => {
  it('任务状态给出中文名', () => {
    expect(statusLabel('CREATED', 'task')).toBe('已创建')
    expect(statusLabel('ADJUDICATING', 'task')).toBe('裁定中')
    expect(statusLabel('OUTPUT', 'task')).toBe('已输出')
  })

  it('文档状态与任务状态同名但含义不同，需分开取词', () => {
    expect(statusLabel('OUTPUT', 'doc')).toBe('已锁定')
    expect(statusLabel('SUBMITTED', 'doc')).toBe('待裁定')
    expect(statusLabel('ADJUDICATED', 'doc')).toBe('已裁定')
  })

  it('版本状态用小写字典', () => {
    expect(statusLabel('draft', 'version')).toBe('草稿')
    expect(statusLabel('submitted', 'version')).toBe('已提交')
  })

  it('未知状态原样返回，不显示空白', () => {
    expect(statusLabel('WHATEVER', 'doc')).toBe('WHATEVER')
  })
})

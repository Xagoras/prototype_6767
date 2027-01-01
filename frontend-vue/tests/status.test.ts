import test from 'node:test'
import assert from 'node:assert/strict'
import { taskStatusLabel, taskStatusTagType } from '../src/utils/status.ts'

test('task status labels map backend status codes to Chinese', () => {
  assert.equal(taskStatusLabel('created'), '已创建')
  assert.equal(taskStatusLabel('assigned'), '已分配')
  assert.equal(taskStatusLabel('finalized'), '已定稿')
  assert.equal(taskStatusLabel('unknown-status'), 'unknown-status')
})

test('task status tag types distinguish finalized tasks', () => {
  assert.equal(taskStatusTagType('finalized'), 'success')
  assert.equal(taskStatusTagType('assigned'), 'primary')
  assert.equal(taskStatusTagType('created'), 'info')
})

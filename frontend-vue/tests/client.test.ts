import test from 'node:test'
import assert from 'node:assert/strict'
import { apiError, blobApiError } from '../src/api/client.ts'

const axiosError = (response: { status?: number; data?: unknown }, message = 'Request failed') =>
  ({ isAxiosError: true, message, response })

test('apiError keeps plain string detail from backend', () => {
  assert.equal(apiError(axiosError({ status: 409, data: { detail: '已提交的标注版本为只读' } })), '已提交的标注版本为只读')
})

test('apiError formats FastAPI validation arrays instead of [object Object]', () => {
  const error = axiosError({
    status: 422,
    data: { detail: [{ loc: ['body', 'username'], msg: 'String should have at least 2 characters' }, { loc: ['body', 'password'], msg: 'too short' }] },
  })
  assert.equal(apiError(error), 'username: String should have at least 2 characters；password: too short')
})

test('apiError falls back to a readable message when the backend is unreachable', () => {
  assert.equal(apiError({ isAxiosError: true, message: 'Network Error' }), '无法连接后端服务，请确认服务已启动')
})

test('blobApiError reads JSON detail out of blob error responses', async () => {
  const blob = new Blob([JSON.stringify({ detail: '该任务尚无确认终版，不能导出' })], { type: 'application/json' })
  const error = axiosError({ status: 409, data: blob })
  assert.equal(await blobApiError(error), '该任务尚无确认终版，不能导出')
})

test('blobApiError falls back to apiError for non-JSON blobs', async () => {
  const blob = new Blob(['<html>bad gateway</html>'], { type: 'text/html' })
  const error = axiosError({ status: 502, data: blob }, 'Request failed with status code 502')
  assert.equal(await blobApiError(error), 'Request failed with status code 502')
})

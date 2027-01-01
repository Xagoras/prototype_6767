import axios from 'axios'

export const http = axios.create({ baseURL: '/api', timeout: 20_000 })

http.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

http.interceptors.response.use((response) => response, (error: unknown) => {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status
    if (status === 401) {
      localStorage.removeItem('access_token')
      if (window.location.pathname !== '/login') window.location.assign('/login')
    }
    if (status === 403 && window.location.pathname !== '/403') window.location.assign('/403')
  }
  return Promise.reject(error)
})

interface ValidationIssue { loc?: unknown; msg?: string }

/** 把 FastAPI 的 detail（字符串 / 校验错误数组 / 对象）整理为可读文本。 */
function formatDetail(value: unknown): string | null {
  if (typeof value === 'string') return value.trim() || null
  if (Array.isArray(value)) {
    const parts = value.map((item) => {
      if (typeof item === 'string') return item
      if (!item || typeof item !== 'object') return ''
      const issue = item as ValidationIssue
      const field = Array.isArray(issue.loc)
        ? issue.loc.filter((part) => part !== 'body' && part !== 'query' && part !== 'path').join('.')
        : ''
      const msg = typeof issue.msg === 'string' ? issue.msg : ''
      if (field && msg) return `${field}: ${msg}`
      return msg
    }).filter(Boolean)
    return parts.length ? parts.join('；') : null
  }
  if (value && typeof value === 'object') {
    const msg = (value as { msg?: unknown }).msg
    if (typeof msg === 'string' && msg.trim()) return msg
  }
  return null
}

export const apiError = (error: unknown) => {
  if (axios.isAxiosError(error)) {
    const detail = formatDetail(error.response?.data?.detail)
    if (detail) return detail
    if (error.code === 'ECONNABORTED') return '请求超时，请检查后端服务后重试'
    if (!error.response) return '无法连接后端服务，请确认服务已启动'
    return error.message
  }
  return String(error)
}

/** responseType 为 blob 的请求出错时，响应体是 Blob，需要先读出 JSON 中的 detail。 */
export const blobApiError = async (error: unknown) => {
  if (axios.isAxiosError(error) && error.response?.data instanceof Blob) {
    try {
      const text = await error.response.data.text()
      const parsed: unknown = JSON.parse(text)
      const detail = formatDetail((parsed as { detail?: unknown })?.detail)
      if (detail) return detail
    } catch {
      // 响应体不是 JSON 时退回通用错误信息
    }
  }
  return apiError(error)
}

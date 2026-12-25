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

export const apiError = (error: unknown) => {
  if (axios.isAxiosError(error)) return error.response?.data?.detail ?? error.message
  return String(error)
}
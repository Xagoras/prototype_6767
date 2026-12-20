import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 开发环境将 /api 代理到 FastAPI 后端（localhost:8000）
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      // 用正则限定为 /api/ 前缀：若写成 '/api'，前端路由 /api-docs 会被误代理到后端
      '^/api/': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})

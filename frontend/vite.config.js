import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      // 用 @ 代表 src 目录，例如 import request from '@/utils/request'
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  },
  server: {
    port: 5173,
    proxy: {
      // 前端请求 /api/xxx 时，由 Vite 开发服务器转发到后端 FastAPI
      // 写 127.0.0.1 而不是 localhost：Node 20 在 Windows 上可能把 localhost 解析成 IPv6 的 ::1，
      // 而 uvicorn 默认只监听 IPv4 的 127.0.0.1，会导致代理连接失败
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true
      }
    }
  }
})

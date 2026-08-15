import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // GitHub Pages 部署在 https://<user>.github.io/<repo>/ 子路径下时，
  // 通过环境变量 BASE_PATH=/<repo>/ 注入；本地开发和根路径部署不受影响
  base: process.env.BASE_PATH || '/',
  server: {
    port: 5173,
    open: false
  }
})

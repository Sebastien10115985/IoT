import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 后端默认 127.0.0.1:8000；前端开发通过代理访问 /api 与 /ws，避免跨域
export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
      '/ws': { target: 'ws://127.0.0.1:8000', ws: true }
    }
  },
  build: {
    target: 'es2020',
    chunkSizeWarningLimit: 1200
    // Vite 8 使用 Rolldown，不再支持 rollupOptions.output.manualChunks 对象写法。
    // 如需手动分包，改用 output.codeSplitting.groups：
    // rollupOptions: {
    //   output: {
    //     codeSplitting: {
    //       groups: [{ name: 'three', test: /node_modules[\\/]three[\\/]/ }]
    //     }
    //   }
    // }
  }
})

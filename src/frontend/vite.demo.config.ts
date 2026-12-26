import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

const here = fileURLToPath(new URL('.', import.meta.url))

// 官网独立静态 Demo：base './' 保证部署到子目录或 iframe 内嵌时资源路径正确，
// 不请求 /api 与 /ws，也不依赖任何外部 CDN 或厂商 Logo。
export default defineConfig({
  root: here + 'demo',
  base: './',
  plugins: [vue()],
  build: {
    outDir: here + 'dist-demo',
    emptyOutDir: true,
    target: 'es2020',
    chunkSizeWarningLimit: 1200
  }
})

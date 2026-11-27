import { fileURLToPath } from 'node:url'
import vue from '@vitejs/plugin-vue'
import { defineConfig, loadEnv } from 'vite'

const repoRoot = fileURLToPath(new URL('..', import.meta.url))

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, repoRoot, ['VITE_', 'G02_'])
  const proxy = {
    '/api': { target: env.G02_API_PROXY_TARGET || 'http://127.0.0.1:8000', changeOrigin: true },
  }

  return {
    plugins: [vue()],
    envDir: repoRoot,
    server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy },
    preview: { host: '127.0.0.1', proxy },
  }
})

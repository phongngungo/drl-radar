import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const isPages = process.env.VITE_PAGES_MODE === 'true'

export default defineConfig({
  base: isPages ? '/drl-radar/' : '/',
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
})

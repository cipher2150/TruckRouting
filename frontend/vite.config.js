import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  envDir: '..', // one .env for the whole repo; only VITE_* variables reach the browser
  build: { chunkSizeWarningLimit: 2000 }, // maplibre-gl alone is ~1.1 MB (300 kB gzipped) and is needed for first paint
  // Dev only: forward API calls to Django. In production Django serves this build, so /api is same-origin.
  server: { proxy: { '/api': process.env.API_URL ?? 'http://127.0.0.1:8000' } },
})

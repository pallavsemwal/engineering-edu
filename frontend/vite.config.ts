import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // The backend has no CORS setup, so its calls go through this server in development.
  server: { proxy: { '/v1': process.env.PROVEIT_API_URL ?? 'http://localhost:8000' } },
})

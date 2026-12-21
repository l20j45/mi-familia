import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

// https://vite.dev/config/
const apiTarget = process.env.VITE_API_TARGET || 'http://localhost:8000';

export default defineConfig({
  plugins: [svelte()],
  server: {
    proxy: {
      // In dev, forward API + WebSocket to the FastAPI backend.
      '/api': {
        target: apiTarget,
        ws: true,
      },
    },
  },
})

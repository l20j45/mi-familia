import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [svelte()],
  server: {
    proxy: {
      // In dev, forward API + WebSocket to the FastAPI backend.
      '/api': {
        target: 'http://localhost:8000',
        ws: true,
      },
    },
  },
})

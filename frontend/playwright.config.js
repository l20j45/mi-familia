import { defineConfig } from '@playwright/test';

const backendPort = process.env.E2E_BACKEND_PORT || '8010';
const frontendPort = process.env.E2E_FRONTEND_PORT || '5174';

export default defineConfig({
  testDir: './e2e',
  timeout: 30000,
  expect: { timeout: 10000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${frontendPort}`,
    viewport: { width: 1280, height: 860 },
    trace: 'retain-on-failure',
    serviceWorkers: 'block',
  },
  webServer: [
    {
      command: 'bash e2e/start-backend.sh',
      url: `http://127.0.0.1:${backendPort}/api/health`,
      reuseExistingServer: !process.env.CI,
      timeout: 60000,
      env: { ...process.env, E2E_BACKEND_PORT: backendPort },
    },
    {
      command: `pnpm dev --host 127.0.0.1 --port ${frontendPort} --strictPort`,
      url: `http://127.0.0.1:${frontendPort}`,
      reuseExistingServer: !process.env.CI,
      timeout: 60000,
      env: { ...process.env, VITE_API_TARGET: `http://127.0.0.1:${backendPort}` },
    },
  ],
});

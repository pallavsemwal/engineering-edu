import { defineConfig } from '@playwright/test'

/** Runs against the real backend, which needs Postgres and Redis from infra/docker-compose.yml. */
export default defineConfig({
  testDir: 'e2e',
  testMatch: '*.e2e.ts',
  outputDir: 'node_modules/.tmp/e2e',
  use: { baseURL: 'http://localhost:5183' },
  webServer: [
    {
      command: 'uv run python -m tests.e2e_server ../frontend/node_modules/.tmp/e2e-credentials.json',
      cwd: '../backend',
      url: 'http://localhost:8011/health/ready',
      timeout: 60_000,
      gracefulShutdown: { signal: 'SIGTERM', timeout: 10_000 },
    },
    {
      command: 'pnpm dev --port 5183 --strictPort',
      url: 'http://localhost:5183',
      env: {
        PROVEIT_API_URL: 'http://localhost:8011',
        VITE_GOOGLE_CLIENT_ID: 'proveit-test.apps.googleusercontent.com',
      },
    },
  ],
})

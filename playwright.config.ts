import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  use: { baseURL: 'http://localhost:5181', ...devices['Desktop Chrome'] },
  webServer: [
    {
      command: 'uv run --all-packages --no-sync -m backend.test_server',
      url: 'http://127.0.0.1:8011/api/health',
    },
    {
      command:
        'npm run dev -w frontend -- --mode pilot-test --port 5181 --strictPort',
      url: 'http://localhost:5181',
    },
  ],
})

import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  timeout: 20_000,
  workers: 1,
  use: { baseURL: process.env.SIGNALDESK_E2E_BASE_URL || 'http://127.0.0.1:3177', trace: 'on-first-retry' },
  webServer: process.env.SIGNALDESK_E2E_EXTERNAL ? undefined : { command: 'npm run start -- --hostname 127.0.0.1 --port 3177', url: 'http://127.0.0.1:3177', reuseExistingServer: false, timeout: 30_000 },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
});

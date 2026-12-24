import { defineConfig, devices } from '@playwright/test';

import { PASSWORD } from './e2e/accounts';
import { STAFF_PORT } from './e2e/ports';

/**
 * End-to-end: the built staff pages (npm run build), served by the real
 * FastAPI servers on a throwaway database (tools/e2e_server.py), driven in a real browser. Set PYTHON to the
 * interpreter that has the server's requirements, if it is not `python3`.
 */
export default defineConfig({
  testDir: '.',
  testMatch: ['e2e/*.spec.ts', 'src/bots/*/e2e/*.spec.ts'], // the shared pages', then each chatbot's own
  fullyParallel: false,
  workers: 1, // one shared database: tests run one after another
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI
    ? [['github'], ['html', { open: 'never' }]]
    : [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: `http://127.0.0.1:${STAFF_PORT}`,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1360, height: 900 },
        // PW_CHANNEL=chrome uses the installed Google Chrome instead of Playwright's own download.
        channel: process.env.PW_CHANNEL,
      },
    },
  ],
  webServer: {
    command: `${process.env.PYTHON ?? 'python3'} ../tools/e2e_server.py`,
    url: `http://127.0.0.1:${STAFF_PORT}/login`,
    env: { E2E_PORT: String(STAFF_PORT), E2E_PASSWORD: PASSWORD },
    reuseExistingServer: false,
    timeout: 60_000,
  },
});

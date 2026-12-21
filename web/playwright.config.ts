import { defineConfig } from '@playwright/test';

// "simulado" corre sin backend (APIs con page.route). "real" solo existe si se define BASE_URL.
const baseURL = process.env['BASE_URL'];
export default defineConfig({
  testDir: 'e2e',
  timeout: 90_000,
  retries: process.env['CI'] ? 1 : 0,
  reporter: [['list']],
  // Requiere `npx ng build` previo (el job de CI y el README lo hacen).
  webServer: { command: 'node e2e/servir.mjs', url: 'http://127.0.0.1:4200', reuseExistingServer: !process.env['CI'] },
  projects: [
    { name: 'simulado', testIgnore: /real\.spec/, use: { baseURL: 'http://127.0.0.1:4200', browserName: 'chromium' } },
    ...(baseURL ? [{ name: 'real', testMatch: /real\.spec/, use: { baseURL, browserName: 'chromium' as const } }] : []),
  ],
});

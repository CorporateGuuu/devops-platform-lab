import { defineConfig } from '@playwright/test';

const executablePath = process.env['PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH'];
export default defineConfig({
  testDir: 'tests',
  workers: 1,
  use: {
    baseURL: 'http://127.0.0.1:4200',
    browserName: 'chromium',
    channel: executablePath ? undefined : 'chrome',
    launchOptions: { executablePath },
    screenshot: 'only-on-failure'
  }
});

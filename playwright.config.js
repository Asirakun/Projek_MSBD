const { defineConfig } = require('@playwright/test');
const path = require('node:path');
const crypto = require('node:crypto');
const fs = require('node:fs');
process.env.TEMP = process.env.TMP = path.resolve('.data/browser-temp');
fs.mkdirSync(process.env.TEMP, { recursive: true });
process.env.BROWSER_TEST_RUN ||= crypto.randomUUID();
process.env.BROWSER_TEST_PID_FILE = path.resolve(`.data/browser-server-${process.env.BROWSER_TEST_RUN}.json`);

module.exports = defineConfig({
  testDir: './tests/browser',
  timeout: 30000,
  workers: 1,
  globalTeardown: require.resolve('./scripts/browser_teardown.cjs'),
  use: {
    baseURL: 'http://127.0.0.1:8010',
    browserName: 'chromium',
    channel: process.env.PLAYWRIGHT_CHANNEL || 'msedge',
    viewport: { width: 1366, height: 650 },
    headless: true,
    screenshot: 'only-on-failure',
  },
  webServer: {
    command: `${process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python'} -m scripts.browser_server`,
    url: 'http://127.0.0.1:8010/health',
    reuseExistingServer: false,
    env: { APP_MODE: 'demo', DEMO_DB_PATH: path.resolve(`.data/browser-test-${process.env.BROWSER_TEST_RUN}.sqlite3`), DISCREPANCY_THRESHOLD: '100', BROWSER_TEST_RUN: process.env.BROWSER_TEST_RUN, BROWSER_TEST_PID_FILE: process.env.BROWSER_TEST_PID_FILE },
  },
});

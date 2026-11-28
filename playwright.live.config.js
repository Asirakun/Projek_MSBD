const { defineConfig } = require('@playwright/test');
const path = require('node:path');
const fs = require('node:fs');
process.env.TEMP = process.env.TMP = path.resolve('.data/browser-temp');
fs.mkdirSync(process.env.TEMP, { recursive: true });

module.exports = defineConfig({
  testDir: './tests/live-browser',
  timeout: 45000,
  workers: 1,
  outputDir: 'test-results/live',
  use: {
    baseURL: process.env.CROSSTICK_URL || 'http://127.0.0.1:8000',
    channel: process.env.PLAYWRIGHT_CHANNEL || 'msedge',
    viewport: { width: 1366, height: 650 },
    headless: true,
    screenshot: 'only-on-failure',
  },
});

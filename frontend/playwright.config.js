import { defineConfig } from '@playwright/test'

// 端到端测试在独立的 Compose 环境中处理合成来信。
export default defineConfig({
  testDir: './e2e',
  workers: 1,
  reporter: 'list',
  timeout: 25000,
  expect: { timeout: 8000 },
  use: {
    baseURL: 'http://127.0.0.1:18310',
    channel: process.env.GITHUB_ACTIONS === 'true' ? undefined : 'chrome',
    viewport: { width: 1280, height: 740 },
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
})

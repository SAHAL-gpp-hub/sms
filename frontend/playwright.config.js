import { defineConfig, devices } from '@playwright/test'

const env = globalThis.process?.env ?? {}
const TARGET = (env.PW_TARGET || 'all').toLowerCase()
const includeDev = TARGET === 'all' || TARGET === 'dev'
const includePreview = TARGET === 'all' || TARGET === 'preview'

const devServer = {
  command: 'npm run dev -- --host 127.0.0.1 --port 5173',
  url: 'http://127.0.0.1:5173',
  reuseExistingServer: true,
  timeout: 30_000,
}

const previewServer = {
  command: 'npm run build && npm run preview -- --host 127.0.0.1 --port 4173',
  url: 'http://127.0.0.1:4173',
  reuseExistingServer: true,
  timeout: 60_000,
}

const webServer = [
  ...(includeDev ? [devServer] : []),
  ...(includePreview ? [previewServer] : []),
]

const projects = [
  ...(includeDev
    ? [
        {
          name: 'dev-desktop',
          use: { ...devices['Desktop Chrome'], baseURL: 'http://127.0.0.1:5173' },
        },
        {
          name: 'dev-mobile',
          use: { ...devices['Pixel 5'], baseURL: 'http://127.0.0.1:5173' },
        },
      ]
    : []),
  ...(includePreview
    ? [
        {
          name: 'preview-desktop',
          use: { ...devices['Desktop Chrome'], baseURL: 'http://127.0.0.1:4173' },
        },
        {
          name: 'preview-mobile',
          use: { ...devices['Pixel 5'], baseURL: 'http://127.0.0.1:4173' },
        },
      ]
    : []),
]

export default defineConfig({
  testDir: './tests/e2e',
  timeout: 30_000,
  expect: { timeout: 5_000 },
  fullyParallel: true,
  reporter: [['list']],
  use: {
    baseURL: includeDev ? 'http://127.0.0.1:5173' : 'http://127.0.0.1:4173',
    trace: 'retain-on-failure',
  },
  webServer: webServer.length === 1 ? webServer[0] : webServer,
  projects,
})

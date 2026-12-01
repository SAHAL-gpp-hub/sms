import fs from 'node:fs'
import path from 'node:path'
import { test, expect } from '@playwright/test'

const env = globalThis.process?.env ?? {}
const ADMIN_EMAIL = env.E2E_ADMIN_EMAIL || 'principal@simschool.edu'
const ADMIN_PASSWORD = env.E2E_ADMIN_PASSWORD || 'Principal@2025'
const TEACHER_EMAIL = env.E2E_TEACHER_EMAIL || 'teacher01@simschool.edu'
const TEACHER_PASSWORD = env.E2E_TEACHER_PASSWORD || 'Teacher01@2025'
const SHOT_DIR = env.E2E_SCREENSHOT_DIR || ''

async function verifyDashboardAfterLogin(page, testInfo, { email, password, roleLabel, mainContentPattern }) {
  const consoleErrors = []
  const pageErrors = []
  const apiFailures = []

  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      consoleErrors.push(msg.text())
    }
  })
  page.on('pageerror', (err) => {
    pageErrors.push(String(err))
  })
  page.on('response', (res) => {
    if (res.url().includes('/api/') && res.status() >= 400) {
      apiFailures.push(`${res.status()} ${new URL(res.url()).pathname}`)
    }
  })

  await page.goto('/login')
  await page.locator('input[type="email"], input[name="username"], input[name="email"]').first().fill(email)
  await page.locator('input[type="password"], input[name="password"]').first().fill(password)

  await Promise.all([
    page.waitForURL((url) => !url.pathname.endsWith('/login'), { timeout: 15_000 }),
    page.locator('button[type="submit"]').first().click(),
  ])

  const mainContent = page.locator('main.app-content')

  try {
    await expect(mainContent).toBeVisible({ timeout: 10_000 })
    await expect(mainContent).not.toContainText(/loading academic year/i, { timeout: 8_000 })
    await expect(page.getByText(/loading year/i)).toHaveCount(0, { timeout: 8_000 })
    await expect(mainContent).not.toContainText(/something went wrong/i)
    await expect(mainContent).toContainText(mainContentPattern, { timeout: 8_000 })
    await page.waitForLoadState('networkidle')
    expect(consoleErrors, `${roleLabel} console errors`).toEqual([])
    expect(pageErrors, `${roleLabel} page errors`).toEqual([])
    expect(apiFailures, `${roleLabel} API >=400 failures`).toEqual([])
  } finally {
    const mainText = ((await mainContent.innerText().catch(() => '')) || '').replace(/\s+/g, ' ').slice(0, 240)
    console.log(
      `[E2E:${roleLabel}:${testInfo.project.name}] url=${page.url()} consoleErrors=${JSON.stringify(consoleErrors)} pageErrors=${JSON.stringify(pageErrors)} apiFailures=${JSON.stringify(apiFailures)} mainText="${mainText}"`,
    )
    if (SHOT_DIR) {
      fs.mkdirSync(SHOT_DIR, { recursive: true })
      const shotPath = path.join(SHOT_DIR, `${roleLabel}_${testInfo.project.name}.png`)
      await page.screenshot({ path: shotPath, fullPage: true })
    }
  }
}

test.describe('Dashboard StrictMode & AcademicYearProvider regression', () => {
  test('admin logs in and renders dashboard past Loading academic year', async ({ page }, testInfo) => {
    await verifyDashboardAfterLogin(page, testInfo, {
      email: ADMIN_EMAIL,
      password: ADMIN_PASSWORD,
      roleLabel: 'admin',
      mainContentPattern: /students|attendance|collection|fee|overview|academic/i,
    })
  })

  test('teacher logs in and renders dashboard past Loading academic year', async ({ page }, testInfo) => {
    await verifyDashboardAfterLogin(page, testInfo, {
      email: TEACHER_EMAIL,
      password: TEACHER_PASSWORD,
      roleLabel: 'teacher',
      mainContentPattern: /class|attendance|marks|homework|overview|schedule|student/i,
    })
  })
})

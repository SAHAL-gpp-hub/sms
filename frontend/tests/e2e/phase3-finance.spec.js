import fs from 'node:fs'
import path from 'node:path'
import { test, expect } from '@playwright/test'

const env = globalThis.process?.env ?? {}
const ADMIN_EMAIL = env.E2E_ADMIN_EMAIL || 'principal@simschool.edu'
const ADMIN_PASSWORD = env.E2E_ADMIN_PASSWORD || 'Principal@2025'
const PARENT_EMAIL = env.E2E_PARENT_EMAIL || 'parent001@simfamily.in'
const PARENT_PASSWORD = env.E2E_PARENT_PASSWORD || 'Parent001@2025'
const SHOT_DIR = env.E2E_SCREENSHOT_DIR || ''

async function loginViaUI(page, email, password) {
  await page.goto('/login')
  await page.locator('input[type="email"], input[name="username"], input[name="email"]').first().fill(email)
  await page.locator('input[type="password"], input[name="password"]').first().fill(password)
  await Promise.all([
    page.waitForURL((url) => !url.pathname.endsWith('/login'), { timeout: 15_000 }),
    page.locator('button[type="submit"]').first().click(),
  ])
  await page.waitForLoadState('networkidle')
}

test.describe('Phase 3 Finance & Analytics Correctness E2E', () => {
  test('BL-FEE-03 promoted parent sees single ₹8,600 balance on /portal/fees (never ₹17,200)', async ({ browser }, testInfo) => {
    const context = await browser.newContext()
    const page = await context.newPage()
    const consoleErrors = []
    const pageErrors = []
    const apiFailures = []

    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text())
    })
    page.on('pageerror', (err) => pageErrors.push(String(err)))
    page.on('response', (res) => {
      if (res.url().includes('/api/v1/') && res.status() >= 400) {
        apiFailures.push({ url: res.url(), status: res.status() })
      }
    })

    try {
      await loginViaUI(page, PARENT_EMAIL, PARENT_PASSWORD)
      const feesPromise = page.waitForResponse(
        (res) =>
          res.url().includes('/api/v1/portal/')
          && res.url().includes('/fees')
          && res.request().method() === 'GET',
        { timeout: 10_000 },
      )
      await page.goto('/portal/fees')
      const feesRes = await feesPromise
      expect(feesRes.status()).toBe(200)
      const ledger = await feesRes.json()

      await page.waitForLoadState('networkidle')
      const bodyText = await page.locator('body').innerText()

      if (SHOT_DIR) {
        fs.mkdirSync(SHOT_DIR, { recursive: true })
        await page.screenshot({ path: path.join(SHOT_DIR, `phase3_portal_fees_${testInfo.project.name}.png`), fullPage: true })
      }

      console.log(
        `[E2E:BL-FEE-03:${testInfo.project.name}] total_due=${ledger.total_due} total_balance=${ledger.total_balance} consoleErrors=${JSON.stringify(consoleErrors)} apiFailures=${JSON.stringify(apiFailures)}`,
      )

      expect(Number(ledger.total_due)).toBe(8600)
      expect(Number(ledger.total_balance)).toBe(8600)
      expect(bodyText).toContain('8,600')
      expect(bodyText).not.toContain('17,200')
      expect(consoleErrors).toEqual([])
      expect(pageErrors).toEqual([])
      expect(apiFailures).toEqual([])
    } finally {
      await context.close()
    }
  })

  test('ANL-01 admin opens /analytics and sees real Monthly Fee Collection data with clean console', async ({ browser }, testInfo) => {
    const context = await browser.newContext()
    const page = await context.newPage()
    const consoleErrors = []
    const pageErrors = []
    const apiFailures = []

    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text())
    })
    page.on('pageerror', (err) => pageErrors.push(String(err)))
    page.on('response', (res) => {
      if (res.url().includes('/api/v1/') && res.status() >= 400) {
        apiFailures.push({ url: res.url(), status: res.status() })
      }
    })

    try {
      await loginViaUI(page, ADMIN_EMAIL, ADMIN_PASSWORD)

      // 1. Open /analytics on default current year -> fee-collection must return 200 cleanly
      const defaultFeePromise = page.waitForResponse(
        (res) => res.url().includes('/api/v1/analytics/fee-collection') && res.request().method() === 'GET',
        { timeout: 10_000 },
      )
      await page.goto('/analytics')
      const defaultFeeRes = await defaultFeePromise
      await page.waitForLoadState('networkidle')
      if (SHOT_DIR && defaultFeeRes.status() >= 400) {
        fs.mkdirSync(SHOT_DIR, { recursive: true })
        await page.screenshot({ path: path.join(SHOT_DIR, `phase3_analytics_${testInfo.project.name}.png`), fullPage: true })
      }
      expect(defaultFeeRes.status(), 'Default year /analytics/fee-collection must not 500').toBe(200)

      // 2. Switch Academic Year selector to 2025-26 (where simulated payments & exams exist)
      const yearSelect = page.getByLabel('Selected academic year')
      const ay25Value = await yearSelect.evaluate((el) => {
        const opt = Array.from(el.options).find((o) => o.textContent.includes('2025-26'))
        return opt ? opt.value : ''
      })
      expect(ay25Value, 'Expected 2025-26 option in Academic year selector').toBeTruthy()

      const ay25FeePromise = page.waitForResponse(
        (res) =>
          res.url().includes('/api/v1/analytics/fee-collection')
          && res.url().includes(`academic_year_id=${ay25Value}`),
        { timeout: 10_000 },
      )
      await yearSelect.selectOption(ay25Value)
      const ay25FeeRes = await ay25FeePromise
      expect(ay25FeeRes.status()).toBe(200)
      const ay25FeeJson = await ay25FeeRes.json()
      expect(ay25FeeJson.summary.total_collected).toBeGreaterThan(0)
      expect(ay25FeeJson.trend.length).toBeGreaterThan(0)

      await page.waitForLoadState('networkidle')
      const monthlyPanel = page.locator('section.section-panel', { hasText: 'Monthly Fee Collection' })
      await expect(monthlyPanel).toBeVisible()
      await monthlyPanel.scrollIntoViewIfNeeded()
      await expect(monthlyPanel.locator('svg.recharts-surface').first()).toBeVisible({ timeout: 10_000 })
      const bodyText = await page.locator('body').innerText()
      expect(bodyText).not.toContain('No data found')

      if (SHOT_DIR) {
        fs.mkdirSync(SHOT_DIR, { recursive: true })
        await page.screenshot({ path: path.join(SHOT_DIR, `phase3_analytics_${testInfo.project.name}.png`), fullPage: true })
      }

      console.log(
        `[E2E:ANL-01:${testInfo.project.name}] summary=${JSON.stringify(ay25FeeJson.summary)} trendPoints=${ay25FeeJson.trend.length} consoleErrors=${JSON.stringify(consoleErrors)} apiFailures=${JSON.stringify(apiFailures)}`,
      )

      expect(consoleErrors).toEqual([])
      expect(pageErrors).toEqual([])
      expect(apiFailures).toEqual([])
    } finally {
      await context.close()
    }
  })
})

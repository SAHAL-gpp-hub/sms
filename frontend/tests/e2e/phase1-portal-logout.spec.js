import fs from 'node:fs'
import path from 'node:path'
import { test, expect } from '@playwright/test'

const env = globalThis.process?.env ?? {}
const PARENT_EMAIL = env.E2E_PARENT_EMAIL || 'parent001@simfamily.in'
const PARENT_PASSWORD = env.E2E_PARENT_PASSWORD || 'Parent001@2025'
const SHOT_DIR = env.E2E_SCREENSHOT_DIR || ''

test.describe('AUTH-02 Parent portal logout revocation', () => {
  test('parent portal logout calls POST /auth/logout and revokes old JWT on /auth/me', async ({ page }, testInfo) => {
    await page.goto('/login')
    await page.locator('input[type="email"], input[name="username"], input[name="email"]').first().fill(PARENT_EMAIL)
    await page.locator('input[type="password"], input[name="password"]').first().fill(PARENT_PASSWORD)

    await Promise.all([
      page.waitForURL((url) => url.pathname.startsWith('/portal'), { timeout: 15_000 }),
      page.locator('button[type="submit"]').first().click(),
    ])

    await page.waitForLoadState('networkidle')
    const oldToken = await page.evaluate(() => sessionStorage.getItem('sms_auth_token'))
    expect(oldToken, 'Expected sms_auth_token in sessionStorage after parent login').toBeTruthy()

    const logoutRequests = []
    page.on('response', (res) => {
      if (res.url().includes('/api/v1/auth/logout')) {
        logoutRequests.push({ method: res.request().method(), status: res.status() })
      }
    })

    const logoutReqPromise = page.waitForRequest(
      (req) => req.url().includes('/api/v1/auth/logout') && req.method() === 'POST',
      { timeout: 5_000 },
    )
    const logoutResPromise = page.waitForResponse(
      (res) => res.url().includes('/api/v1/auth/logout') && res.request().method() === 'POST',
      { timeout: 5_000 },
    )

    const logoutBtn = page.getByRole('button', { name: /log out of portal|logout|sign out/i }).first()
    await expect(logoutBtn).toBeVisible({ timeout: 5_000 })

    try {
      await logoutBtn.click()
      const [logoutReq, logoutRes] = await Promise.all([logoutReqPromise, logoutResPromise])
      expect(logoutReq.method()).toBe('POST')
      expect(logoutRes.status()).toBe(200)
      await page.waitForURL((url) => url.pathname.endsWith('/login'), { timeout: 10_000 })

      const meStatus = await page.evaluate(async (token) => {
        const res = await fetch('/api/v1/auth/me', {
          headers: { Authorization: `Bearer ${token}` },
        })
        return res.status
      }, oldToken)
      console.log(
        `[E2E:AUTH-02:${testInfo.project.name}] logoutRequests=${JSON.stringify(logoutRequests)} postLogoutUrl=${page.url()} oldJwtAuthMeStatus=${meStatus}`,
      )
      expect(meStatus, 'Replaying old JWT on /auth/me after portal logout must return 401').toBe(401)
    } finally {
      if (SHOT_DIR) {
        fs.mkdirSync(SHOT_DIR, { recursive: true })
        await page.screenshot({ path: path.join(SHOT_DIR, `auth02_portal_logout_${testInfo.project.name}.png`), fullPage: true })
      }
    }
  })
})

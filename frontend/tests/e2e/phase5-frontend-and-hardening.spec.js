import { test, expect } from '@playwright/test'

const env = globalThis.process?.env ?? {}
const ADMIN_EMAIL = env.E2E_ADMIN_EMAIL || 'principal@simschool.edu'
const ADMIN_PASSWORD = env.E2E_ADMIN_PASSWORD || 'Principal@2025'
const SHOT_DIR = env.E2E_SCREENSHOT_DIR || ''

async function loginViaUI(page, email, password) {
  await page.goto('/login', { waitUntil: 'domcontentloaded' })
  await page.locator('input[type="email"], input[name="username"], input[name="email"]').first().fill(email)
  await page.locator('input[type="password"], input[name="password"]').first().fill(password)
  await Promise.all([
    page.waitForURL((url) => !url.pathname.endsWith('/login'), { timeout: 15_000 }),
    page.locator('button[type="submit"]').first().click(),
  ])
  await page.waitForLoadState('domcontentloaded')
}

async function seedHomework(request, tagSuffix) {
  const loginRes = await request.post('http://127.0.0.1:8000/api/v1/auth/login', {
    form: { username: ADMIN_EMAIL, password: ADMIN_PASSWORD },
  })
  expect(loginRes.status()).toBe(200)
  const { access_token: token } = await loginRes.json()
  const hdrs = { Authorization: `Bearer ${token}` }

  const cyRes = await request.get('http://127.0.0.1:8000/api/v1/yearend/current-year', { headers: hdrs })
  expect(cyRes.status()).toBe(200)
  const activeYear = await cyRes.json()

  const clsRes = await request.post('http://127.0.0.1:8000/api/v1/setup/classes', {
    headers: hdrs,
    data: { name: '3', division: tagSuffix.slice(0, 5), academic_year_id: activeYear.id, capacity: 30, medium: 'English' },
  })
  expect(clsRes.status()).toBe(201)
  const cls = await clsRes.json()

  const subjRes = await request.post('http://127.0.0.1:8000/api/v1/marks/subjects', {
    headers: hdrs,
    data: { name: `Science ${tagSuffix}`, class_id: cls.id, max_theory: 100, max_practical: 0, passing_marks: 35, subject_type: 'Theory' },
  })
  expect(subjRes.status()).toBe(201)
  const subj = await subjRes.json()

  const hwTitle = `Phase5 Homework ${tagSuffix}`
  const hwRes = await request.post('http://127.0.0.1:8000/api/v1/homework', {
    headers: hdrs,
    data: {
      class_id: cls.id,
      subject_id: subj.id,
      academic_year_id: activeYear.id,
      title: hwTitle,
      description: 'Complete exercises 1 through 5.',
      due_date: '2026-12-15',
      priority: 'normal',
    },
  })
  expect(hwRes.status()).toBe(201)
  const hw = await hwRes.json()
  return { hw, hwTitle }
}

test.describe('Phase 5 Frontend Fixes & Hardening E2E', () => {
  test.setTimeout(90_000)

  test('UI-03 HomeworkDetail PageHeader renders Edit Assignment and Back to List', async ({ browser, request }, testInfo) => {
    const tag = `D${testInfo.project.name.includes('preview') ? 'P' : 'D'}${testInfo.project.name.includes('mobile') ? 'M' : 'D'}${String(Date.now()).slice(-2)}`
    const { hw, hwTitle } = await seedHomework(request, tag)

    const context = await browser.newContext()
    const page = await context.newPage()
    const consoleErrors = []
    const pageErrors = []
    page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()) })
    page.on('pageerror', (e) => pageErrors.push(String(e)))

    try {
      await loginViaUI(page, ADMIN_EMAIL, ADMIN_PASSWORD)
      await page.goto(`/homework/${hw.id}`, { waitUntil: 'domcontentloaded' })
      await expect(page.getByRole('heading', { name: hwTitle })).toBeVisible({ timeout: 15_000 })

      if (SHOT_DIR) {
        await page.screenshot({ path: `${SHOT_DIR}/phase5_ui03_homework_detail_${testInfo.project.name}.png`, fullPage: true })
      }

      await expect(page.getByRole('link', { name: 'Edit Assignment' })).toBeVisible({ timeout: 5_000 })
      await expect(page.getByRole('link', { name: 'Back to List' })).toBeVisible({ timeout: 5_000 })
      expect(consoleErrors).toEqual([])
      expect(pageErrors).toEqual([])
    } finally {
      await context.close()
    }
  })

  test('UI-02 HomeworkList Delete opens ConfirmModal and deletes assignment', async ({ browser, request }, testInfo) => {
    const tag = `L${testInfo.project.name.includes('preview') ? 'P' : 'D'}${testInfo.project.name.includes('mobile') ? 'M' : 'D'}${String(Date.now()).slice(-2)}`
    const { hw, hwTitle } = await seedHomework(request, tag)

    const context = await browser.newContext()
    const page = await context.newPage()
    const consoleErrors = []
    const pageErrors = []
    page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()) })
    page.on('pageerror', (e) => pageErrors.push(String(e)))

    try {
      await loginViaUI(page, ADMIN_EMAIL, ADMIN_PASSWORD)
      await page.goto('/homework', { waitUntil: 'domcontentloaded' })

      const targetContainer = testInfo.project.name.includes('mobile')
        ? page.locator('.mobile-only-cards > div', { hasText: hwTitle }).first()
        : page.locator('.desktop-only-table tbody tr', { hasText: hwTitle }).first()
      await expect(targetContainer).toBeVisible({ timeout: 15_000 })
      await targetContainer.getByRole('button', { name: 'Delete' }).click()

      if (SHOT_DIR) {
        await page.screenshot({ path: `${SHOT_DIR}/phase5_ui02_homework_delete_modal_${testInfo.project.name}.png`, fullPage: true })
      }

      const dialog = page.locator('[role="dialog"]')
      await expect(dialog).toBeVisible({ timeout: 5_000 })
      await expect(dialog.getByText('Delete Homework')).toBeVisible()
      const confirmDeleteBtn = dialog.getByRole('button', { name: 'Delete' })
      await expect(confirmDeleteBtn).toBeVisible()

      const deletePromise = page.waitForResponse(
        (res) => res.url().includes(`/api/v1/homework/${hw.id}`) && res.request().method() === 'DELETE',
        { timeout: 10_000 },
      )
      await confirmDeleteBtn.click()
      const deleteRes = await deletePromise
      expect(deleteRes.status()).toBe(204)
      await expect(page.getByText(hwTitle)).toHaveCount(0, { timeout: 10_000 })

      expect(consoleErrors).toEqual([])
      expect(pageErrors).toEqual([])
    } finally {
      await context.close()
    }
  })

  test('UI-03/WF-ADMIN-01 Clean Login text and zero console or API errors across all main routes', async ({ browser }) => {
    const context = await browser.newContext()
    const page = await context.newPage()
    const consoleErrors = []
    const pageErrors = []
    const apiFailures = []

    page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()) })
    page.on('pageerror', (e) => pageErrors.push(String(e)))
    page.on('response', (res) => {
      if (res.url().includes('/api/v1/') && res.status() >= 400) {
        apiFailures.push({ url: res.url(), status: res.status() })
      }
    })

    try {
      await page.goto('/login', { waitUntil: 'domcontentloaded' })
      await expect(page.getByRole('link', { name: /parent/i })).toBeVisible()
      await expect(page.getByText('Parent / Student activation')).toHaveCount(0)

      await loginViaUI(page, ADMIN_EMAIL, ADMIN_PASSWORD)

      const routes = [
        '/', '/students', '/enrollments', '/fees', '/fees/defaulters',
        '/marks', '/attendance', '/homework', '/reports', '/analytics',
        '/yearend', '/setup/classes', '/admin/notifications', '/admin/users', '/admin/users/new',
      ]
      for (const route of routes) {
        await page.goto(route, { waitUntil: 'domcontentloaded' })
        await page.waitForTimeout(350)
      }

      // Verify Create User page offers Parent (no removed Student option)
      await expect(page.getByRole('button', { name: /^Student\b/i })).toHaveCount(0)
      await expect(page.getByRole('button', { name: /^Parent\b/i })).toBeVisible()

      expect(consoleErrors).toEqual([])
      expect(pageErrors).toEqual([])
      expect(apiFailures).toEqual([])
    } finally {
      await context.close()
    }
  })
})

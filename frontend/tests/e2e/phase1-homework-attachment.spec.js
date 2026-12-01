import fs from 'node:fs'
import path from 'node:path'
import { test, expect } from '@playwright/test'

const env = globalThis.process?.env ?? {}
const ADMIN_EMAIL = env.E2E_ADMIN_EMAIL || 'principal@simschool.edu'
const ADMIN_PASSWORD = env.E2E_ADMIN_PASSWORD || 'Principal@2025'
const PARENT_EMAIL = env.E2E_PARENT_EMAIL || 'parent001@simfamily.in'
const PARENT_PASSWORD = env.E2E_PARENT_PASSWORD || 'Parent001@2025'
const SHOT_DIR = env.E2E_SCREENSHOT_DIR || ''

async function seedHomeworkWithAttachment(page) {
  const loginRes = await page.request.post('/api/v1/auth/login', {
    form: { username: ADMIN_EMAIL, password: ADMIN_PASSWORD },
  })
  expect(loginRes.status(), 'Admin login failed while seeding homework attachment').toBe(200)
  const adminToken = (await loginRes.json()).access_token

  const yearsRes = await page.request.get('/api/v1/yearend/current-year', {
    headers: { Authorization: `Bearer ${adminToken}` },
  })
  const currentYearId = (await yearsRes.json()).id

  const portalChildrenRes = await page.request.post('/api/v1/auth/login', {
    form: { username: PARENT_EMAIL, password: PARENT_PASSWORD },
  })
  const parentToken = (await portalChildrenRes.json()).access_token
  const childrenRes = await page.request.get('/api/v1/portal/me/children', {
    headers: { Authorization: `Bearer ${parentToken}` },
  })
  const children = await childrenRes.json()
  const child = children[0]
  const classId = child.class_id

  const subjectsRes = await page.request.get('/api/v1/marks/subjects', {
    params: { class_id: classId },
    headers: { Authorization: `Bearer ${adminToken}` },
  })
  const subjectsPayload = await subjectsRes.json()
  const subjects = Array.isArray(subjectsPayload) ? subjectsPayload : (subjectsPayload.subjects || subjectsPayload.items || [])
  const subjectId = subjects[0].id

  const dueDate = new Date(Date.now() + 3 * 86_400_000).toISOString().slice(0, 10)
  const hwRes = await page.request.post('/api/v1/homework', {
    headers: { Authorization: `Bearer ${adminToken}` },
    data: {
      class_id: classId,
      subject_id: subjectId,
      academic_year_id: currentYearId,
      title: 'SEC06 Attachment Security Check',
      description: 'Verify attachment download URL contains no Bearer JWT.',
      instructions: 'Download attached PDF safely.',
      due_date: dueDate,
      priority: 'normal',
      estimated_minutes: 20,
      status: 'published',
    },
  })
  expect(hwRes.status(), `Failed to create test homework: ${await hwRes.text()}`).toBe(201)
  const hw = await hwRes.json()

  const attRes = await page.request.post(`/api/v1/homework/${hw.id}/attachments`, {
    headers: { Authorization: `Bearer ${adminToken}` },
    multipart: {
      file: {
        name: 'sec06_worksheet.pdf',
        mimeType: 'application/pdf',
        buffer: globalThis.Buffer.from('%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n'),
      },
    },
  })
  expect(attRes.status(), `Failed to upload test attachment: ${await attRes.text()}`).toBe(201)
  return hw.id
}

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

test.describe('SEC-06 Homework attachment URL has no Bearer JWT', () => {
  test('HomeworkDetail and PortalHomework never place Bearer JWT in attachment URL or network request', async ({ browser }, testInfo) => {
    const adminCtx = await browser.newContext()
    const adminPage = await adminCtx.newPage()
    const hwId = await seedHomeworkWithAttachment(adminPage)

    const observedRequests = []
    try {
      // 1. Staff/Admin HomeworkDetail view
      await loginViaUI(adminPage, ADMIN_EMAIL, ADMIN_PASSWORD)
      const adminJwt = await adminPage.evaluate(() => sessionStorage.getItem('sms_auth_token'))

      adminPage.on('request', (req) => {
        if (req.url().includes('/api/v1/homework/attachments/')) {
          observedRequests.push({ view: 'HomeworkDetail', url: req.url(), hasAuthHeader: Boolean(req.headers().authorization) })
        }
      })

      await adminPage.goto(`/homework/${hwId}`)
      const staffAttControl = adminPage.locator('a, button', { hasText: /sec06_worksheet\.pdf/i }).first()
      await expect(staffAttControl).toBeVisible({ timeout: 10_000 })

      const staffHref = await staffAttControl.getAttribute('href')
      expect(staffHref || '', 'HomeworkDetail attachment href must not expose ?token= query JWT').not.toContain('token=')

      const staffDlResponse = adminPage.waitForResponse(
        (res) => res.url().includes('/api/v1/homework/attachments/') && res.url().includes('/download'),
        { timeout: 8_000 },
      )
      await staffAttControl.click()
      const resAdmin = await staffDlResponse
      expect(resAdmin.status()).toBe(200)
      expect(resAdmin.url(), 'Network URL in HomeworkDetail must not contain Bearer JWT').not.toContain(adminJwt)
      expect(resAdmin.url(), 'Network URL in HomeworkDetail must not pass raw JWT in query string').not.toMatch(/[?&]token=/)

      if (SHOT_DIR) {
        fs.mkdirSync(SHOT_DIR, { recursive: true })
        await adminPage.screenshot({ path: path.join(SHOT_DIR, `sec06_staff_homework_${testInfo.project.name}.png`), fullPage: true })
      }
    } finally {
      await adminCtx.close()
    }

    // 2. Parent PortalHomework view
    const parentCtx = await browser.newContext()
    const parentPage = await parentCtx.newPage()
    try {
      await loginViaUI(parentPage, PARENT_EMAIL, PARENT_PASSWORD)
      const parentJwt = await parentPage.evaluate(() => sessionStorage.getItem('sms_auth_token'))

      parentPage.on('request', (req) => {
        if (req.url().includes('/api/v1/homework/attachments/')) {
          observedRequests.push({ view: 'PortalHomework', url: req.url(), hasAuthHeader: Boolean(req.headers().authorization) })
        }
      })

      await parentPage.goto('/portal/homework')
      const portalAttControl = parentPage.locator('a, button', { hasText: /sec06_worksheet\.pdf/i }).first()
      await expect(portalAttControl).toBeVisible({ timeout: 10_000 })

      const portalHref = await portalAttControl.getAttribute('href')
      expect(portalHref || '', 'PortalHomework attachment href must not expose ?token= query JWT').not.toContain('token=')

      const portalDlResponse = parentPage.waitForResponse(
        (res) => res.url().includes('/api/v1/homework/attachments/') && res.url().includes('/download'),
        { timeout: 8_000 },
      )
      await portalAttControl.click()
      const resParent = await portalDlResponse
      expect(resParent.status()).toBe(200)
      expect(resParent.url(), 'Network URL in PortalHomework must not contain Bearer JWT').not.toContain(parentJwt)
      expect(resParent.url(), 'Network URL in PortalHomework must not pass raw JWT in query string').not.toMatch(/[?&]token=/)

      console.log(`[E2E:SEC-06:${testInfo.project.name}] observedRequests=${JSON.stringify(observedRequests)}`)

      if (SHOT_DIR) {
        fs.mkdirSync(SHOT_DIR, { recursive: true })
        await parentPage.screenshot({ path: path.join(SHOT_DIR, `sec06_portal_homework_${testInfo.project.name}.png`), fullPage: true })
      }
    } finally {
      await parentCtx.close()
    }
  })
})

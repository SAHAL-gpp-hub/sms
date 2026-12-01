import fs from 'node:fs'
import path from 'node:path'
import { test, expect } from '@playwright/test'

const env = globalThis.process?.env ?? {}
const ADMIN_EMAIL = env.E2E_ADMIN_EMAIL || 'principal@simschool.edu'
const ADMIN_PASSWORD = env.E2E_ADMIN_PASSWORD || 'Principal@2025'
const TEACHER_EMAIL = env.E2E_TEACHER_EMAIL || 'teacher01@simschool.edu'
const TEACHER_PASSWORD = env.E2E_TEACHER_PASSWORD || 'Teacher01@2025'
const UNLINKED_PARENT_EMAIL = env.E2E_UNLINKED_PARENT_EMAIL || 'parent140@simfamily.in'
const UNLINKED_PARENT_PASSWORD = env.E2E_UNLINKED_PARENT_PASSWORD || 'Parent140@2025'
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

async function seedClass1AHomeworkAttachment(page) {
  const loginRes = await page.request.post('/api/v1/auth/login', {
    form: { username: ADMIN_EMAIL, password: ADMIN_PASSWORD },
  })
  expect(loginRes.status()).toBe(200)
  const adminToken = (await loginRes.json()).access_token

  // Locate Class 1-A and Teacher 01's student (id=1, Aarav Patel 001, enrolled in 1-A in year 2025-26)
  const yearsRes = await page.request.get('/api/v1/yearend/years')
  const years = await yearsRes.json()
  const year1 = years.find((y) => y.label === '2025-26') || years[years.length - 1]

  const classesRes = await page.request.get('/api/v1/setup/classes', {
    params: { academic_year_id: year1.id },
    headers: { Authorization: `Bearer ${adminToken}` },
  })
  const classes = await classesRes.json()
  const cls1A = classes.find((c) => String(c.name) === '1' && String(c.division).toUpperCase() === 'A') || classes[0]

  const subjectsRes = await page.request.get('/api/v1/marks/subjects', {
    params: { class_id: cls1A.id },
    headers: { Authorization: `Bearer ${adminToken}` },
  })
  const subjectsPayload = await subjectsRes.json()
  const subjects = Array.isArray(subjectsPayload) ? subjectsPayload : (subjectsPayload.subjects || subjectsPayload.items || [])
  const subjId = subjects[0].id

  const hwRes = await page.request.post('/api/v1/homework', {
    headers: { Authorization: `Bearer ${adminToken}` },
    data: {
      class_id: cls1A.id,
      subject_id: subjId,
      academic_year_id: year1.id,
      title: 'Class 1A Phase2 ACL Check',
      description: 'Attachment for Class 1A only.',
      instructions: 'Only Class 1A parents and staff can view/download.',
      due_date: new Date(Date.now() + 5 * 86_400_000).toISOString().slice(0, 10),
      priority: 'normal',
      estimated_minutes: 15,
      status: 'published',
    },
  })
  expect(hwRes.status(), `Failed to seed Class 1A homework: ${await hwRes.text()}`).toBe(201)
  const hw = await hwRes.json()

  const attRes = await page.request.post(`/api/v1/homework/${hw.id}/attachments`, {
    headers: { Authorization: `Bearer ${adminToken}` },
    multipart: {
      file: {
        name: 'class1a_acl.pdf',
        mimeType: 'application/pdf',
        buffer: globalThis.Buffer.from('%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n'),
      },
    },
  })
  expect(attRes.status()).toBe(201)
  const att = await attRes.json()
  return { cls1AId: cls1A.id, hwId: hw.id, attId: att.id }
}

test.describe('Phase 2 Authorization & Role Isolation E2E', () => {
  test('Teacher 01 can open own Class 1A student detail page (200) and is blocked from Defaulters PDF', async ({ browser }, testInfo) => {
    const setupCtx = await browser.newContext()
    const setupPage = await setupCtx.newPage()
    const seeded = await seedClass1AHomeworkAttachment(setupPage)
    await setupCtx.close()

    const teacherCtx = await browser.newContext()
    const page = await teacherCtx.newPage()
    try {
      await loginViaUI(page, TEACHER_EMAIL, TEACHER_PASSWORD)

      // 1. SEC-02: Teacher 01 opens Student Detail page for Class 1A student #1 -> GET /api/v1/students/1 == 200
      const studentDetailPromise = page.waitForResponse(
        (res) => new URL(res.url()).pathname === '/api/v1/students/1' && res.request().method() === 'GET',
        { timeout: 10_000 },
      )
      await page.goto('/students/1')
      const studentDetailRes = await studentDetailPromise
      expect(
        studentDetailRes.status(),
        `SEC-02: Teacher 01 opening /students/1 got ${studentDetailRes.status()} instead of 200`,
      ).toBe(200)
      await expect(page.locator('body')).toContainText(/Aarav Patel 001/i, { timeout: 10_000 })
      await expect(page.locator('body')).toContainText(/SMS-2025-001/i)

      if (SHOT_DIR) {
        fs.mkdirSync(SHOT_DIR, { recursive: true })
        await page.screenshot({ path: path.join(SHOT_DIR, `phase2_teacher_student_detail_${testInfo.project.name}.png`), fullPage: true })
      }

      // 2. SEC-07: Teacher 01 on /reports must NOT be allowed Defaulters PDF link
      await page.goto('/reports')
      await page.waitForLoadState('networkidle')
      await expect(page.getByText('Fee Defaulter Report')).toHaveCount(0)

      const defaultersTokenStatus = await page.evaluate(async (clsId) => {
        const tok = sessionStorage.getItem('sms_auth_token')
        const res = await fetch(`/api/v1/pdf/token/report/defaulters?class_id=${clsId}`, {
          headers: { Authorization: `Bearer ${tok}` },
        })
        return res.status
      }, seeded.cls1AId)
      expect(defaultersTokenStatus, 'Teacher must receive 403 on /pdf/token/report/defaulters').toBe(403)

      // Direct navigation to /fees/defaulters is also blocked
      await page.goto('/fees/defaulters')
      await page.waitForLoadState('networkidle')
      expect(page.url()).toContain('/unauthorized')

      if (SHOT_DIR) {
        fs.mkdirSync(SHOT_DIR, { recursive: true })
        await page.screenshot({ path: path.join(SHOT_DIR, `phase2_teacher_defaulters_blocked_${testInfo.project.name}.png`), fullPage: true })
      }
      console.log(
        `[E2E:PHASE2-TEACHER:${testInfo.project.name}] studentDetail=${studentDetailRes.status()} defaultersPdfToken=${defaultersTokenStatus} postDefaultersUrl=${page.url()}`,
      )
    } finally {
      await teacherCtx.close()
    }
  })

  test('Unlinked parent is blocked (403) from Class 1A homework and attachment URL', async ({ browser }, testInfo) => {
    const setupCtx = await browser.newContext()
    const setupPage = await setupCtx.newPage()
    const seeded = await seedClass1AHomeworkAttachment(setupPage)
    await setupCtx.close()

    const parentCtx = await browser.newContext()
    const page = await parentCtx.newPage()
    try {
      await loginViaUI(page, UNLINKED_PARENT_EMAIL, UNLINKED_PARENT_PASSWORD)

      // SEC-03: Unlinked parent tries Class 1A homework detail, attachment download URL, and token URL
      const results = await page.evaluate(async ({ hwId, attId }) => {
        const tok = sessionStorage.getItem('sms_auth_token')
        const hdrs = { Authorization: `Bearer ${tok}` }
        const [hwRes, attTokRes, attDlRes] = await Promise.all([
          fetch(`/api/v1/homework/${hwId}`, { headers: hdrs }),
          fetch(`/api/v1/homework/attachments/${attId}/token`, { headers: hdrs }),
          fetch(`/api/v1/homework/attachments/${attId}/download`, { headers: hdrs }),
        ])
        return { hwStatus: hwRes.status, attTokStatus: attTokRes.status, attDlStatus: attDlRes.status }
      }, seeded)

      expect(results.hwStatus, 'Unlinked parent must get 403 on Class 1A homework detail').toBe(403)
      expect(results.attTokStatus, 'Unlinked parent must get 403 on Class 1A attachment token URL').toBe(403)
      expect(results.attDlStatus, 'Unlinked parent must get 403 on Class 1A attachment download URL').toBe(403)

      // Direct browser URL navigation without query token is also blocked (401)
      const navRes = await page.goto(`/api/v1/homework/attachments/${seeded.attId}/download`)
      expect([401, 403]).toContain(navRes.status())

      if (SHOT_DIR) {
        fs.mkdirSync(SHOT_DIR, { recursive: true })
        await page.screenshot({ path: path.join(SHOT_DIR, `phase2_unlinked_parent_blocked_${testInfo.project.name}.png`), fullPage: true })
      }
      console.log(`[E2E:PHASE2-PARENT:${testInfo.project.name}] results=${JSON.stringify(results)} directNav=${navRes.status()}`)
    } finally {
      await parentCtx.close()
    }
  })
})

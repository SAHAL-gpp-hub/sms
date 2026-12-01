import fs from 'node:fs'
import path from 'node:path'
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

test.describe('Phase 4 Year-End Promotion Wizard E2E', () => {
  test.setTimeout(60_000)
  test('BL-YR-01/02 Year-End wizard: lock marks -> candidate list keeps FAIL as retained -> promote', async ({ browser, request }, testInfo) => {
    const modePrefix = (testInfo.project.name.includes('preview') ? 'P' : 'D')
      + (testInfo.project.name.includes('mobile') ? 'M' : 'D')
    const tag = `${modePrefix}${String(Date.now()).slice(-3)}`
    const division = tag

    // 1. Login via API to seed an isolated class division inside active AY 2026-27 + Draft AY 2027-28
    const loginRes = await request.post('http://127.0.0.1:8000/api/v1/auth/login', {
      form: { username: ADMIN_EMAIL, password: ADMIN_PASSWORD },
    })
    expect(loginRes.status()).toBe(200)
    const { access_token: token } = await loginRes.json()
    const hdrs = { Authorization: `Bearer ${token}` }

    const yearsRes = await request.get('http://127.0.0.1:8000/api/v1/yearend/years', { headers: hdrs })
    expect(yearsRes.status()).toBe(200)
    const years = await yearsRes.json()
    const activeYear = years.find((y) => y.is_current || y.status === 'active')
    expect(activeYear).toBeTruthy()

    let draftYear = years.find((y) => y.status === 'draft' && y.id !== activeYear.id)
    if (!draftYear) {
      const nyRes = await request.post('http://127.0.0.1:8000/api/v1/yearend/new-year', {
        headers: hdrs,
        data: { label: '2027-28', start_date: '2027-06-01', end_date: '2028-03-31' },
      })
      if (nyRes.status() === 200) {
        draftYear = await nyRes.json()
      } else {
        const refreshed = await (await request.get('http://127.0.0.1:8000/api/v1/yearend/years', { headers: hdrs })).json()
        draftYear = refreshed.find((y) => y.status === 'draft' && y.id !== activeYear.id)
      }
    }
    expect(draftYear).toBeTruthy()

    const clsRes = await request.post('http://127.0.0.1:8000/api/v1/setup/classes', {
      headers: hdrs,
      data: { name: '1', division, academic_year_id: activeYear.id, capacity: 30, medium: 'English' },
    })
    expect(clsRes.status()).toBe(201)
    const srcClass = await clsRes.json()

    const sPassRes = await request.post('http://127.0.0.1:8000/api/v1/students/', {
      headers: hdrs,
      data: {
        name_en: `E2E Pass ${tag}`,
        name_gu: 'પાસ',
        dob: '2019-03-15',
        gender: 'M',
        class_id: srcClass.id,
        roll_number: 1,
        gr_number: `GR-P-${tag}-${Date.now()}`,
        father_name: 'Pass Father',
        contact: '9876591001',
        admission_date: '2026-06-01',
        academic_year_id: activeYear.id,
      },
    })
    expect(sPassRes.status()).toBe(201)
    const stuPass = await sPassRes.json()

    const sFailRes = await request.post('http://127.0.0.1:8000/api/v1/students/', {
      headers: hdrs,
      data: {
        name_en: `E2E Fail ${tag}`,
        name_gu: 'ફેલ',
        dob: '2019-04-20',
        gender: 'F',
        class_id: srcClass.id,
        roll_number: 2,
        gr_number: `GR-F-${tag}-${Date.now()}`,
        father_name: 'Fail Father',
        contact: '9876591002',
        admission_date: '2026-06-01',
        academic_year_id: activeYear.id,
      },
    })
    expect(sFailRes.status()).toBe(201)
    const stuFail = await sFailRes.json()

    const subjRes = await request.post('http://127.0.0.1:8000/api/v1/marks/subjects', {
      headers: hdrs,
      data: {
        name: 'Arithmetic',
        class_id: srcClass.id,
        max_theory: 100,
        max_practical: 0,
        passing_marks: 35,
        subject_type: 'Theory',
      },
    })
    expect(subjRes.status()).toBe(201)
    const subj = await subjRes.json()

    const examRes = await request.post('http://127.0.0.1:8000/api/v1/marks/exams', {
      headers: hdrs,
      data: {
        name: 'Annual Exam',
        class_id: srcClass.id,
        academic_year_id: activeYear.id,
        exam_date: '2027-03-15',
      },
    })
    expect(examRes.status()).toBe(201)
    const exam = await examRes.json()

    const marksRes = await request.post('http://127.0.0.1:8000/api/v1/marks/bulk', {
      headers: hdrs,
      data: [
        { student_id: stuPass.id, subject_id: subj.id, exam_id: exam.id, theory_marks: 85, is_absent: false },
        { student_id: stuFail.id, subject_id: subj.id, exam_id: exam.id, theory_marks: 18, is_absent: false },
      ],
    })
    expect(marksRes.status()).toBe(200)

    // 2. Drive the real Browser UI Wizard: lock marks -> candidates -> promote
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
      await page.goto('/yearend', { waitUntil: 'domcontentloaded' })
      await expect(page.getByRole('button', { name: /Operations/i })).toBeVisible({ timeout: 15_000 })

      // Step A: Lock Marks on Operations tab
      await page.getByRole('button', { name: /Operations/i }).click()
      const lockCard = page.locator('.ye-card', { hasText: 'Lock Exam Marks' })
      await lockCard.locator('select').first().selectOption(String(activeYear.id))
      await lockCard.getByRole('button', { name: /Lock All Marks/i }).click()

      const lockResPromise = page.waitForResponse(
        (res) => res.url().includes('/api/v1/yearend/lock-marks') && res.request().method() === 'POST',
        { timeout: 10_000 },
      )
      await page.getByRole('button', { name: 'Lock All Marks' }).last().click()
      const lockHttpRes = await lockResPromise
      expect(lockHttpRes.status()).toBe(200)

      // Step B: Switch to Promotion tab -> select source year, Div Y..., target Draft year -> Review Candidates
      await page.getByRole('button', { name: /Promotion/i }).click()
      const promCard = page.locator('.ye-card', { hasText: 'Bulk Promotion' })
      const selects = promCard.locator('select')
      await selects.nth(0).selectOption(String(activeYear.id))
      await expect(selects.nth(1).locator(`option[value="${srcClass.id}"]`)).toBeAttached({ timeout: 10_000 })
      await selects.nth(1).selectOption(String(srcClass.id))
      await selects.nth(2).selectOption(String(draftYear.id))

      const candsPromise = page.waitForResponse(
        (res) => res.url().includes(`/api/v1/yearend/promote/${srcClass.id}/candidates`),
        { timeout: 10_000 },
      )
      await page.getByRole('button', { name: /Review Candidates/i }).click()
      const candsRes = await candsPromise
      expect(candsRes.status()).toBe(200)

      const candidateCard = page.locator('.ye-card', { hasText: 'Candidate List' })
      await expect(candidateCard).toBeVisible()

      const failRow = candidateCard.locator('tbody tr', { hasText: stuFail.name_en })
      const passRow = candidateCard.locator('tbody tr', { hasText: stuPass.name_en })
      await expect(failRow).toBeVisible()
      await expect(passRow).toBeVisible()

      await failRow.scrollIntoViewIfNeeded()
      if (SHOT_DIR) {
        fs.mkdirSync(SHOT_DIR, { recursive: true })
        await page.screenshot({ path: path.join(SHOT_DIR, `phase4_yearend_candidates_${testInfo.project.name}.png`), fullPage: true })
      }

      const failText = await failRow.innerText()
      const passText = await passRow.innerText()
      console.log(`[E2E:BL-YR-01:${testInfo.project.name}] failRow=${JSON.stringify(failText)} passRow=${JSON.stringify(passText)}`)

      // Fail student must retain academic FAIL result + active 'Retain' suggestion (never LOCKED -> Promote)
      await expect(failRow).toContainText('FAIL')
      await expect(failRow).not.toContainText('LOCKED')
      await expect(failRow.locator('button.ye-action-active')).toContainText('Retain')

      await expect(passRow).toContainText('PASS')
      await expect(passRow.locator('button.ye-action-active')).toContainText('Promote')

      // Step C: Execute Promotion
      await candidateCard.getByRole('button', { name: /Run Promotion/i }).click()
      const modalRunBtn = page.locator('[role="dialog"]').getByRole('button', { name: /Run Promotion/i })
      const promJobPromise = page.waitForResponse(
        (res) => res.url().includes('/api/v1/jobs/yearend-promotion') && res.request().method() === 'POST',
        { timeout: 10_000 },
      )
      await modalRunBtn.click()
      const promJobRes = await promJobPromise
      expect([200, 201, 202]).toContain(promJobRes.status())

      await expect(page.getByText('Promotion complete')).toBeVisible({ timeout: 20_000 })
      await expect(page.getByText('1 promoted')).toBeVisible()
      await expect(page.getByText('1 retained')).toBeVisible()

      if (SHOT_DIR) {
        await page.screenshot({ path: path.join(SHOT_DIR, `phase4_yearend_promoted_${testInfo.project.name}.png`), fullPage: true })
      }

      expect(consoleErrors).toEqual([])
      expect(pageErrors).toEqual([])
      expect(apiFailures).toEqual([])
    } finally {
      await context.close()
    }
  })
})

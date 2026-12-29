import axios from 'axios'
import { getToken, clearToken, normalizeAuthUser, setAuthUser, setToken } from './auth'
import { SESSION_EXPIRED_EVENT } from '../components/SessionExpiredModal'

const api = axios.create({
  baseURL: '/api/v1',
  withCredentials: true,
  headers: { 'Content-Type': 'application/json' },
})

function createPdfLoadingWindow(title = 'Preparing PDF', { showElapsed = false } = {}) {
  const popup = window.open('', '_blank')
  if (!popup) return null

  // ── Build the document via the DOM API — never document.write ──────────────
  // document.write bypasses the browser's HTML parser escaping and is a static
  // analysis XSS surface even when current callers only pass safe constants.
  // Using createElement keeps every value out of a parser context entirely.
  const doc = popup.document

  doc.title = title

  // <style>
  const style = doc.createElement('style')
  style.textContent = `
    body {
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      font-family: system-ui, sans-serif;
      background: #f8fafc;
      color: #0f172a;
    }
    .wrap { text-align: center; padding: 24px; }
    .spinner {
      width: 40px; height: 40px;
      margin: 0 auto 16px;
      border: 3px solid #cbd5e1;
      border-top-color: #2563eb;
      border-radius: 999px;
      animation: spin 0.9s linear infinite;
    }
    .sub { margin-top: 8px; color: #64748b; font-size: 14px; }
    @keyframes spin { to { transform: rotate(360deg); } }
  `
  doc.head.appendChild(style)

  // <body> layout
  const wrap = doc.createElement('div')
  wrap.className = 'wrap'

  const spinner = doc.createElement('div')
  spinner.className = 'spinner'
  wrap.appendChild(spinner)

  const heading = doc.createElement('div')
  heading.textContent = title          // textContent — never innerHTML
  wrap.appendChild(heading)

  const sub = doc.createElement('div')
  sub.className = 'sub'

  let elapsedEl = null
  if (showElapsed) {
    elapsedEl = doc.createElement('span')
    elapsedEl.id = 'elapsed'
    elapsedEl.textContent = 'Elapsed: 0s'
    sub.appendChild(elapsedEl)

    const suffix = doc.createTextNode(' — generating your PDF, please keep this tab open.')
    sub.appendChild(suffix)
  } else {
    sub.textContent = 'This may take a few seconds for larger files.'
  }
  wrap.appendChild(sub)
  doc.body.appendChild(wrap)

  // For long-running jobs (class marksheets), update the elapsed timer every
  // second so the user can see the process is still alive instead of staring
  // at a frozen spinner for up to 2 minutes.
  let elapsedTimer = null
  if (showElapsed && elapsedEl) {
    const start = Date.now()
    elapsedTimer = popup.setInterval(() => {
      if (!elapsedEl || popup.closed) {
        popup.clearInterval(elapsedTimer)
        return
      }
      const secs = Math.floor((Date.now() - start) / 1000)
      elapsedEl.textContent = `Elapsed: ${secs}s`
    }, 1000)
  }

  // Expose a stop hook so callers can clear the timer once the PDF arrives.
  popup.__stopPdfTimer = () => {
    if (elapsedTimer) popup.clearInterval(elapsedTimer)
  }
  return popup
}

export async function openSignedPdf(tokenPath, pdfPath, params = {}) {
  const popup = createPdfLoadingWindow()
  try {
    const { data } = await api.get(tokenPath, { params })
    const query = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') query.set(key, value)
    })
    query.set('token', data.token)
    const url = `/api/v1${pdfPath}?${query.toString()}`
    if (popup) {
      popup.location.replace(url)
    } else {
      window.open(url, '_blank', 'noopener,noreferrer')
    }
  } catch (err) {
    if (popup && !popup.closed) popup.close()
    throw err
  }
}

// Like openSignedPdf, but for endpoints that render in a background job and
// return { job_id, poll_url } instead of a PDF. Polls the status endpoint
// until the PDF is ready, then streams it into the same popup as a blob.
// Used for the class marksheet (40 students → too slow for a sync request).
export async function openSignedPdfWithPoll(tokenPath, pdfPath, params = {}, opts = {}) {
  const pollIntervalMs = opts.pollIntervalMs ?? 1500
  const timeoutMs = opts.timeoutMs ?? 120000
  const popup = createPdfLoadingWindow('Preparing marksheets', { showElapsed: true })
  try {
    const { data } = await api.get(tokenPath, { params })

    // First hit returns {job_id, poll_url}; subsequent hits are the PDF blob
    // (done), a 500 (error), or {status:"pending"}.
    // pdfPath is path-only (e.g. /pdf/marksheet/class/2). The Axios instance
    // already has baseURL=/api/v1, so we pass params through Axios rather than
    // hand-building the URL — prepending /api/v1 here would yield
    // /api/v1/api/v1/... (the 404 loop seen in production logs).
    const started = await api.get(pdfPath, { params: { ...params, token: data.token } })
    if (started.data?.job_id && started.data?.poll_url) {
      const deadline = Date.now() + timeoutMs
      // poll_url comes back path-only from the backend; strip any /api/v1
      // prefix defensively, then let Axios add the baseURL.
      const statusUrl = started.data.poll_url.replace(/^\/api\/v1/, '')
      while (Date.now() < deadline) {
        let res
        try {
          // Use validateStatus: () => true so HTTP 500 render errors are read and shown
          // immediately instead of being swallowed as "network blips" until timeout.
          res = await api.get(statusUrl, { responseType: 'blob', validateStatus: () => true })
        } catch {
          // genuine network blip — keep polling until timeout
          await new Promise(r => setTimeout(r, pollIntervalMs))
          continue
        }
        if (res.status === 200 && res.data?.type?.includes('application/pdf')) {
          const blobUrl = window.URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }))
          if (popup) {
            if (popup.__stopPdfTimer) popup.__stopPdfTimer()
            popup.location.replace(blobUrl)
            setTimeout(() => window.URL.revokeObjectURL(blobUrl), 120_000)
          } else {
            window.open(blobUrl, '_blank', 'noopener,noreferrer')
          }
          return
        }
        if (res.status >= 400) {
          let detail = 'PDF generation failed'
          try {
            const text = await res.data.text()
            const parsed = JSON.parse(text)
            detail = parsed?.detail || parsed?.message || detail
          } catch {
            detail = `${res.status}: ${res.statusText || detail}`
          }
          throw new Error(detail)
        }
        await new Promise(r => setTimeout(r, pollIntervalMs))
      }
      throw new Error('PDF generation timed out — please try again.')
    }

    // Backward-compat: endpoint returned a PDF directly (no job).
    if (started.data?.type?.includes('application/pdf')) {
      const blobUrl = window.URL.createObjectURL(new Blob([started.data], { type: 'application/pdf' }))
      if (popup) {
        if (popup.__stopPdfTimer) popup.__stopPdfTimer()
        popup.location.replace(blobUrl)
      } else {
        window.open(blobUrl, '_blank', 'noopener,noreferrer')
      }
    }
  } catch (err) {
    if (popup && !popup.closed) popup.close()
    throw err
  }
}

export async function openProtectedPdf(path, params = {}, fallbackFileName = 'document.pdf') {
  const popup = createPdfLoadingWindow()
  try {
    const res = await api.get(path, { params, responseType: 'blob' })
    const blobUrl = window.URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }))
    if (popup) {
      popup.location.replace(blobUrl)
      setTimeout(() => window.URL.revokeObjectURL(blobUrl), 60_000)
    } else {
      const link = document.createElement('a')
      link.href = blobUrl
      link.download = fallbackFileName
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(blobUrl)
    }
  } catch (err) {
    if (popup && !popup.closed) popup.close()
    throw err
  }
}

const YEAR_SCOPED_GET_PREFIXES = [
  '/analytics/',
  '/attendance/dashboard-stats',
  '/enrollments/',
  '/fees/defaulters',
  '/fees/structure',
  '/marks/exams',
  '/marks/results',
  '/report-cards',
  '/students/',
]

function selectedYearFromStorage() {
  try {
    const value = localStorage.getItem('sms_selected_academic_year_id')
    return value ? Number(value) : null
  } catch {
    return null
  }
}

function shouldAttachSelectedYear(config) {
  if ((config.method || 'get').toLowerCase() !== 'get') return false
  const url = config.url || ''
  return YEAR_SCOPED_GET_PREFIXES.some(prefix => url.startsWith(prefix))
}

api.interceptors.request.use(config => {
  config.metadata = { startTime: performance.now() }
  const token = getToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  if (shouldAttachSelectedYear(config) && !config.params?.academic_year_id && !config.params?.academicYearId) {
    const selected = selectedYearFromStorage()
    if (selected) config.params = { ...(config.params || {}), academic_year_id: selected }
  }
  return config
})

function logSlowRequest(config, prefix = 'request') {
  const started = config?.metadata?.startTime
  if (!started) return
  const duration = performance.now() - started
  if (duration > 500) {
    console.warn(`[perf] Slow ${prefix} (${duration.toFixed(1)}ms): ${config?.method?.toUpperCase()} ${config?.url}`)
  }
}

let _refreshInFlight = null

async function decodeBlobErrorIfNeeded(err) {
  const data = err?.response?.data
  if (typeof Blob !== 'undefined' && data instanceof Blob) {
    try {
      const text = await data.text()
      const parsed = JSON.parse(text)
      if (parsed && typeof parsed === 'object') {
        err.response.data = parsed
      }
    } catch {
      // leave Blob untouched if it isn't JSON
    }
  }
}

api.interceptors.response.use(
  res => {
    logSlowRequest(res.config, 'API request')
    return res
  },
  async err => {
    logSlowRequest(err.config, 'failed API request')
    await decodeBlobErrorIfNeeded(err)
    const url = err.config?.url || ''
    const shouldHandleAuth =
      err.response &&
      err.response.status === 401 &&
      !url.startsWith('/student-auth') &&
      !url.startsWith('/auth/login') &&
      !url.startsWith('/auth/verify-2fa') &&
      !url.startsWith('/auth/refresh') &&
      !err.config?._skipAuthRecovery

    if (shouldHandleAuth) {
      try {
        // Single-flight refresh lock prevents concurrent 401s from triggering
        // refresh-token reuse detection and logging the user out.
        if (!_refreshInFlight) {
          _refreshInFlight = api.post('/auth/refresh', null, { _skipAuthRecovery: true })
            .finally(() => { _refreshInFlight = null })
        }
        const refresh = await _refreshInFlight
        if (refresh.data?.access_token) {
          setToken(refresh.data.access_token)
          setAuthUser(normalizeAuthUser(refresh.data))
          err.config.headers.Authorization = `Bearer ${refresh.data.access_token}`
          err.config._skipAuthRecovery = true
          return api(err.config)
        }
      } catch {
        // Fall through to a user-visible session recovery modal.
      }
      clearToken()
      window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT, {
        detail: { message: 'Your session expired. Log in again, then you will return to this screen.' },
      }))
    }
    return Promise.reject(err)
  }
)

// ── Current year cache ────────────────────────────────────────────────────────
// Fetched once per session so every getClasses() call can scope to the active
// year without each page needing to fetch the year list separately.
let _currentYearId = null
let _currentYearPromise = null
export const SELECTED_YEAR_KEY = 'sms_selected_academic_year_id'

function getSelectedYearId() {
  try {
    const value = localStorage.getItem(SELECTED_YEAR_KEY)
    return value ? Number(value) : null
  } catch {
    return null
  }
}

function withSelectedYear(params = {}) {
  if (params.academic_year_id || params.academicYearId) return params
  const selected = getSelectedYearId()
  return selected ? { ...params, academic_year_id: selected } : params
}

async function getCurrentYearId() {
  const selected = getSelectedYearId()
  if (selected) return selected
  if (_currentYearId !== null && _currentYearId !== undefined) return _currentYearId
  // Deduplicate concurrent calls — only one request in flight at a time
  if (!_currentYearPromise) {
    _currentYearPromise = api.get('/yearend/current-year')
      .then(r => {
        _currentYearId = r.data?.id || null
        return _currentYearId
      })
      .catch(() => {
        // Clear cached promise so transient failures do not lock the session to null.
        _currentYearPromise = null
        return null
      })
  }
  return _currentYearPromise
}

// Call this after login / year activation to bust the cache
export function clearYearCache() {
  _currentYearId = null
  _currentYearPromise = null
}

export function warmCurrentYearCache(yearId) {
  _currentYearId = yearId || null
  _currentYearPromise = yearId ? Promise.resolve(yearId) : null
}

// ── Auth ──────────────────────────────────────────────────────────────────────
export const authAPI = {
  login: (email, password) => {
    const form = new URLSearchParams()
    form.append('username', email)
    form.append('password', password)
    return api.post('/auth/login', form, {
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    })
  },
  register: (data) => api.post('/auth/register', data),
  completeStaffRegistration: (registrationToken, password) =>
    api.post('/auth/complete-registration', { registration_token: registrationToken, password }),
  registerStatus: () => api.get('/auth/register-status'),
  me:       ()     => api.get('/auth/me'),
  logout:   ()     => api.post('/auth/logout'),
  forgotPassword: (username_or_email) => api.post('/auth/forgot-password', { username_or_email }),
  resetPassword: (token, new_password) => api.post('/auth/reset-password', { token, new_password }),
  refresh:  ()     => api.post('/auth/refresh'),
  verify2FA: (challengeId, otp) => api.post('/auth/verify-2fa', { challenge_id: challengeId, otp }),
}

export const studentAuthAPI = {
  startActivation: (data) => api.post('/student-auth/start-activation', data),
  resendOtp:      (activationId) => api.post('/student-auth/resend-otp', { activation_id: activationId }),
  acceptInvite:   (inviteToken) => api.post('/student-auth/accept-invite', { invite_token: inviteToken }),
  verifyOtp:      (activationId, otp) => api.post('/student-auth/verify-otp', { activation_id: activationId, otp }),
  completeRegistration: (activationToken, password = null) =>
    api.post('/student-auth/complete-registration', { activation_token: activationToken, password }),
}

// ── Students ──────────────────────────────────────────────────────────────────
export const studentAPI = {
  list:   (params)     => api.get('/students/', { params: withSelectedYear(params) }),
  get:    (id)         => api.get(`/students/${id}`),
  create: (data)       => api.post('/students/', data),
  update: (id, data)   => api.put(`/students/${id}`, data),
  delete: (id)         => api.delete(`/students/${id}`),
  getTc: (id, params)  => openProtectedPdf(`/students/${id}/tc`, params, `TC_${id}.pdf`),
}

async function downloadBlob(path, fileName) {
  const res = await api.get(path, { responseType: 'blob' })
  const blobUrl = window.URL.createObjectURL(new Blob([res.data]))
  const link = document.createElement('a')
  link.href = blobUrl
  link.download = fileName
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(blobUrl)
}

function buildImportForm(file, options = {}) {
  const form = new FormData()
  form.append('file', file)
  form.append('create_missing_classes', String(Boolean(options.createMissingClasses)))
  return form
}

export const studentImportAPI = {
  downloadTemplate: () => downloadBlob('/imports/students/template', 'student-import-template.csv'),
  downloadSample: () => downloadBlob('/imports/students/sample', 'student-import-sample.csv'),
  preview: (file, options = {}) => api.post('/imports/students/preview', buildImportForm(file, options), {
    headers: { 'Content-Type': 'multipart/form-data' },
  }),
  commit: (file, options = {}) => api.post('/imports/students/commit', buildImportForm(file, options), {
    headers: { 'Content-Type': 'multipart/form-data' },
  }),
  listBatches: () => api.get('/imports/students/batches'),
  rollbackBatch: (batchId) => api.post(`/imports/students/batches/${batchId}/rollback`),
}

// ── Fees ──────────────────────────────────────────────────────────────────────
export const feeAPI = {
  getFeeHeads:        ()       => api.get('/fees/heads'),
  createFeeHead:      (data)   => api.post('/fees/heads', data),
  seedFeeHeads:       ()       => api.post('/fees/heads/seed'),
  getFeeStructures:   (params) => api.get('/fees/structure', { params: withSelectedYear(params) }),
  getFeeStructure:    (id)     => api.get(`/fees/structure/${id}`),
  createFeeStructure: (data)   => api.post('/fees/structure', data),
  previewFeePlan:     (data)   => api.post('/fees/structure/preview', data),
  applyFeePlan:       (data)   => api.post('/fees/structure/apply', data),
  deleteFeeStructure: (id)     => api.delete(`/fees/structure/${id}`),
  assignFees: (classId, academicYearId) =>
    api.post(`/fees/assign/${classId}`, null, {
      params: academicYearId != null && academicYearId !== ''
        ? { academic_year_id: academicYearId }
        : {},
    }),
  getLedger:     (studentId) => api.get(`/fees/ledger/${studentId}`),
  recordPayment: (data)      => api.post('/fees/payment', data),
  getPayments:   (studentId) => api.get(`/fees/payments/${studentId}`),
  downloadReceipt: (paymentId) =>
    openSignedPdf(`/pdf/token/receipt/${paymentId}`, `/pdf/receipt/${paymentId}`),
  getDefaulters: (params)    => api.get('/fees/defaulters', { params: withSelectedYear(params) }),
  getCollectionSummary: (params) =>
    api.get('/fees/collection-summary', { params: withSelectedYear(params) }),
  getMonthlyCollections: (params) =>
    api.get('/fees/monthly-collections', { params }),
  getPaymentOptions: (studentId) => api.get(`/fees/payment-options/${studentId}`),
}


// ── Marks ─────────────────────────────────────────────────────────────────────
export const marksAPI = {
  getSubjects: (classId, includeInactive = false) =>
    api.get('/marks/subjects', {
      params: { class_id: classId, include_inactive: Boolean(includeInactive) },
    }),
  createSubject:  (data) => api.post('/marks/subjects', {
    ...data,
    class_id:      parseInt(data.class_id),
    max_theory:    parseInt(data.max_theory) || 100,
    max_practical: parseInt(data.max_practical) || 0,
  }),
  updateSubject:  (id, data) => api.patch(`/marks/subjects/${id}`, data),
  deleteSubject:  (id)       => api.delete(`/marks/subjects/${id}`),
  seedSubjects:   (classId)  => api.post(`/marks/subjects/seed/${classId}`),

  getExams:   (params) => api.get('/marks/exams', { params: withSelectedYear(params) }),
  getExamNames: (params) => api.get('/marks/exam-names', { params: withSelectedYear(params) }),
  createExam: (data)   => api.post('/marks/exams', {
    ...data,
    class_id:         parseInt(data.class_id),
    academic_year_id: parseInt(data.academic_year_id),
  }),
  deleteExam: (id) => api.delete(`/marks/exams/${id}`),

  getExamConfigs:   (examId)          => api.get(`/marks/exams/${examId}/configs`),
  setExamConfigs:   (examId, configs) => api.put(`/marks/exams/${examId}/configs`, { configs }),
  clearExamConfigs: (examId)          => api.delete(`/marks/exams/${examId}/configs`),

  getMarksEntry: (examId, classId) =>
    api.get('/marks/entry', { params: { exam_id: parseInt(examId), class_id: parseInt(classId) } }),
  bulkSaveMarks: (entries) => api.post('/marks/bulk', entries),
  unlockMarks: (academicYearId) =>
    api.post('/marks/unlock', { academic_year_id: parseInt(academicYearId) }),
  getResults: (examId, classId) =>
    api.get('/marks/results', { params: { exam_id: parseInt(examId), class_id: parseInt(classId) } }),
}

// ── Attendance ────────────────────────────────────────────────────────────────
export const attendanceAPI = {
  getDaily: (classId, date) =>
    api.get('/attendance/daily', { params: { class_id: classId, date } }),
  markBulk: (entries) =>
    api.post('/attendance/bulk', { entries }),
  getMonthlySummary: (classId, year, month) =>
    api.get('/attendance/monthly', { params: { class_id: classId, year, month } }),
  getDashboardStats: (academicYearId) => api.get('/attendance/dashboard-stats', {
    params: academicYearId ? { academic_year_id: academicYearId } : {},
  }),
}

// ── Analytics ────────────────────────────────────────────────────────────────
export const analyticsAPI = {
  summary:            (params) => api.get('/analytics/summary', { params }),
  feeCollection:      (params) => api.get('/analytics/fee-collection', { params }),
  classPerformance:   (params) => api.get('/analytics/class-performance', { params }),
  gradeDistribution:  (params) => api.get('/analytics/grade-distribution', { params }),
  attendanceTrends:   (params) => api.get('/analytics/attendance-trends', { params }),
  // Batched variant — fetches trends for MULTIPLE classes in a single request.
  // Replaces the dashboard's previous pattern of firing one attendanceTrends()
  // call per class in parallel (up to 13 requests for 13 classes).
  // class_names must be sent as repeated query params (class_names=A&class_names=B),
  // which is what FastAPI's `Query(...)` list param expects — axios's default
  // params serializer does NOT produce this format for arrays, so we build the
  // query string manually rather than passing { params: { class_names } }.
  attendanceTrendsBatch: (classNames) => {
    const query = new URLSearchParams()
    classNames.forEach(name => query.append('class_names', name))
    return api.get(`/analytics/attendance-trends-batch?${query.toString()}`)
  },
  topStudents:        (params) => api.get('/analytics/top-students', { params }),
  atRiskAttendance:   (params) => api.get('/analytics/at-risk-attendance', { params }),
}

// ── Year-End ──────────────────────────────────────────────────────────────────
export const yearendAPI = {
  createNewYear:  (data)    => api.post('/yearend/new-year', data),
  activateYear:   (yearId, skipValidation = false) =>
    api.post(`/yearend/activate/${yearId}`, { skip_validation: skipValidation }),
  getCurrentYear: ()        => api.get('/yearend/current-year'),
  getYears:       ()        => api.get('/yearend/years'),

  validatePromotion: (classId, newYearId) =>
    api.get(`/yearend/promote/${classId}/validate`, {
      params: { new_academic_year_id: newYearId },
    }),
  getCandidates: (classId) =>
    api.get(`/yearend/promote/${classId}/candidates`),
  previewPromotion: (classId, newYearId) =>
    api.get(`/yearend/promote/${classId}/preview`, {
      params: { new_academic_year_id: newYearId },
    }),
  promoteClass: (classId, payload) =>
    api.post(`/yearend/promote/${classId}`, payload),
  undoPromotion: (classId, newYearId) =>
    api.post(`/yearend/promote/${classId}/undo`, { new_academic_year_id: newYearId }),

  lockMarks:     (academicYearId) =>
    api.post('/yearend/lock-marks', { academic_year_id: academicYearId }),
  cloneFees:     (fromYearId, toYearId) =>
    api.post('/yearend/clone-fees', { from_year_id: fromYearId, to_year_id: toYearId }),
  cloneSubjects: (fromYearId, toYearId) =>
    api.post('/yearend/clone-subjects', { from_year_id: fromYearId, to_year_id: toYearId }),
  issueTC:       (studentId)   => api.post(`/yearend/issue-tc/${studentId}`),
  backfillEnrollments: ()      => api.post('/yearend/backfill-enrollments'),

  getCalendar:       (yearId, eventType) =>
    api.get(`/yearend/calendar/${yearId}`, { params: eventType ? { event_type: eventType } : {} }),
  addCalendarEvent:  (yearId, data) => api.post(`/yearend/calendar/${yearId}`, data),
  updateCalendarEvent: (eventId, data) => api.put(`/yearend/calendar/event/${eventId}`, data),
  deleteCalendarEvent: (eventId)      => api.delete(`/yearend/calendar/event/${eventId}`),
  seedHolidays:      (yearId)         => api.post(`/yearend/calendar/${yearId}/seed-holidays`),

  getAuditLog: (params) => api.get('/yearend/audit-log', { params }),

  openTcPdf: (studentId, reason = "Parent's Request", conduct = 'Good') =>
    openSignedPdf(`/yearend/tc-pdf-token/${studentId}`, `/yearend/tc-pdf/${studentId}`, { reason, conduct }),
}

export const jobsAPI = {
  get: (id) => api.get(`/jobs/${id}`),
  createYearEndPromotion: (data) => api.post('/jobs/yearend-promotion', data),
  openJobSocket: (id) => {
    const token = getToken()
    if (!token) return null
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    return new WebSocket(`${protocol}//${window.location.host}/ws/jobs/${id}?token=${encodeURIComponent(token)}`)
  },
}

// ── Enrollments ───────────────────────────────────────────────────────────────
export const enrollmentsAPI = {
  list: (params) => api.get('/enrollments/', { params }),
  getById:       (enrollmentId)         => api.get(`/enrollments/${enrollmentId}`),
  getHistory:    (studentId)            => api.get(`/enrollments/student/${studentId}`),
  getRollList:   (classId, academicYearId) =>
    api.get(`/enrollments/class/${classId}/roll-list`, {
      params: { academic_year_id: academicYearId || getSelectedYearId() },
    }),
  reassignRolls: (classId, academicYearId, strategy = 'alphabetical') =>
    api.post('/enrollments/reassign-rolls', {
      class_id: classId, academic_year_id: academicYearId, strategy,
    }),
}

// ── Homework ─────────────────────────────────────────────────────────────────
export const homeworkAPI = {
  create: (data) => api.post('/homework', data),
  list: (params) => api.get('/homework', { params }),
  getSummary: (academicYearId) => api.get('/homework/summary', { params: { academic_year_id: academicYearId } }),
  getById: (id) => api.get(`/homework/${id}`),
  update: (id, data) => api.put(`/homework/${id}`, data),
  archive: (id) => api.post(`/homework/${id}/archive`),
  reopen: (id) => api.post(`/homework/${id}/reopen`),
  delete: (id) => api.delete(`/homework/${id}`),
  uploadAttachment: (id, formData) => api.post(`/homework/${id}/attachments`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  }),
  downloadAttachment: async (attachmentId, fileName = 'attachment') => {
    const res = await api.get(`/homework/attachments/${attachmentId}/download`, {
      responseType: 'blob',
    })
    const blobUrl = window.URL.createObjectURL(res.data)
    const link = document.createElement('a')
    link.href = blobUrl
    link.download = fileName
    document.body.appendChild(link)
    link.click()
    link.remove()
    window.setTimeout(() => window.URL.revokeObjectURL(blobUrl), 60_000)
    return res
  },
  getCompletions: (id) => api.get(`/homework/${id}/completions`),
  
  // Portal methods
  getPortalList: (params) => api.get('/portal/me/homework', { params }),
  completeHomework: (id, data) => api.post(`/portal/me/homework/${id}/complete`, data),
}

// ── Report Cards ─────────────────────────────────────────────────────────────
export const reportCardsAPI = {
  list: (params) => api.get('/report-cards', { params }),
  setLocked: (id, isLocked) => api.patch(`/report-cards/${id}`, { is_locked: isLocked }),
}

const validIdParam = (studentId) => (
  studentId !== undefined && studentId !== null && studentId !== ''
    ? { student_id: studentId }
    : {}
)

// ── Admin / Users ─────────────────────────────────────────────────────────────
export const adminAPI = {
  listUsers:     (params) => api.get('/admin/users', { params }),
  getUser:       (id)     => api.get(`/admin/users/${id}`),
  createUser:           (data)   => api.post('/admin/users', data),
  createSecondaryAdmin: (data)   => api.post('/admin/secondary-admins', data),
  updateUser:    (id, data) => api.put(`/admin/users/${id}`, data),
  resetPassword: (id, newPassword) =>
    api.post(`/admin/users/${id}/reset-password`, { new_password: newPassword }),
  resendTeacherInvite: (id) =>
    api.post(`/admin/users/${id}/resend-invite`),
  resendPendingTeacherInvites: () =>
    api.post('/admin/teachers/resend-pending-invites'),
  deleteUser:    (id)     => api.delete(`/admin/users/${id}`),
  deletePendingInvite: (id) => api.delete(`/admin/users/${id}/invite`),

  listTeacherAssignments: (teacherId) =>
    api.get(`/admin/teachers/${teacherId}/assignments`),
  assignTeacherClass: (teacherId, data) =>
    api.post(`/admin/teachers/${teacherId}/assign-class`, data),
  removeTeacherClass: (teacherId, classId, params = {}) =>
    api.delete(`/admin/teachers/${teacherId}/assign-class/${classId}`, { params }),

  linkStudent:        (data) => api.post('/admin/portal/link-student', data),
  listPortalAccounts: ()     => api.get('/admin/portal/accounts'),

  // Auto-generation endpoints
  getLinkStatus:    (params) => api.get('/admin/portal/link-status', { params }),
  bulkGenerate:     (data)   => api.post('/admin/portal/bulk-generate', data),
  generateForStudent: (studentId, params) =>
    api.post(`/admin/portal/generate/${studentId}`, null, { params }),
  resendActivation: (studentId, accountType) =>
    api.post(`/admin/portal/resend-activation/${studentId}`, { account_type: accountType }),
  createActivationInvite: (studentId, accountType) =>
    api.post(`/admin/portal/invite/${studentId}`, { account_type: accountType }),
  unlinkParent: (studentId, reason) =>
    api.post(`/admin/students/${studentId}/unlink-parent`, { reason }),
  bulkInvitePortal: (data) =>
    api.post('/admin/portal/invite-bulk', data),

  getOtpFailures: (params = {}) =>
    api.get('/admin/notifications/otp-failures', { params }),
  listCorrectionRequests: (params = {}) =>
    api.get('/admin/correction-requests', { params }),
  resolveCorrectionRequest: (id, data) =>
    api.patch(`/admin/correction-requests/${id}`, data),
}

// ── Portal ────────────────────────────────────────────────────────────────────
export const portalAPI = {
  getProfile:           (studentId) => api.get('/portal/me/profile',           { params: validIdParam(studentId) }),
  getResults:           (studentId) => api.get('/portal/me/results',            { params: validIdParam(studentId) }),
  getAttendance:        (studentId) => api.get('/portal/me/attendance',         { params: validIdParam(studentId) }),
  getAttendanceSummary: (studentId) => api.get('/portal/me/attendance/summary', { params: validIdParam(studentId) }),
  getFees:              (studentId) => api.get('/portal/me/fees',               { params: validIdParam(studentId) }),
  getMarksheet: (examId, studentId) =>
    api.get(`/portal/me/marksheet/${examId}`, {
      params: validIdParam(studentId),
      responseType: 'blob',
    }),

  getChildren:        ()    => api.get('/portal/me/children'),
  getChildProfile:    (sid) => api.get(`/portal/me/children/${sid}/profile`),
  getChildResults:    (sid) => api.get(`/portal/me/children/${sid}/results`),
  getChildFees:       (sid) => api.get(`/portal/me/children/${sid}/fees`),
  getChildAttendance: (sid) => api.get(`/portal/me/children/${sid}/attendance`),
  createCorrectionRequest: (data) => api.post('/portal/correction-requests', data),
}

// ── Online Payments ──────────────────────────────────────────────────────────
export const paymentAPI = {
  createOrder: (data) => api.post('/payments/create-order', data),
  verify:      (data) => api.post('/payments/verify', data),
  history:     (studentId) => api.get(`/payments/history/${studentId}`),
  orderStatus: (orderId) => api.get(`/payments/order-status/${orderId}`),
}

// ── Notifications ────────────────────────────────────────────────────────────
export const notificationAPI = {
  list: (params = {}) => api.get('/notifications', { params }),
  stats: (params = {}) => api.get('/notifications/stats', { params }),
  previewFeeReminders: (academicYearId, classId) =>
    api.post('/notifications/preview/fee-reminders', null, {
      params: {
        ...(academicYearId ? { academic_year_id: academicYearId } : {}),
        ...(classId ? { class_id: classId } : {}),
      },
    }),
  previewLowAttendance: (data = {}) => api.post('/notifications/preview/low-attendance', data),
  triggerFeeReminders: (academicYearId, classId) =>
    api.post('/notifications/trigger/fee-reminders', null, {
      params: {
        ...(academicYearId ? { academic_year_id: academicYearId } : {}),
        ...(classId ? { class_id: classId } : {}),
      },
    }),
  triggerLowAttendance: (data = {}) => api.post('/notifications/trigger/low-attendance', data),
  sendTest: (data) => api.post('/notifications/test', data),
  retry: (outboxId) => api.post(`/notifications/retry/${outboxId}`),
  sendRegistrationLink: (data) => api.post('/notifications/send-registration-link', data),
  sendCustomMessage:     (data) => api.post('/notifications/send-custom', data),
}

// ── Setup ─────────────────────────────────────────────────────────────────────
export const setupAPI = {
  seed: () => api.post('/setup/seed'),

  /**
   * getClasses — always scopes to the current active academic year unless
   * an explicit academicYearId is passed. This prevents duplicate class
   * entries when multiple years exist (each year auto-creates 13 classes).
   *
   * Pass academicYearId explicitly when you intentionally want a different
   * year's classes (e.g. YearEnd clone operations, FeeStructure cross-year).
   */
  getClasses: async (academicYearId) => {
    // If caller specified a year, use it directly
    if (academicYearId !== undefined && academicYearId !== null && academicYearId !== '') {
      return api.get('/setup/classes', { params: { academic_year_id: academicYearId } })
    }
    // Otherwise scope to current year automatically
    const yearId = await getCurrentYearId()
    if (yearId) {
      return api.get('/setup/classes', { params: { academic_year_id: yearId } })
    }
    // No current year found — fall back to unfiltered (first-run / no year set up)
    return api.get('/setup/classes')
  },

  getAcademicYears: () => api.get('/setup/academic-years'),
}

// ── Classes ───────────────────────────────────────────────────────────────────
export const classAPI = {
  create: (data) => api.post('/setup/classes', data),
  delete: (id)   => api.delete(`/setup/classes/${id}`),
}

// ── Helpers ───────────────────────────────────────────────────────────────────
export const formatINR = (amount) =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: 'INR',
    minimumFractionDigits: 0, maximumFractionDigits: 2,
  }).format(Number(amount) || 0)

export const extractError = (err) => {
  if (!err || !err.response) return 'Network error — is the backend running?'
  const detail = err.response?.data?.detail
  if (!detail) {
    if (err.response?.data?.message) return err.response.data.message
    if (err.response?.statusText)    return `${err.response.status}: ${err.response.statusText}`
    return 'Something went wrong. Please try again.'
  }
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map(d => {
        if (!d) return null
        if (d.msg) {
          const loc = d.loc?.length ? `${d.loc.join('.')}: ` : ''
          return `${loc}${d.msg}`
        }
        if (d.message) return d.message
        return JSON.stringify(d)
      })
      .filter(Boolean)
      .join('; ')
  }
  if (typeof detail === 'object' && detail.msg) return detail.msg
  return JSON.stringify(detail)
}

export const extractPaymentError = (err) => {
  const status = err?.response?.status
  const detail = err?.response?.data?.detail

  if (!err?.response) {
    return {
      message: 'Could not reach the payment server. Your account was NOT charged. Check your internet and try again.',
      charged: false,
    }
  }
  if (status === 409) {
    return {
      message: detail || 'This fee is already fully paid.',
      charged: false,
    }
  }
  if (status === 422) {
    return {
      message: `Payment validation failed: ${extractError(err)}. Your account was NOT charged.`,
      charged: false,
    }
  }
  if (status >= 500) {
    return {
      message: 'The payment server encountered an error. Please check your records before retrying because the payment status is unknown.',
      charged: 'unknown',
    }
  }
  return { message: extractError(err), charged: false }
}

export default api
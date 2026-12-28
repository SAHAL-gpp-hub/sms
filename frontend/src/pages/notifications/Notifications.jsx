import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import toast from 'react-hot-toast'
import { extractError, notificationAPI, setupAPI, studentAPI } from '../../services/api'
import { EmptyState, PageHeader, Skeleton } from '../../components/UI'

const typeLabel = {
  payment_confirmed: 'Payment',
  fee_due: 'Fee Due',
  low_attendance: 'Low Attendance',
  result_published: 'Result',
  test: 'Test',
  registration_invite: 'Reg. Invite',
  custom_message: 'Custom',
}

const typeOptions = [
  ['payment_confirmed', 'Payment'],
  ['fee_due', 'Fee due'],
  ['low_attendance', 'Low attendance'],
  ['result_published', 'Result'],
  ['custom_message', 'Custom'],
  ['registration_invite', 'Reg. invite'],
  ['test', 'Test'],
]

const statusTabs = [
  { value: '', label: 'All' },
  { value: 'sent', label: 'Sent' },
  { value: 'queued', label: 'Queued' },
  { value: 'failed', label: 'Failed' },
]

const statusDot = {
  sent: '#16a34a',
  failed: '#dc2626',
  queued: '#2563eb',
  pending: '#64748b',
  sending: '#2563eb',
  retry: '#d97706',
}

const typeAccent = {
  payment_confirmed: '#0f766e',
  fee_due: '#d97706',
  low_attendance: '#7c3aed',
  result_published: '#2563eb',
  test: '#64748b',
  registration_invite: '#0891b2',
  custom_message: '#db2777',
}

const channelOptions = [
  ['', 'All channels'],
  ['whatsapp', 'WhatsApp'],
  ['sms', 'SMS'],
]

const MSG_LIMIT = 1000
const PAGE_SIZE = 25

const RECIPIENT_TYPES = [
  { value: 'all_students', label: 'All students' },
  { value: 'all_parents', label: 'All parents' },
  { value: 'class', label: 'Specific class' },
  { value: 'student', label: 'Specific student' },
]

const CHANNEL_OPTIONS = [
  { value: 'whatsapp', label: 'WhatsApp' },
  { value: 'sms', label: 'SMS' },
  { value: 'both', label: 'Both' },
]

const classLabel = cls => cls?.division ? `${cls.name} — ${cls.division}` : cls?.name || ''
const queuedStatuses = new Set(['queued', 'pending', 'retry', 'sending'])

function Btn({ children, onClick, disabled, variant = 'secondary', type = 'button', className = '' }) {
  const mappedVariant = variant === 'primary' ? 'primary' : 'secondary'
  return (
    <button type={type} className={`btn btn-${mappedVariant} ${className}`} onClick={onClick} disabled={disabled}>
      {children}
    </button>
  )
}

function IconButton({ label, onClick, children, active }) {
  return (
    <button type="button" className={`notif-icon-btn ${active ? 'is-active' : ''}`} aria-label={label} title={label} onClick={onClick}>
      {children}
    </button>
  )
}

function StatChip({ label, value, tone = 'neutral' }) {
  return (
    <span className={`notif-stat-chip tone-${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </span>
  )
}

function ChoiceCard({ title, description, onClick, active }) {
  return (
    <button type="button" className={`notif-choice-card ${active ? 'is-active' : ''}`} onClick={onClick}>
      <span>{title}</span>
      <small>{description}</small>
    </button>
  )
}

function Field({ label, hint, children }) {
  return (
    <label className="notif-field">
      <span>
        {label}
        {hint && <small>{hint}</small>}
      </span>
      {children}
    </label>
  )
}

function ToggleGroup({ options, value, onChange }) {
  return (
    <div className="notif-toggle-group">
      {options.map(opt => (
        <button
          type="button"
          key={opt.value}
          className={value === opt.value ? 'is-active' : ''}
          onClick={() => onChange(opt.value)}
        >
          {opt.label}
        </button>
      ))}
    </div>
  )
}

function CustomMessageComposer({ onSent }) {
  const [form, setForm] = useState({
    recipient_type: 'all_students',
    class_id: '',
    student_id: '',
    channel: 'whatsapp',
    message: '',
  })
  const [classes, setClasses] = useState([])
  const [students, setStudents] = useState([])
  const [loadingClasses, setLoadingClasses] = useState(false)
  const [loadingStudents, setLoadingStudents] = useState(false)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [sending, setSending] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    setLoadingClasses(true)
    setupAPI.getClasses()
      .then(r => setClasses(r.data || []))
      .catch(err => setError(`Failed to load classes: ${extractError(err)}`))
      .finally(() => setLoadingClasses(false))
  }, [])

  useEffect(() => {
    if (form.recipient_type !== 'student') return
    if (!form.class_id) {
      setStudents([])
      return
    }
    setLoadingStudents(true)
    studentAPI.list({ class_id: form.class_id, page_size: 200 })
      .then(r => setStudents(r.data?.items || r.data || []))
      .catch(err => setError(`Failed to load students: ${extractError(err)}`))
      .finally(() => setLoadingStudents(false))
  }, [form.recipient_type, form.class_id])

  const set = (key, value) => {
    setError('')
    setResult(null)
    setForm(f => ({ ...f, [key]: value }))
  }

  const recipientLabel = useMemo(() => {
    const rt = RECIPIENT_TYPES.find(r => r.value === form.recipient_type)
    if (!rt) return ''
    if (form.recipient_type === 'class') {
      const cls = classes.find(c => String(c.id) === String(form.class_id))
      return cls ? `${rt.label} — ${classLabel(cls)}` : rt.label
    }
    if (form.recipient_type === 'student') {
      const s = students.find(student => String(student.id) === String(form.student_id))
      return s ? `${rt.label} — ${s.name_en || s.name}` : rt.label
    }
    return rt.label
  }, [classes, form, students])

  const canSubmit = useMemo(() => {
    if (!form.message.trim() || form.message.length > MSG_LIMIT) return false
    if (form.recipient_type === 'class' && !form.class_id) return false
    if (form.recipient_type === 'student' && !form.student_id) return false
    return true
  }, [form])

  const handleConfirm = async () => {
    setSending(true)
    setConfirmOpen(false)
    setError('')
    try {
      const payload = {
        recipient_type: form.recipient_type,
        channel: form.channel,
        message: form.message.trim(),
        ...(form.recipient_type === 'class' ? { class_id: Number(form.class_id) } : {}),
        ...(form.recipient_type === 'student' ? { student_id: Number(form.student_id) } : {}),
      }
      const res = await notificationAPI.sendCustomMessage(payload)
      setResult(res.data)
      toast.success(`${res.data.sent} message${res.data.sent !== 1 ? 's' : ''} sent`)
      setForm(f => ({ ...f, message: '', class_id: '', student_id: '' }))
      onSent?.()
    } catch (err) {
      const msg = extractError(err)
      setError(msg)
      toast.error(msg)
    } finally {
      setSending(false)
    }
  }

  const charsLeft = MSG_LIMIT - form.message.length

  return (
    <>
      {confirmOpen && (
        <div className="notif-confirm">
          <button className="notif-backdrop" type="button" aria-label="Close confirmation" onClick={() => setConfirmOpen(false)} />
          <div className="notif-confirm-card" role="dialog" aria-modal="true">
            <h3>Send this message?</h3>
            <p>
              To <strong>{recipientLabel}</strong> via <strong>{form.channel}</strong>
            </p>
            <div className="notif-message-box">{form.message.trim()}</div>
            <div className="notif-actions">
              <Btn variant="primary" onClick={handleConfirm}>Confirm &amp; send</Btn>
              <Btn onClick={() => setConfirmOpen(false)}>Cancel</Btn>
            </div>
          </div>
        </div>
      )}

      <div className="notif-form-stack">
        <Field label="Recipients">
          <ToggleGroup
            options={RECIPIENT_TYPES}
            value={form.recipient_type}
            onChange={v => {
              set('recipient_type', v)
              setForm(f => ({ ...f, class_id: '', student_id: '' }))
            }}
          />
        </Field>

        {(form.recipient_type === 'class' || form.recipient_type === 'student') && (
          <Field label="Class">
            <select value={form.class_id} onChange={e => { set('class_id', e.target.value); set('student_id', '') }} disabled={loadingClasses}>
              <option value="">{loadingClasses ? 'Loading...' : 'Select class'}</option>
              {classes.map(c => <option key={c.id} value={c.id}>{classLabel(c)}</option>)}
            </select>
          </Field>
        )}

        {form.recipient_type === 'student' && (
          <Field label="Student">
            <select value={form.student_id} onChange={e => set('student_id', e.target.value)} disabled={!form.class_id || loadingStudents}>
              <option value="">{!form.class_id ? 'Select a class first' : loadingStudents ? 'Loading...' : 'Select student'}</option>
              {students.map(s => <option key={s.id} value={s.id}>{s.name_en || s.name}</option>)}
            </select>
          </Field>
        )}

        <Field label="Channel">
          <ToggleGroup options={CHANNEL_OPTIONS} value={form.channel} onChange={v => set('channel', v)} />
        </Field>

        <Field label="Message" hint={`${form.message.length} / ${MSG_LIMIT}`}>
          <textarea
            value={form.message}
            onChange={e => set('message', e.target.value)}
            placeholder="Type your message..."
            rows={6}
            maxLength={MSG_LIMIT + 50}
          />
          <div className={`notif-char-count ${charsLeft < 0 ? 'is-over' : ''}`}>
            {charsLeft < 0 ? `${Math.abs(charsLeft)} over limit` : `${charsLeft} remaining`}
          </div>
        </Field>

        {error && <div className="notif-alert is-error">{error}</div>}
        {result && (
          <div className="notif-alert is-success">
            <strong>Done.</strong> {result.sent} message{result.sent !== 1 ? 's' : ''} sent
            {result.failed > 0 && <span> · {result.failed} failed</span>}
          </div>
        )}

        <Btn variant="primary" disabled={!canSubmit || sending} onClick={() => setConfirmOpen(true)}>
          {sending ? 'Sending...' : 'Send message'}
        </Btn>
      </div>
    </>
  )
}

function QuickBlastFlow({ onSent }) {
  const [kind, setKind] = useState('')
  const [scope, setScope] = useState('school')
  const [classId, setClassId] = useState('')
  const [classes, setClasses] = useState([])
  const [loadingClasses, setLoadingClasses] = useState(false)
  const [preview, setPreview] = useState(null)
  const [busy, setBusy] = useState('')

  useEffect(() => {
    setLoadingClasses(true)
    setupAPI.getClasses()
      .then(r => setClasses(r.data || []))
      .catch(err => toast.error(extractError(err)))
      .finally(() => setLoadingClasses(false))
  }, [])

  useEffect(() => {
    setPreview(null)
  }, [kind, scope, classId])

  const selectedClassId = scope === 'class' && classId ? Number(classId) : undefined
  const canPreview = kind && (scope === 'school' || classId)

  const previewBlast = async () => {
    if (!canPreview) return
    try {
      setBusy('preview')
      const res = kind === 'fees'
        ? await notificationAPI.previewFeeReminders(undefined, selectedClassId)
        : await notificationAPI.previewLowAttendance({ ...(selectedClassId ? { class_id: selectedClassId } : {}) })
      setPreview(res.data)
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setBusy('')
    }
  }

  const triggerBlast = async () => {
    if (!preview) {
      toast.error('Preview recipients before sending')
      return
    }
    try {
      setBusy('send')
      const res = kind === 'fees'
        ? await notificationAPI.triggerFeeReminders(undefined, selectedClassId)
        : await notificationAPI.triggerLowAttendance({ ...(selectedClassId ? { class_id: selectedClassId } : {}) })
      toast.success(`${res.data.queued || 0} notification${res.data.queued === 1 ? '' : 's'} queued`)
      setPreview(null)
      onSent?.()
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="notif-form-stack">
      <div className="notif-choice-grid">
        <ChoiceCard title="Fee reminders" description="Outstanding fee balances" active={kind === 'fees'} onClick={() => setKind('fees')} />
        <ChoiceCard title="Attendance alerts" description="Low attendance warnings" active={kind === 'attendance'} onClick={() => setKind('attendance')} />
      </div>

      <Field label="Scope">
        <ToggleGroup
          options={[
            { value: 'school', label: 'All Classes' },
            { value: 'class', label: 'Specific class' },
          ]}
          value={scope}
          onChange={v => {
            setScope(v)
            setClassId('')
          }}
        />
      </Field>

      {scope === 'class' && (
        <Field label="Class">
          <select value={classId} onChange={e => setClassId(e.target.value)} disabled={loadingClasses}>
            <option value="">{loadingClasses ? 'Loading...' : 'Select class'}</option>
            {classes.map(c => <option key={c.id} value={c.id}>{classLabel(c)}</option>)}
          </select>
        </Field>
      )}

      <Btn variant="primary" disabled={!canPreview || busy === 'preview'} onClick={previewBlast}>
        {busy === 'preview' ? 'Previewing...' : 'Preview recipients'}
      </Btn>

      {preview && (
        <div className="notif-preview">
          <div className="notif-preview-head">
            <div>
              <strong>{preview.recipient_count}</strong>
              <span>recipients</span>
            </div>
            <div>
              <strong>{preview.excluded_count}</strong>
              <span>excluded</span>
            </div>
          </div>
          {preview.provider_warning && <div className="notif-alert is-warning">{preview.provider_warning}</div>}
          {preview.sample_message && (
            <div className="notif-sample">
              <span>Sample message</span>
              <p>{preview.sample_message}</p>
            </div>
          )}
          {preview.recipients?.length > 0 && (
            <div className="notif-recipient-list">
              {preview.recipients.map(recipient => (
                <div key={`${recipient.student_id}-${recipient.phone || 'missing'}`}>
                  <strong>{recipient.student_name}</strong>
                  <span>{recipient.phone}</span>
                </div>
              ))}
            </div>
          )}
          <Btn variant="primary" disabled={busy === 'send' || preview.recipient_count <= 0} onClick={triggerBlast}>
            {busy === 'send' ? 'Sending...' : 'Confirm & send'}
          </Btn>
        </div>
      )}
    </div>
  )
}

function SendOverlay({ open, onClose, onSent }) {
  const [step, setStep] = useState('choice')

  const close = () => {
    setStep('choice')
    onClose()
  }

  if (!open) return null

  return (
    <div className="notif-overlay-shell">
      <button className="notif-backdrop" type="button" aria-label="Close send panel" onClick={close} />
      <aside className="notif-send-panel" role="dialog" aria-modal="true" aria-label="Send notification">
        <div className="notif-send-head">
          {step !== 'choice' ? (
            <IconButton label="Back" onClick={() => setStep('choice')}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M15 18l-6-6 6-6" /></svg>
            </IconButton>
          ) : <span />}
          <div>
            <h2>Send</h2>
            <p>{step === 'choice' ? 'Choose a flow' : step === 'quick' ? 'Quick blast' : 'Custom message'}</p>
          </div>
          <IconButton label="Close" onClick={close}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M18 6L6 18M6 6l12 12" /></svg>
          </IconButton>
        </div>

        <div className="notif-send-body">
          {step === 'choice' && (
            <div className="notif-choice-grid">
              <ChoiceCard title="Quick blast" description="Fee reminders or attendance alerts with backend preview" onClick={() => setStep('quick')} />
              <ChoiceCard title="Custom message" description="Use the existing recipient, class, student, channel and message composer" onClick={() => setStep('custom')} />
            </div>
          )}
          {step === 'quick' && <QuickBlastFlow onSent={onSent} />}
          {step === 'custom' && <CustomMessageComposer onSent={onSent} />}
        </div>
      </aside>
    </div>
  )
}

function groupLabel(date) {
  const today = new Date()
  const yesterday = new Date()
  yesterday.setDate(today.getDate() - 1)
  if (date.toDateString() === today.toDateString()) return 'Today'
  if (date.toDateString() === yesterday.toDateString()) return 'Yesterday'
  return 'Earlier'
}

function groupedRows(rows) {
  return rows.reduce((groups, row) => {
    const date = row.created_at ? new Date(row.created_at) : new Date(0)
    const label = row.created_at ? groupLabel(date) : 'Earlier'
    if (!groups[label]) groups[label] = []
    groups[label].push(row)
    return groups
  }, {})
}

function FeedItem({ row, busy, onRetry }) {
  const retryable = ['failed', 'retry'].includes(row.status)
  return (
    <article
      className={`notif-feed-item status-${row.status || 'unknown'}`}
      style={{ '--row-accent': typeAccent[row.notification_type] || '#64748b' }}
    >
      <div className="notif-feed-main">
        <div className="notif-feed-meta">
          <span>{typeLabel[row.notification_type] || row.notification_type}</span>
          <span>{row.channel}</span>
          <span className="notif-status">
            <i style={{ background: statusDot[row.status] || '#64748b' }} />
            {row.status}
          </span>
        </div>
        <div className="notif-recipient">{row.recipient_phone || row.recipients?.join(', ') || 'No recipient'}</div>
        <p>{row.message_preview || row.template_name || 'No message preview available'}</p>
        {row.error_message && <div className="notif-row-error">{row.error_message}</div>}
      </div>
      <div className="notif-feed-side">
        <time>{row.created_at ? new Date(row.created_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '-'}</time>
        {retryable && (
          <Btn variant="secondary" disabled={busy === `retry-${row.id}`} onClick={() => onRetry(row)}>
            {busy === `retry-${row.id}` ? 'Retrying...' : 'Retry'}
          </Btn>
        )}
      </div>
    </article>
  )
}

function FilterSheet({ open, filters, setFilters, onClose }) {
  if (!open) return null
  return (
    <div className="notif-filter-popover">
      <Field label="Type">
        <select value={filters.notification_type} onChange={e => setFilters(f => ({ ...f, notification_type: e.target.value }))}>
          <option value="">All types</option>
          {typeOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </Field>
      <Field label="Channel">
        <select value={filters.channel} onChange={e => setFilters(f => ({ ...f, channel: e.target.value }))}>
          {channelOptions.map(([value, label]) => <option key={value || 'all'} value={value}>{label}</option>)}
        </select>
      </Field>
      <div className="notif-actions">
        <Btn onClick={() => setFilters(f => ({ ...f, notification_type: '', channel: '' }))}>Clear</Btn>
        <Btn variant="primary" onClick={onClose}>Apply</Btn>
      </div>
    </div>
  )
}

export default function Notifications() {
  const [searchParams] = useSearchParams()
  const initialStatus = searchParams.get('status') || ''
  const validStatuses = useMemo(() => new Set(['', 'sent', 'queued', 'failed']), [])
  const [allRows, setAllRows] = useState([])
  const [summaryStats, setSummaryStats] = useState(null)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [hasMore, setHasMore] = useState(false)
  const [filters, setFilters] = useState(() => ({
    notification_type: '',
    status: validStatuses.has(initialStatus) ? initialStatus : '',
    channel: '',
  }))
  const [filterOpen, setFilterOpen] = useState(false)
  const [sendOpen, setSendOpen] = useState(false)
  const [busy, setBusy] = useState('')

  const apiFilters = useMemo(() => {
    const params = { limit: PAGE_SIZE }
    if (filters.notification_type) params.notification_type = filters.notification_type
    if (filters.channel) params.channel = filters.channel
    if (filters.status) params.status = filters.status
    return params
  }, [filters.channel, filters.notification_type, filters.status])

  const load = useCallback((pageNumber = page) => {
    const offset = (pageNumber - 1) * PAGE_SIZE
    setLoading(true)
    const statsParams = {}
    if (filters.notification_type) statsParams.notification_type = filters.notification_type
    if (filters.channel) statsParams.channel = filters.channel
    Promise.all([
      notificationAPI.list({ ...apiFilters, offset }),
      notificationAPI.stats(statsParams),
    ])
      .then(([listRes, statsRes]) => {
        const nextRows = listRes.data || []
        setAllRows(nextRows)
        setHasMore(nextRows.length === PAGE_SIZE)
        if (statsRes?.data) setSummaryStats(statsRes.data)
      })
      .catch(err => toast.error(extractError(err)))
      .finally(() => setLoading(false))
  }, [apiFilters, filters.channel, filters.notification_type, page])

  useEffect(() => { load() }, [load])

  const updateFilters = updater => {
    setPage(1)
    setFilters(updater)
  }

  const rows = useMemo(() => {
    return allRows
  }, [allRows])

  const stats = useMemo(() => summaryStats || ({
    total: allRows.length,
    sent: allRows.filter(r => r.status === 'sent').length,
    queued: allRows.filter(r => queuedStatuses.has(r.status)).length,
    failed: allRows.filter(r => r.status === 'failed').length,
  }), [allRows, summaryStats])

  const activeFilterCount = [filters.notification_type, filters.channel].filter(Boolean).length
  const groups = groupedRows(rows)

  const retryNotification = async row => {
    try {
      setBusy(`retry-${row.id}`)
      await notificationAPI.retry(row.id)
      toast.success('Queued for retry')
      load()
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setBusy('')
    }
  }

  const afterSend = () => {
    load()
  }

  return (
    <div className="notif-page">
      <style>{`
        .notif-page {
          --notif-primary: var(--brand-600);
          --notif-primary-strong: var(--brand-700);
          --notif-primary-soft: var(--brand-50);
          --notif-info: var(--brand-600);
          --notif-info-soft: var(--brand-50);
          --notif-warning: var(--warning-600);
          --notif-warning-soft: var(--warning-50);
          --notif-danger: var(--danger-600);
          --notif-danger-soft: var(--danger-50);
          --notif-violet: var(--purple-600);
          --notif-violet-soft: var(--purple-50);
          height: 100%;
          overflow: auto;
          background: var(--surface-page, #f6f7f9);
          color: var(--text-primary, #0f172a);
          font-family: var(--font-sans, inherit);
        }
        .notif-wrap { width: min(1520px, calc(100% - 32px)); margin: 0 auto; padding: 16px 0 24px; }
        .notif-stat-chip { display: inline-flex; align-items: center; gap: 6px; min-height: 30px; padding: 5px 10px; border: 1px solid var(--border-default); border-radius: var(--radius-full); background: var(--surface-0); font-size: 12px; color: var(--text-secondary); box-shadow: var(--shadow-xs); }
        .notif-stat-chip strong { color: var(--text-primary, #0f172a); font-size: 12px; }
        .notif-stat-chip.tone-success strong { color: var(--success-700); }
        .notif-stat-chip.tone-info strong { color: var(--brand-700); }
        .notif-stat-chip.tone-danger strong { color: var(--danger-700); }
        .notif-stat-chip.tone-success { border-color: var(--success-100); background: var(--success-50); }
        .notif-stat-chip.tone-info { border-color: var(--brand-100); background: var(--brand-50); }
        .notif-stat-chip.tone-danger { border-color: var(--danger-100); background: var(--danger-50); }
        .notif-log-card {
          margin-top: 2px;
          background: var(--surface-page, #f6f7f9);
        }
        .notif-tabs-row { position: relative; display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 12px 16px 0; flex-wrap: wrap; border-bottom: 1px solid var(--border-subtle); }
        .notif-tabs { display: flex; align-items: center; gap: 18px; flex-wrap: wrap; }
        .notif-tab { border: 0; border-bottom: 2px solid transparent; background: transparent; padding: 8px 0; color: var(--text-secondary, #64748b); font: inherit; font-size: 13px; font-weight: 750; cursor: pointer; }
        .notif-tab.is-active { color: var(--notif-primary-strong); border-bottom-color: var(--notif-primary); }
        .notif-icon-btn { width: 36px; min-height: 36px; padding: 0; display: inline-flex; align-items: center; justify-content: center; font: inherit; font-weight: 800; cursor: pointer; border-radius: var(--radius-md); border: 1px solid var(--border-default); background: var(--surface-0); color: var(--text-secondary); }
        .notif-icon-btn.is-active { background: var(--notif-primary); border-color: var(--notif-primary); color: #fff; }
        .notif-filter-control { position: relative; }
        .notif-filter-popover { position: absolute; right: 0; top: 44px; width: min(320px, calc(100vw - 32px)); background: var(--surface-0, #fff); border: 1px solid var(--border-default, #e5e7eb); border-radius: 8px; box-shadow: var(--shadow-lg, 0 18px 40px rgba(15,23,42,.14)); padding: 14px; z-index: 20; display: grid; gap: 12px; }
        .notif-feed { display: grid; padding: 8px 0 0; }
        .notif-day-group { display: grid; }
        .notif-day-label { font-size: 12px; font-weight: 850; color: var(--text-secondary, #64748b); text-transform: uppercase; letter-spacing: .04em; padding: 12px 18px 8px; background: var(--gray-50); border-top: 1px solid var(--border-subtle); border-bottom: 1px solid var(--border-subtle); }
        .notif-feed-item { position: relative; display: grid; grid-template-columns: minmax(0, 1fr) minmax(156px, auto); gap: 18px; padding: 14px 18px 14px 22px; border-bottom: 1px solid var(--border-subtle); background: var(--surface-0); overflow: hidden; }
        .notif-feed-item::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 4px; background: var(--row-accent); }
        .notif-feed-item:hover { background: var(--gray-50); }
        .notif-feed-main { min-width: 0; display: grid; gap: 5px; }
        .notif-feed-meta { display: flex; gap: 7px; align-items: center; flex-wrap: wrap; font-size: 11px; font-weight: 850; color: var(--text-secondary, #64748b); text-transform: uppercase; letter-spacing: .04em; }
        .notif-feed-meta > span { background: var(--gray-50); border: 1px solid var(--border-default); border-radius: var(--radius-full); padding: 3px 7px; line-height: 1; }
        .notif-status { display: inline-flex; align-items: center; gap: 5px; }
        .notif-status i { width: 7px; height: 7px; border-radius: 999px; display: inline-block; }
        .notif-recipient { font-size: 13px; font-weight: 850; color: var(--text-primary, #0f172a); overflow-wrap: anywhere; }
        .notif-feed-item p { margin: 0; color: var(--text-secondary, #64748b); font-size: 13px; line-height: 1.5; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
        .notif-row-error { color: #b91c1c; font-size: 12px; line-height: 1.45; overflow-wrap: anywhere; }
        .notif-feed-side { display: flex; flex-direction: column; align-items: flex-end; gap: 10px; }
        .notif-feed-side time { font-size: 12px; color: var(--text-tertiary, #94a3b8); white-space: nowrap; }
        .notif-pagination { display: flex; align-items: center; justify-content: center; gap: 10px; padding: 0 16px 16px; flex-wrap: wrap; }
        .notif-pagination span { color: var(--text-secondary, #64748b); font-size: 13px; font-weight: 800; }
        .notif-form-stack { display: grid; gap: 16px; }
        .notif-field { display: grid; gap: 7px; font-size: 12px; font-weight: 850; color: var(--text-secondary, #64748b); text-transform: uppercase; letter-spacing: .04em; }
        .notif-field > span { display: flex; justify-content: space-between; gap: 10px; align-items: baseline; }
        .notif-field small { color: var(--text-tertiary, #94a3b8); font-size: 11px; font-weight: 750; text-transform: none; letter-spacing: 0; }
        .notif-field select, .notif-field textarea { width: 100%; border: 1px solid var(--border-default, #d1d5db); border-radius: 8px; background: var(--surface-0, #fff); color: var(--text-primary, #0f172a); font: inherit; font-size: 13px; font-weight: 650; outline: none; }
        .notif-field select { height: 38px; padding: 0 10px; }
        .notif-field textarea { min-height: 128px; resize: vertical; padding: 10px 12px; line-height: 1.55; text-transform: none; letter-spacing: 0; }
        .notif-toggle-group { display: flex; flex-wrap: wrap; gap: 7px; }
        .notif-toggle-group button { min-height: 34px; padding: 0 11px; border-radius: 999px; border: 1px solid var(--border-default, #e5e7eb); background: var(--surface-0, #fff); color: var(--text-secondary, #64748b); font: inherit; font-size: 12px; font-weight: 800; cursor: pointer; }
        .notif-toggle-group button.is-active { background: var(--notif-primary); border-color: var(--notif-primary); color: #fff; }
        .notif-choice-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
        .notif-choice-card { text-align: left; border: 1px solid var(--border-default); background: var(--surface-0); border-radius: var(--radius-md); padding: 14px; min-height: 104px; cursor: pointer; font: inherit; display: grid; align-content: start; gap: 6px; box-shadow: var(--shadow-xs); }
        .notif-choice-card:hover { border-color: var(--brand-200); background: var(--brand-50); }
        .notif-choice-card.is-active { border-color: var(--brand-500); box-shadow: inset 0 0 0 1px var(--brand-500), var(--shadow-sm); background: var(--brand-50); }
        .notif-choice-card span { font-size: 14px; font-weight: 850; color: var(--text-primary, #0f172a); }
        .notif-choice-card small { font-size: 12.5px; line-height: 1.45; color: var(--text-secondary, #64748b); }
        .notif-overlay-shell, .notif-confirm { position: fixed; inset: 0; z-index: 300; display: flex; justify-content: flex-end; }
        .notif-backdrop { position: absolute; inset: 0; border: 0; background: rgba(15,23,42,.45); backdrop-filter: blur(3px); cursor: pointer; }
        .notif-send-panel { position: relative; width: min(520px, 100%); height: 100%; background: var(--surface-0); border-left: 1px solid var(--border-default); box-shadow: var(--shadow-xl, -20px 0 50px rgba(15,23,42,.16)); display: flex; flex-direction: column; }
        .notif-send-head { min-height: 66px; padding: 12px 14px; border-bottom: 1px solid var(--border-subtle); display: grid; grid-template-columns: 36px minmax(0, 1fr) 36px; align-items: center; gap: 10px; }
        .notif-send-head h2 { margin: 0; text-align: center; font-size: 17px; font-weight: 850; }
        .notif-send-head p { margin: 2px 0 0; text-align: center; color: var(--text-secondary, #64748b); font-size: 12px; }
        .notif-send-body { padding: 16px; overflow: auto; min-height: 0; }
        .notif-preview { border: 1px solid var(--border-default); border-radius: var(--radius-md); padding: 14px; display: grid; gap: 12px; background: var(--surface-1); }
        .notif-preview-head { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
        .notif-preview-head div { border: 1px solid var(--border-default); border-radius: var(--radius-md); padding: 10px; display: grid; gap: 2px; background: var(--surface-0); }
        .notif-preview-head strong { font-size: 24px; line-height: 1; color: var(--brand-700); }
        .notif-preview-head span, .notif-sample span { color: var(--text-secondary, #64748b); font-size: 12px; font-weight: 800; text-transform: uppercase; letter-spacing: .04em; }
        .notif-sample p { margin: 5px 0 0; color: var(--text-primary, #0f172a); font-size: 13px; line-height: 1.5; }
        .notif-recipient-list { display: grid; gap: 6px; max-height: 190px; overflow: auto; }
        .notif-recipient-list div { display: flex; justify-content: space-between; gap: 10px; padding: 8px 0; border-top: 1px solid var(--border-default, #e5e7eb); font-size: 12.5px; }
        .notif-recipient-list span { color: var(--text-secondary, #64748b); overflow-wrap: anywhere; }
        .notif-alert { border-radius: 8px; padding: 10px 12px; font-size: 13px; line-height: 1.45; text-transform: none; letter-spacing: 0; }
        .notif-alert.is-error { background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; }
        .notif-alert.is-success { background: #f0fdf4; border: 1px solid #bbf7d0; color: #15803d; }
        .notif-alert.is-warning { background: #fffbeb; border: 1px solid #fde68a; color: #92400e; }
        .notif-char-count { text-align: right; color: var(--text-tertiary, #94a3b8); font-size: 11px; font-weight: 800; }
        .notif-char-count.is-over { color: #dc2626; }
        .notif-confirm { justify-content: center; align-items: center; padding: 16px; z-index: 420; }
        .notif-confirm-card { position: relative; width: min(440px, 100%); background: var(--surface-0, #fff); border: 1px solid var(--border-default, #e5e7eb); border-radius: 8px; padding: 20px; box-shadow: var(--shadow-xl, 0 24px 64px rgba(15,23,42,.16)); }
        .notif-confirm-card h3 { margin: 0 0 6px; font-size: 16px; }
        .notif-confirm-card p { margin: 0 0 14px; color: var(--text-secondary, #64748b); font-size: 13px; }
        .notif-message-box { padding: 12px; border-radius: 8px; background: var(--surface-page, #f6f7f9); border: 1px solid var(--border-default, #e5e7eb); font-size: 13px; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; margin-bottom: 16px; }
        .notif-actions { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; }
        @media (max-width: 720px) {
          .notif-wrap { width: 100%; padding: 12px; }
          .notif-top-actions { width: 100%; }
          .notif-feed-item { grid-template-columns: 1fr; }
          .notif-feed-side { align-items: flex-start; }
          .notif-feed-side time { white-space: normal; }
          .notif-choice-grid { grid-template-columns: 1fr; }
          .notif-overlay-shell { align-items: flex-end; justify-content: center; }
          .notif-send-panel { height: min(92vh, 760px); border-left: 0; border-radius: 14px 14px 0 0; width: 100%; }
          .notif-filter-control { position: static; }
          .notif-filter-popover { position: fixed; left: 12px; right: 12px; top: auto; bottom: 12px; width: auto; z-index: 220; }
        }
      `}</style>

      <div className="notif-wrap">
        <PageHeader
          title="Notifications"
          subtitle="Chronological WhatsApp and SMS delivery records."
          actions={(
            <>
            <StatChip label="Total" value={stats.total} />
            <StatChip label="Sent" value={stats.sent} tone="success" />
            <StatChip label="Queued" value={stats.queued} tone="info" />
            <StatChip label="Failed" value={stats.failed} tone="danger" />
            <Btn variant="primary" onClick={() => setSendOpen(true)}>Send</Btn>
            </>
          )}
        />

        <div className="card notif-log-card">
          <div className="notif-tabs-row">
            <nav className="notif-tabs" aria-label="Notification status">
              {statusTabs.map(tab => (
                <button
                  key={tab.value || 'all'}
                  type="button"
                  className={`notif-tab ${filters.status === tab.value ? 'is-active' : ''}`}
                  onClick={() => updateFilters(f => ({ ...f, status: tab.value }))}
                >
                  {tab.label}
                </button>
              ))}
            </nav>
            <div className="notif-filter-control">
              <IconButton label="Filter" active={filterOpen || activeFilterCount > 0} onClick={() => setFilterOpen(v => !v)}>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M3 6h18M7 12h10M10 18h4" /></svg>
              </IconButton>
              <FilterSheet open={filterOpen} filters={filters} setFilters={updateFilters} onClose={() => setFilterOpen(false)} />
            </div>
          </div>

          <main className="notif-feed">
            {loading ? (
              Array.from({ length: 8 }).map((_, i) => (
                <div className="notif-feed-item" key={i}>
                  <div className="notif-feed-main">
                    <Skeleton height="14px" width="220px" />
                    <Skeleton height="16px" width="160px" />
                    <Skeleton height="13px" width="80%" />
                  </div>
                  <Skeleton height="34px" width="112px" />
                </div>
              ))
            ) : rows.length === 0 ? (
              <EmptyState title="No notifications yet" description="Delivery records appear here once messages are queued." />
            ) : (
              Object.entries(groups).map(([label, items]) => (
                <section className="notif-day-group" key={label}>
                  <div className="notif-day-label">{label}</div>
                  {items.map(row => <FeedItem key={row.id} row={row} busy={busy} onRetry={retryNotification} />)}
                </section>
              ))
            )}
          </main>

          {!loading && (page > 1 || hasMore) && (
            <div className="notif-pagination">
              <Btn disabled={page === 1} onClick={() => setPage(p => Math.max(1, p - 1))}>
                Previous
              </Btn>
              <span>Page {page}</span>
              <Btn disabled={!hasMore} onClick={() => setPage(p => p + 1)}>
                Next
              </Btn>
            </div>
          )}
        </div>
      </div>

      <SendOverlay open={sendOpen} onClose={() => setSendOpen(false)} onSent={afterSend} />
    </div>
  )
}

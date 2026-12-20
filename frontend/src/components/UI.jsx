// components/UI.jsx — Fully responsive shared UI primitives
import { cloneElement, isValidElement, useEffect, useId, useRef } from 'react'

// ── Skeleton Loader ───────────────────────────────────────────────────────
export function Skeleton({ width, height = '14px', borderRadius = '6px', style = {} }) {
  return (
    <span className="skeleton" style={{
      display: 'inline-block',
      width: width || '100%',
      height,
      borderRadius,
      ...style,
    }} />
  )
}

export function TableSkeleton({ rows = 5, cols = 5 }) {
  return (
    <tbody>
      {Array.from({ length: rows }).map((_, i) => (
        <tr key={i}>
          {Array.from({ length: cols }).map((_, j) => (
            <td key={j} style={{ padding: '12px 16px' }}>
              <Skeleton height="13px" width={j === 0 ? '80px' : j === cols - 1 ? '60px' : '100%'} />
            </td>
          ))}
        </tr>
      ))}
    </tbody>
  )
}

export function CardSkeleton({ lines = 3 }) {
  return (
    <div className="card" style={{ padding: '20px' }}>
      {Array.from({ length: lines }).map((_, i) => (
        <Skeleton key={i} height="14px" style={{ marginBottom: i < lines - 1 ? '10px' : 0, width: i === 0 ? '60%' : '100%' }} />
      ))}
    </div>
  )
}

// ── Empty State ───────────────────────────────────────────────────────────
export function EmptyState({ icon, title, description, action }) {
  return (
    <div className="empty-state">
      <div className="empty-state-icon">{icon}</div>
      <div className="empty-state-title">{title}</div>
      {description && <div className="empty-state-desc">{description}</div>}
      {action && <div style={{ marginTop: '12px' }}>{action}</div>}
    </div>
  )
}

const SCREEN_STATE_META = {
  loading: {
    title: 'Loading',
    description: 'Fetching the latest school records.',
  },
  empty: {
    title: 'Nothing here yet',
    description: 'Records will appear here when they are available.',
  },
  error: {
    title: 'Could not load this screen',
    description: 'Please try again. If this keeps happening, contact the admin.',
  },
  'no-permission': {
    title: 'No permission for this workflow',
    description: 'Your account is not assigned to this class or action.',
  },
  'no-year': {
    title: 'Select an academic year',
    description: 'Choose an academic year before loading records.',
  },
  'no-class': {
    title: 'Select a class',
    description: 'Choose a class before editing records.',
  },
  locked: {
    title: 'Read-only year',
    description: 'This academic year is closed, so records can be viewed but not changed.',
  },
}

export function ScreenState({ type = 'empty', icon, title, description, action }) {
  const meta = SCREEN_STATE_META[type] || SCREEN_STATE_META.empty
  const defaultIcon = type === 'loading'
    ? <span className="spinner" style={{ width: 22, height: 22 }} />
    : (
      <svg width="24" height="24" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.7} d="M12 9v4m0 4h.01M5.07 19h13.86a2 2 0 001.73-3L13.73 4a2 2 0 00-3.46 0L3.34 16a2 2 0 001.73 3z" />
      </svg>
    )
  return (
    <EmptyState
      icon={icon || defaultIcon}
      title={title || meta.title}
      description={description || meta.description}
      action={action}
    />
  )
}

export function ReadonlyBanner({ reason, yearLabel }) {
  return (
    <div style={{
      display: 'flex',
      alignItems: 'flex-start',
      gap: '10px',
      padding: '12px 14px',
      borderRadius: '10px',
      border: '1px solid var(--warning-200)',
      background: 'var(--warning-50)',
      color: 'var(--warning-700)',
      marginBottom: '14px',
    }}>
      <svg width="18" height="18" fill="none" stroke="currentColor" viewBox="0 0 24 24" style={{ flexShrink: 0, marginTop: 1 }}>
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 11V7a4 4 0 10-8 0v4m14 0V7a4 4 0 00-7.465-2M5 11h14v10H5z" />
      </svg>
      <div style={{ minWidth: 0 }}>
        <div style={{ fontSize: '13px', fontWeight: 800 }}>Read-only mode{yearLabel ? ` · ${yearLabel}` : ''}</div>
        <div style={{ fontSize: '12.5px', lineHeight: 1.5, marginTop: 2 }}>
          {reason || 'This academic year is closed. You can review records, but editing is disabled.'}
        </div>
      </div>
    </div>
  )
}

// ── Confirm Modal ─────────────────────────────────────────────────────────
export function ConfirmModal({ open, title, message, confirmLabel = 'Confirm', confirmVariant = 'danger', onConfirm, onCancel, loading }) {
  const titleId = useId()
  const descId = useId()
  const dialogRef = useRef(null)

  useEffect(() => {
    if (!open) return undefined
    const previous = document.activeElement
    const dialog = dialogRef.current
    const focusable = dialog?.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])') || []
    focusable[0]?.focus()

    const onKeyDown = event => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onCancel?.()
        return
      }
      if (event.key !== 'Tab' || focusable.length === 0) return
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', onKeyDown)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = ''
      previous?.focus?.()
    }
  }, [onCancel, open])

  if (!open) return null
  return (
    <div style={{
      position: 'fixed',
      inset: 0,
      zIndex: 200,
      display: 'flex',
      alignItems: 'flex-end',
      justifyContent: 'center',
      padding: '0',
    }}>
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background: 'rgba(15,23,42,0.55)',
          backdropFilter: 'blur(4px)',
        }}
        onClick={onCancel}
      />
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descId}
        style={{
        position: 'relative',
        background: 'var(--surface-0)',
        borderRadius: '16px 16px 0 0',
        padding: '24px 20px 28px',
        width: '100%',
        maxWidth: '480px',
        boxShadow: 'var(--shadow-xl)',
        border: '1px solid var(--border-default)',
        borderBottom: 'none',
      }} className="confirm-modal-inner">
        <h3 id={titleId} style={{ fontSize: '16px', fontWeight: 800, color: 'var(--text-primary)', marginBottom: '8px' }}>
          {title}
        </h3>
        <div id={descId} style={{ fontSize: '13.5px', color: 'var(--text-secondary)', lineHeight: 1.6 }}>
          {message}
        </div>
        <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end', marginTop: '24px' }}>
          <button className="btn btn-secondary" onClick={onCancel} disabled={loading}>
            Cancel
          </button>
          <button
            className={`btn btn-${confirmVariant}`}
            onClick={onConfirm}
            disabled={loading}
          >
            {loading ? <><span className="spinner" style={{ width: '14px', height: '14px' }} /> Processing...</> : confirmLabel}
          </button>
        </div>
      </div>
      <style>{`
        @media (min-width: 640px) {
          .confirm-modal-inner {
            border-radius: 16px !important;
            border-bottom: 1px solid var(--border-default) !important;
          }
          [style*="align-items: flex-end"] {
            align-items: center !important;
            padding: 16px !important;
          }
        }
      `}</style>
    </div>
  )
}

// ── Page Header ───────────────────────────────────────────────────────────
export function PageHeader({ title, subtitle, actions, back }) {
  return (
    <div className="page-header" style={{
      display: 'flex',
      alignItems: 'flex-start',
      justifyContent: 'space-between',
      gap: '12px',
      flexWrap: 'wrap',
      marginBottom: '20px',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flex: 1, minWidth: 0 }}>
        {back && (
          <button
            onClick={back}
            aria-label="Go back"
            style={{
              width: '36px',
              height: '36px',
              minWidth: '36px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              background: 'var(--surface-0)',
              border: '1px solid var(--border-default)',
              borderRadius: '8px',
              cursor: 'pointer',
              color: 'var(--text-secondary)',
              transition: 'all 0.15s',
              flexShrink: 0,
              touchAction: 'manipulation',
            }}
          >
            <svg width="16" height="16" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
          </button>
        )}
        <div style={{ minWidth: 0 }}>
          <h1 className="page-title" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{title}</h1>
          {subtitle && <p className="page-subtitle">{subtitle}</p>}
        </div>
      </div>
      {actions && (
        <div className="page-header-actions" style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap', maxWidth: '100%', minWidth: 0 }}>
          {actions}
        </div>
      )}
    </div>
  )
}

// ── Page Shell ────────────────────────────────────────────────────────────
export function PageShell({ eyebrow, title, subtitle, actions, children, className = '' }) {
  return (
    <div className={`page-shell ${className}`}>
      {(eyebrow || title || subtitle || actions) && (
        <div className="page-header">
          <div style={{ minWidth: 0, flex: 1 }}>
            {eyebrow && <div className="dashboard-kicker">{eyebrow}</div>}
            {title && <h1 className="page-title">{title}</h1>}
            {subtitle && <p className="page-subtitle">{subtitle}</p>}
          </div>
          {actions && <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>{actions}</div>}
        </div>
      )}
      {children}
    </div>
  )
}

// ── Section Panel ────────────────────────────────────────────────────────
export function SectionPanel({ title, subtitle, actions, children, className = '', bodyStyle = {} }) {
  return (
    <section className={`section-panel ${className}`}>
      {(title || subtitle || actions) && (
        <div className="section-panel-header">
          <div style={{ minWidth: 0 }}>
            {title && <div className="section-title">{title}</div>}
            {subtitle && <div style={{ marginTop: '3px', fontSize: '12.5px', color: 'var(--text-tertiary)' }}>{subtitle}</div>}
          </div>
          {actions && <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>{actions}</div>}
        </div>
      )}
      <div className="section-panel-body" style={bodyStyle}>{children}</div>
    </section>
  )
}

// ── Metric Card ──────────────────────────────────────────────────────────
// Compact horizontal layout: icon badge + value/label stack. Sizing is set
// inline (rather than relying on the .metric-card / .metric-value classes
// from the base stylesheet) so height stays tight regardless of global CSS.
export function MetricCard({ label, value, sub, color = 'var(--brand-600)', icon, loading }) {
  return (
    <div
      className="metric-card"
      style={{
        '--metric-color': color,
        display: 'flex',
        alignItems: 'center',
        gap: '10px',
        padding: '10px 12px',
        borderRadius: '12px',
        border: '1px solid var(--border-default)',
        background: 'var(--surface-0)',
        boxShadow: 'var(--shadow-xs)',
        minWidth: 0,
      }}
    >
      {icon && (
        <div
          className="metric-icon"
          style={{
            flexShrink: 0,
            width: '34px',
            height: '34px',
            borderRadius: '9px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color,
            background: `color-mix(in srgb, ${color} 14%, transparent)`,
          }}
        >
          {icon}
        </div>
      )}
      <div style={{ minWidth: 0, lineHeight: 1.2 }}>
        <div
          className="metric-label"
          style={{
            fontSize: '10.5px',
            fontWeight: 700,
            textTransform: 'uppercase',
            letterSpacing: '0.04em',
            color: 'var(--text-tertiary)',
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
          }}
        >
          {label}
        </div>
        <div
          className="metric-value"
          style={{ color, fontSize: '19px', fontWeight: 700, lineHeight: 1.25 }}
        >
          {loading ? <Skeleton height="18px" width="48px" /> : value}
        </div>
        {sub && (
          <div
            className="metric-sub"
            style={{ fontSize: '10.5px', color: 'var(--text-secondary)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}
          >
            {loading ? <Skeleton height="10px" width="60px" /> : sub}
          </div>
        )}
      </div>
    </div>
  )
}

// ── Metric icon set ──────────────────────────────────────────────────────
// Minimal inline SVGs (no external icon package) sized for MetricCard's badge.
const iconProps = { width: 17, height: 17, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round' }

export function IconArrowLeft() {
  return (
    <svg {...iconProps}>
      <path d="M19 12H5" />
      <path d="M11 6 5 12l6 6" />
    </svg>
  )
}

export function IconClipboardList() {
  return (
    <svg {...iconProps}>
      <path d="M9 4h6a1 1 0 0 1 1 1v1H8V5a1 1 0 0 1 1-1Z" />
      <rect x="5" y="5" width="14" height="16" rx="2" />
      <path d="M9 11h6M9 15h6M9 19h3" />
    </svg>
  )
}

export function IconCheckCircle() {
  return (
    <svg {...iconProps}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="m8.5 12 2.4 2.4L15.7 9" />
    </svg>
  )
}

export function IconAlertTriangle() {
  return (
    <svg {...iconProps}>
      <path d="M12 4.5 21 19H3L12 4.5Z" />
      <path d="M12 10v3.5" />
      <circle cx="12" cy="16.7" r="0.6" fill="currentColor" stroke="none" />
    </svg>
  )
}

export function IconEdit3() {
  return (
    <svg {...iconProps}>
      <path d="M15.5 5.5 18.5 8.5 8 19H5v-3L15.5 5.5Z" />
      <path d="M13.5 7.5 16.5 10.5" />
    </svg>
  )
}

export function IconPercent() {
  return (
    <svg {...iconProps}>
      <path d="M5 19 19 5" />
      <circle cx="7" cy="7" r="2.2" />
      <circle cx="17" cy="17" r="2.2" />
    </svg>
  )
}

export function IconUsers() {
  return (
    <svg {...iconProps}>
      <circle cx="9" cy="8" r="3" />
      <path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6" />
      <path d="M16 5.2a3 3 0 0 1 0 5.6" />
      <path d="M18.5 14.5c2 .6 3.5 2.6 3.5 5.5" />
    </svg>
  )
}

export function IconClock() {
  return (
    <svg {...iconProps}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </svg>
  )
}

export function IconCalendar() {
  return (
    <svg {...iconProps}>
      <rect x="4" y="5.5" width="16" height="15" rx="2" />
      <path d="M4 10h16M8 3.5v3M16 3.5v3" />
    </svg>
  )
}


// ── Select ────────────────────────────────────────────────────────────────
export function Select({ label, value, onChange, options, children, placeholder, required, style = {}, ...props }) {
  return (
    <div style={style}>
      {label && (
        <label className="label">
          {label} {required && <span style={{ color: 'var(--danger-500)' }}>*</span>}
        </label>
      )}
      <select className="input" value={value} onChange={onChange} style={{ cursor: 'pointer' }} {...props}>
        {placeholder && <option value="">{placeholder}</option>}
        {Array.isArray(options)
          ? options.map(o => (
              <option key={o.value ?? o} value={o.value ?? o}>
                {o.label ?? o}
              </option>
            ))
          : children}
      </select>
    </div>
  )
}

// ── Field ────────────────────────────────────────────────────────────────
export function Field({ label, required, error, hint, children }) {
  const fieldId = useId()
  const errorId = `${fieldId}-error`
  const hintId = `${fieldId}-hint`
  const describedBy = [
    error ? errorId : null,
    hint && !error ? hintId : null,
  ].filter(Boolean).join(' ') || undefined
  const enhancedChildren = isValidElement(children)
    ? cloneElement(children, {
        'aria-invalid': error ? 'true' : undefined,
        'aria-describedby': describedBy,
      })
    : children
  return (
    <div>
      {label && (
        <label className="label">
          {label} {required && <span aria-hidden="true" style={{ color: 'var(--danger-500)' }}>*</span>}
          {required && <span className="sr-only"> required</span>}
        </label>
      )}
      {enhancedChildren}
      {error && (
        <div id={errorId} role="alert" aria-live="polite" style={{ fontSize: '12px', color: 'var(--danger-600)', marginTop: '4px', display: 'flex', alignItems: 'center', gap: '4px' }}>
          <svg width="12" height="12" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <circle cx="12" cy="12" r="10" strokeWidth={2} />
            <path strokeLinecap="round" strokeWidth={2} d="M12 8v4m0 4h.01" />
          </svg>
          {error}
        </div>
      )}
      {hint && !error && (
        <div id={hintId} style={{ fontSize: '12px', color: 'var(--text-tertiary)', marginTop: '4px' }}>{hint}</div>
      )}
    </div>
  )
}

// ── Status Badge ──────────────────────────────────────────────────────────
export function StatusBadge({ status, children }) {
  const map = {
    // Enrollment / Student Statuses
    'Active':      { cls: 'badge-success', dot: '#22c55e', label: 'Active' },
    'TC_Issued':   { cls: 'badge-warning', dot: '#f59e0b', label: 'TC Issued' },
    'TC Issued':   { cls: 'badge-warning', dot: '#f59e0b', label: 'TC Issued' },
    'Left':        { cls: 'badge-neutral', dot: '#94a3b8', label: 'Left' },
    'Passed_Out':  { cls: 'badge-info',    dot: '#3b82f6', label: 'Passed Out' },
    'Passed Out':  { cls: 'badge-info',    dot: '#3b82f6', label: 'Passed Out' },
    'Alumni':      { cls: 'badge-info',    dot: '#0ea5e9', label: 'Alumni' },
    'On_Hold':     { cls: 'badge-warning', dot: '#d97706', label: 'On Hold' },
    'Detained':    { cls: 'badge-danger',  dot: '#dc2626', label: 'Detained' },
    'Provisional': { cls: 'badge-neutral', dot: '#8b5cf6', label: 'Provisional' },

    // Generic / Homework / Portal Statuses & Priorities
    'success':   { cls: 'badge-success', dot: '#22c55e', label: 'Success' },
    'published': { cls: 'badge-success', dot: '#22c55e', label: 'Published' },
    'completed': { cls: 'badge-success', dot: '#22c55e', label: 'Completed' },
    'error':     { cls: 'badge-danger',  dot: '#ef4444', label: 'Error' },
    'danger':    { cls: 'badge-danger',  dot: '#ef4444', label: 'Danger' },
    'urgent':    { cls: 'badge-danger',  dot: '#ef4444', label: 'Urgent' },
    'high':      { cls: 'badge-danger',  dot: '#ef4444', label: 'High' },
    'overdue':   { cls: 'badge-danger',  dot: '#ef4444', label: 'Overdue' },
    'warning':   { cls: 'badge-warning', dot: '#f59e0b', label: 'Warning' },
    'medium':    { cls: 'badge-warning', dot: '#f59e0b', label: 'Medium' },
    'pending':   { cls: 'badge-warning', dot: '#f59e0b', label: 'Pending' },
    'info':      { cls: 'badge-info',    dot: '#3b82f6', label: 'Info' },
    'normal':    { cls: 'badge-info',    dot: '#3b82f6', label: 'Normal' },
    'low':       { cls: 'badge-info',    dot: '#3b82f6', label: 'Low' },
    'neutral':   { cls: 'badge-neutral', dot: '#94a3b8', label: 'Neutral' },
    'draft':     { cls: 'badge-neutral', dot: '#94a3b8', label: 'Draft' },
  }
  const key = String(status || '').toLowerCase()
  const s = map[status] || map[key] || { cls: 'badge-neutral', dot: '#94a3b8', label: status }
  const content = children ?? (s.label || status)
  return (
    <span className={`badge ${s.cls}`}>
      <span style={{ width: '5px', height: '5px', background: s.dot, borderRadius: '50%', flexShrink: 0 }} />
      {content}
    </span>
  )
}

// ── Loading Page ───────────────────────────────────────────────────────────
export function LoadingPage() {
  return (
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '300px', gap: '12px', color: 'var(--text-tertiary)', fontSize: '14px' }}>
      <span className="spinner" />
      Loading...
    </div>
  )
}

// ── Stats Grid ────────────────────────────────────────────────────────────
export function StatCard({ label, value, sub, color = 'var(--brand-600)', icon, loading }) {
  return (
    <div className="stat-card">
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: '10px' }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="stat-label">{label}</div>
          <div className="stat-value" style={{ color, wordBreak: 'break-word' }}>
            {loading ? <Skeleton height="28px" width="90px" /> : value}
          </div>
          {sub && <div className="stat-sub">{loading ? <Skeleton height="12px" width="70px" style={{ marginTop: '4px' }} /> : sub}</div>}
        </div>
        {icon && (
          <div style={{
            width: '38px',
            height: '38px',
            borderRadius: '10px',
            background: color + '18',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color,
            flexShrink: 0,
          }}>
            {icon}
          </div>
        )}
      </div>
    </div>
  )
}

// ── Tab Bar ───────────────────────────────────────────────────────────────
export function TabBar({ tabs, active, onChange }) {
  return (
    <div style={{ overflowX: 'auto', WebkitOverflowScrolling: 'touch', maxWidth: '100%' }}>
      <div style={{
        display: 'flex',
        gap: '2px',
        background: 'var(--gray-100)',
        padding: '3px',
        borderRadius: '10px',
        width: 'fit-content',
        minWidth: 'max-content',
      }}>
        {tabs.map(tab => (
          <button
            key={tab.value}
            onClick={() => onChange(tab.value)}
            style={{
              padding: '7px 14px',
              borderRadius: '7px',
              border: 'none',
              cursor: 'pointer',
              fontSize: '13px',
              fontWeight: active === tab.value ? 700 : 500,
              color: active === tab.value ? 'var(--text-primary)' : 'var(--text-secondary)',
              background: active === tab.value ? 'var(--surface-0)' : 'transparent',
              boxShadow: active === tab.value ? 'var(--shadow-sm)' : 'none',
              transition: 'all 0.15s',
              fontFamily: 'var(--font-sans)',
              display: 'flex',
              alignItems: 'center',
              gap: '5px',
              whiteSpace: 'nowrap',
              touchAction: 'manipulation',
              minHeight: '36px',
            }}
          >
            {tab.icon && <span style={{ fontSize: '14px' }}>{tab.icon}</span>}
            {tab.label}
            {tab.count !== undefined && (
              <span style={{
                fontSize: '11px',
                fontWeight: 700,
                background: active === tab.value ? 'var(--brand-100)' : 'var(--gray-200)',
                color: active === tab.value ? 'var(--brand-700)' : 'var(--text-tertiary)',
                padding: '1px 6px',
                borderRadius: '20px',
              }}>
                {tab.count}
              </span>
            )}
          </button>
        ))}
      </div>
    </div>
  )
}

// ── Filter Row ────────────────────────────────────────────────────────────
export function FilterRow({ children }) {
  return (
    <div className="data-toolbar">
      <div className="filter-row-inner">
        {children}
      </div>
    </div>
  )
}

// ── Data Toolbar ─────────────────────────────────────────────────────────
export function DataToolbar({ children }) {
  return (
    <div className="data-toolbar">
      <div className="data-toolbar-inner">{children}</div>
    </div>
  )
}

// ── Action Grid ──────────────────────────────────────────────────────────
export function ActionGrid({ actions }) {
  return (
    <div className="action-grid">
      {actions.map(action => {
        const Comp = action.to ? 'a' : 'button'
        const props = action.to ? { href: action.to } : { type: 'button', onClick: action.onClick }
        return (
          <Comp key={action.label} className="action-tile" style={{ '--action-color': action.color || 'var(--brand-600)' }} {...props}>
            {action.icon && <span className="action-tile-icon">{action.icon}</span>}
            <span className="action-tile-label">{action.label}</span>
          </Comp>
        )
      })}
    </div>
  )
}

// ── Responsive Table ─────────────────────────────────────────────────────
export function ResponsiveTable({ children, className = '' }) {
  return (
    <div className="table-scroll-wrapper scroll-shadow-right">
      <table className={`data-table data-table-responsive ${className}`}>{children}</table>
    </div>
  )
}

// ── Mobile Sheet ─────────────────────────────────────────────────────────
export function MobileSheet({ open, title, children, onClose }) {
  if (!open) return null
  return (
    <div className="mobile-sheet-layer">
      <button className="sidebar-backdrop" onClick={onClose} aria-label="Close" />
      <div className="mobile-sheet">
        <div style={{ display: 'flex', justifyContent: 'center', padding: '10px 0 4px' }}>
          <div style={{ width: 38, height: 4, background: 'var(--gray-200)', borderRadius: 999 }} />
        </div>
        {title && <div className="section-panel-header"><div className="section-title">{title}</div></div>}
        <div className="section-panel-body">{children}</div>
      </div>
    </div>
  )
}

// ── Search Input ──────────────────────────────────────────────────────────
export function SearchInput({ value, onChange, placeholder = 'Search...', style = {} }) {
  return (
    <div style={{ position: 'relative', ...style }}>
      <svg
        width="15" height="15" fill="none" stroke="var(--text-tertiary)" viewBox="0 0 24 24"
        style={{ position: 'absolute', left: '10px', top: '50%', transform: 'translateY(-50%)', pointerEvents: 'none' }}
      >
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
      </svg>
      <input
        className="input"
        type="search"
        value={value}
        onChange={e => onChange(e.target.value)}
        placeholder={placeholder}
        style={{ paddingLeft: '34px' }}
      />
    </div>
  )
}

// ── Inline Banner ─────────────────────────────────────────────────────────
const BANNER_ICONS = {
  info: (
    <svg width="15" height="15" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="10" strokeWidth={2} />
      <path strokeLinecap="round" strokeWidth={2} d="M12 8v4m0 4h.01" />
    </svg>
  ),
  warning: (
    <svg width="15" height="15" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v4m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
    </svg>
  ),
  success: (
    <svg width="15" height="15" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5} d="M5 13l4 4L19 7" />
    </svg>
  ),
  danger: (
    <svg width="15" height="15" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v4m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
    </svg>
  ),
}

export function InlineBanner({ type = 'info', title, message, onDismiss }) {
  const styles = {
    info:    { bg: 'var(--brand-50)',   border: 'var(--brand-200)',  color: 'var(--brand-700)' },
    warning: { bg: 'var(--warning-50)', border: '#fde68a',           color: '#92400e' },
    success: { bg: 'var(--success-50)', border: '#bbf7d0',           color: 'var(--success-700)' },
    danger:  { bg: 'var(--danger-50)',  border: 'var(--danger-100)', color: 'var(--danger-700)' },
  }
  const s = styles[type]
  return (
    <div style={{
      background: s.bg,
      border: `1px solid ${s.border}`,
      borderRadius: '10px',
      padding: '12px 14px',
      display: 'flex',
      alignItems: 'flex-start',
      gap: '10px',
      marginBottom: '14px',
    }}>
      <span style={{ flexShrink: 0, lineHeight: 1, marginTop: '1px', color: s.color }}>{BANNER_ICONS[type]}</span>
      <div style={{ flex: 1, minWidth: 0 }}>
        {title && <div style={{ fontSize: '13px', fontWeight: 700, color: s.color, marginBottom: '2px' }}>{title}</div>}
        <div style={{ fontSize: '12.5px', color: s.color, lineHeight: 1.5 }}>{message}</div>
      </div>
      {onDismiss && (
        <button onClick={onDismiss} style={{ background: 'none', border: 'none', cursor: 'pointer', color: s.color, opacity: 0.6, padding: '0', lineHeight: 1, fontSize: '18px', flexShrink: 0 }}>×</button>
      )}
    </div>
  )
}
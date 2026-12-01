import { useCallback, useEffect, useRef, useState } from 'react'
import { clearToken } from '../services/auth'

export const SESSION_EXPIRED_EVENT = 'sms:session-expired'

export default function SessionExpiredModal() {
  const [open, setOpen] = useState(false)
  const [message, setMessage] = useState('Your session expired. Log in again to continue.')
  const dialogRef = useRef(null)

  const returnToLogin = useCallback(() => {
    const next = window.location.pathname + window.location.search
    clearToken()
    window.location.href = `/login?next=${encodeURIComponent(next)}`
  }, [])

  useEffect(() => {
    const onExpired = (event) => {
      setMessage(event.detail?.message || 'Your session expired. Log in again to continue.')
      setOpen(true)
    }
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired)
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired)
  }, [])

  useEffect(() => {
    if (!open) return undefined
    const previous = document.activeElement
    const dialog = dialogRef.current
    const focusable = dialog?.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])') || []
    focusable[0]?.focus()

    const onKeyDown = event => {
      if (event.key === 'Escape') {
        event.preventDefault()
        returnToLogin()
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
  }, [open, returnToLogin])

  if (!open) return null

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="session-expired-title"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 9999,
        display: 'grid',
        placeItems: 'center',
        padding: '20px',
        background: 'rgba(15, 23, 42, 0.85)',
        backdropFilter: 'blur(8px)',
      }}
    >
      <section
        ref={dialogRef}
        style={{
          width: '100%',
          maxWidth: '420px',
          background: 'var(--surface-0, #fff)',
          borderRadius: '14px',
          border: '1px solid var(--border-default, #e2e8f0)',
          padding: '22px',
          boxShadow: 'var(--shadow-xl, 0 25px 60px rgba(15, 23, 42, 0.2))',
        }}
      >
        <h2 id="session-expired-title" style={{ margin: 0, fontSize: '20px', color: 'var(--text-primary, #0f172a)' }}>
          Session expired
        </h2>
        <p style={{ margin: '8px 0 18px', color: 'var(--text-secondary, #475569)', lineHeight: 1.5 }}>
          {message}
        </p>
        <button className="btn btn-primary" type="button" onClick={returnToLogin} style={{ width: '100%' }}>
          Log in again
        </button>
      </section>
    </div>
  )
}

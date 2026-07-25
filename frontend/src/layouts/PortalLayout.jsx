// frontend/src/layouts/PortalLayout.jsx
// Clean rewrite — no merge conflict markers.
// Full multi-child support for parents:
//   • Fetches /portal/me/children on mount
//   • selectedChildId in state (defaults to first child)
//   • Child-switcher drawer with count badge
//   • Active child strip below header for parents with >1 child
//   • Passes context via PortalContext so every page auto-scopes API calls

import { useState, useEffect } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { getAuthUser, clearToken } from '../services/auth'
import { portalAPI } from '../services/api'
import { PortalContext, usePortalContext } from './portalContext'
export { PortalContext, usePortalContext }
import { SCHOOL_NAME } from '../config'

// ── Nav items ──────────────────────────────────────────────────────────────────
const NAV_ITEMS = [
  {
    to: '/portal', end: true, label: 'Home',
    icon: (a) => (
      <svg width="22" height="22" fill="none" stroke="currentColor" strokeWidth={a ? 2.5 : 1.8} viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6" />
      </svg>
    ),
  },
  {
    to: '/portal/homework', label: 'Homework',
    icon: (a) => (
      <svg width="22" height="22" fill="none" stroke="currentColor" strokeWidth={a ? 2.5 : 1.8} viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253" />
      </svg>
    ),
  },
  {
    to: '/portal/results', label: 'Results',
    icon: (a) => (
      <svg width="22" height="22" fill="none" stroke="currentColor" strokeWidth={a ? 2.5 : 1.8} viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" d="M9 17v-2m3 2v-4m3 4v-6m2 10H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
      </svg>
    ),
  },
  {
    to: '/portal/attendance', label: 'Attendance',
    icon: (a) => (
      <svg width="22" height="22" fill="none" stroke="currentColor" strokeWidth={a ? 2.5 : 1.8} viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z" />
      </svg>
    ),
  },
  {
    to: '/portal/fees', label: 'Fees',
    icon: (a) => (
      <svg width="22" height="22" fill="none" stroke="currentColor" strokeWidth={a ? 2.5 : 1.8} viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" d="M17 9V7a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2m2 4h10a2 2 0 002-2v-6a2 2 0 00-2-2H9a2 2 0 00-2 2v6a2 2 0 002 2zm7-5a2 2 0 11-4 0 2 2 0 014 0z" />
      </svg>
    ),
  },
  {
    to: '/portal/profile', label: 'Profile',
    icon: (a) => (
      <svg width="22" height="22" fill="none" stroke="currentColor" strokeWidth={a ? 2.5 : 1.8} viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" d="M5.121 17.804A13.937 13.937 0 0112 16c2.5 0 4.847.655 6.879 1.804M15 10a3 3 0 11-6 0 3 3 0 016 0zm6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
  },
]

// ── Constants ──────────────────────────────────────────────────────────────────
const CHILD_COLORS = ['#0d7377', '#7c3aed', '#d97706', '#dc2626', '#16a34a']

const initials = (name) =>
  (name || 'S').split(' ').map(w => w[0]).join('').slice(0, 2).toUpperCase()

// ── Child Switcher Drawer ──────────────────────────────────────────────────────
function ChildSwitcherDrawer({ open, onClose, childList, selectedChildId, onSelect }) {
  if (!open) return null
  return (
    <>
      <div
        onClick={onClose}
        style={{
          position: 'fixed', inset: 0, zIndex: 50,
          background: 'rgba(15,23,42,0.5)', backdropFilter: 'blur(3px)',
        }}
      />
      <div style={{
        position: 'fixed', bottom: 0, left: '50%',
        transform: 'translateX(-50%)',
        width: '100%', maxWidth: '480px',
        background: 'white',
        borderRadius: '20px 20px 0 0',
        zIndex: 51,
        padding: `0 0 calc(env(safe-area-inset-bottom, 0px) + 20px)`,
        boxShadow: '0 -8px 40px rgba(0,0,0,0.15)',
        animation: 'slideUpDrawer 0.25s ease-out',
      }}>
        <style>{`
          @keyframes slideUpDrawer {
            from { transform: translateX(-50%) translateY(100%); }
            to   { transform: translateX(-50%) translateY(0); }
          }
        `}</style>

        {/* Handle */}
        <div style={{ display: 'flex', justifyContent: 'center', padding: '12px 0 4px' }}>
          <div style={{ width: 36, height: 4, background: '#e2e8f0', borderRadius: 2 }} />
        </div>

        {/* Header */}
        <div style={{ padding: '6px 20px 14px', borderBottom: '1px solid #f0f7f7' }}>
          <div style={{ fontSize: 17, fontWeight: 900, color: '#0f172a', letterSpacing: '-0.02em' }}>
            Switch Student
          </div>
          <div style={{ fontSize: 12, color: '#64748b', fontWeight: 600, marginTop: 3, display: 'flex', alignItems: 'center', gap: 6 }}>
            <svg width="13" height="13" fill="none" stroke="#0d7377" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <span style={{ color: '#0d7377', fontWeight: 700 }}>{childList.length} student{childList.length !== 1 ? 's' : ''}</span>
            &nbsp;linked to your account
          </div>
        </div>

        {/* Child list */}
        <div style={{ padding: '10px 16px', display: 'flex', flexDirection: 'column', gap: 8 }}>
          {childList.map((child, i) => {
            const color    = CHILD_COLORS[i % CHILD_COLORS.length]
            const isActive = child.id === selectedChildId
            return (
              <button
                key={child.id}
                onClick={() => { onSelect(child.id); onClose() }}
                style={{
                  display: 'flex', alignItems: 'center', gap: 12,
                  padding: '13px 14px', borderRadius: 14,
                  border: `2px solid ${isActive ? color : '#f1f5f9'}`,
                  background: isActive ? `${color}0e` : '#fafafa',
                  cursor: 'pointer', textAlign: 'left',
                  fontFamily: 'Nunito, sans-serif',
                  transition: 'all 0.15s', touchAction: 'manipulation',
                }}
              >
                {/* Avatar */}
                <div style={{
                  width: 46, height: 46, borderRadius: 12,
                  background: `linear-gradient(135deg, ${color}, ${color}bb)`,
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  fontSize: 16, fontWeight: 900, color: 'white', flexShrink: 0,
                  boxShadow: `0 3px 10px ${color}44`,
                }}>
                  {initials(child.name_en)}
                </div>
                {/* Info */}
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{
                    fontSize: 14, fontWeight: 800,
                    color: isActive ? color : '#0f172a',
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                  }}>
                    {child.name_en}
                  </div>
                  <div style={{ fontSize: 11.5, color: '#64748b', fontWeight: 600, marginTop: 2 }}>
                    {child.class_label || 'Class not assigned'} · Roll {child.roll_number || '—'} · {child.academic_year_label || 'Current year'}
                  </div>
                  <div style={{ marginTop: 4 }}>
                    <span style={{
                      fontSize: 10, fontWeight: 700, padding: '2px 7px', borderRadius: 20,
                      background: child.status === 'Active' ? '#dcfce7' : '#f1f5f9',
                      color:      child.status === 'Active' ? '#15803d' : '#64748b',
                    }}>
                      {child.status || 'Active'}
                    </span>
                  </div>
                </div>
                {/* Active check */}
                {isActive && (
                  <div style={{
                    width: 24, height: 24, borderRadius: '50%',
                    background: color, display: 'flex', alignItems: 'center',
                    justifyContent: 'center', flexShrink: 0,
                  }}>
                    <svg width="12" height="12" fill="none" stroke="white" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={3} d="M5 13l4 4L19 7" />
                    </svg>
                  </div>
                )}
              </button>
            )
          })}
        </div>
      </div>
    </>
  )
}

// ── Main layout ────────────────────────────────────────────────────────────────
export default function PortalLayout() {
  const navigate = useNavigate()
  const authUser = getAuthUser()
  const isParent = authUser?.role === 'parent'

  const [profile,         setProfile]         = useState(null)
  const [children,        setChildren]        = useState([])
  const [selectedChildId, setSelectedChildId] = useState(null)
  const [drawerOpen,      setDrawerOpen]      = useState(false)
  const [childrenLoading, setChildrenLoading] = useState(isParent)

  // ── Load children (parent) or own profile (student) ───────────────────────
  useEffect(() => {
    if (isParent) {
      portalAPI.getChildren()
        .then(r => {
          const kids = r.data || []
          setChildren(kids)
          if (kids.length > 0) setSelectedChildId(kids[0].id)
          setChildrenLoading(false)
        })
        .catch(() => setChildrenLoading(false))
    } else {
      portalAPI.getProfile()
        .then(r => setProfile(r.data))
        .catch(() => {})
    }
  }, [isParent])

  // ── Reload profile when selected child changes (parent) ───────────────────
  useEffect(() => {
    if (!isParent || !selectedChildId) return
    portalAPI.getChildProfile(selectedChildId)
      .then(r => setProfile(r.data))
      .catch(() => {})
  }, [isParent, selectedChildId])

  const handleLogout = () => { clearToken(); navigate('/login') }

  // Header display values
  const displayName = profile?.name_en
    || (isParent && childrenLoading ? 'Loading…' : null)
    || authUser?.name
    || (isParent ? 'Parent Portal' : 'Student')

  const displaySub = profile
    ? `${profile.class_label || 'Class not assigned'} · Roll ${profile.roll_number || '—'}${profile.academic_year_label ? ` · ${profile.academic_year_label}` : ''}`
    : isParent
      ? childrenLoading
        ? 'Loading linked students…'
        : `${children.length} student${children.length !== 1 ? 's' : ''} linked`
      : SCHOOL_NAME

  // Context value passed to all portal pages
  const ctxValue = {
    role:               authUser?.role || 'student',
    profile,
    children,
    selectedChildId:    isParent ? selectedChildId : null,
    setSelectedChildId: isParent ? (id) => setSelectedChildId(id) : () => {},
  }

  return (
    <PortalContext.Provider value={ctxValue}>
      <style>{`
        .portal-root  {
          font-family:var(--font-sans);
          background:
            radial-gradient(circle at top left, rgba(15,118,110,0.12), transparent 24rem),
            linear-gradient(180deg, #f8fafc 0%, #eef3f8 100%);
          min-height:100vh;
          display:flex;
          justify-content:center;
          align-items:stretch;
        }
        .portal-shell {
          width:100%;
          max-width:640px;
          min-height:100vh;
          display:flex;
          flex-direction:column;
          background:transparent;
        }
        .portal-sidebar { display:none; }
        .portal-sidebar-header {
          padding: 24px 22px 16px;
          border-bottom: 1px solid #ecf2f8;
        }
        .portal-sidebar-brand {
          display: flex;
          align-items: center;
          gap: 12px;
          min-width: 0;
        }
        .portal-sidebar-logo {
          width: 40px;
          height: 40px;
          border-radius: 12px;
          display: flex;
          align-items: center;
          justify-content: center;
          color: white;
          background: linear-gradient(135deg,#0d7377,#0f766e);
          box-shadow: 0 8px 24px rgba(13,115,119,0.34);
          flex-shrink: 0;
        }
        .portal-sidebar-title {
          font-size: 14px;
          font-weight: 900;
          color: #0f172a;
          letter-spacing: -0.02em;
          line-height: 1.15;
        }
        .portal-sidebar-sub {
          font-size: 11px;
          color: #64748b;
          font-weight: 600;
          margin-top: 2px;
        }
        .portal-sidebar-nav {
          display: flex;
          flex-direction: column;
          gap: 6px;
          padding: 14px 12px;
        }
        .portal-sidebar-nav-item {
          display: flex;
          align-items: center;
          gap: 11px;
          min-height: 46px;
          border-radius: 12px;
          padding: 0 12px;
          text-decoration: none;
          font-size: 13px;
          font-weight: 800;
          border: 1px solid transparent;
          transition: all 0.16s;
        }
        .portal-sidebar-nav-active {
          color: #0f766e;
          background: #e6f4f2;
          border-color: #bde4df;
          box-shadow: inset 0 0 0 1px rgba(13,115,119,0.08);
        }
        .portal-sidebar-nav-inactive {
          color: #64748b;
          background: transparent;
        }
        .portal-sidebar-nav-inactive:hover {
          color: #0f172a;
          background: #f8fafc;
          border-color: #e2e8f0;
        }
        .portal-sidebar-footer {
          margin-top: auto;
          padding: 14px 16px 18px;
          border-top: 1px solid #ecf2f8;
          font-size: 11px;
          color: #64748b;
          line-height: 1.5;
          font-weight: 600;
        }

        .portal-header {
          background:
            linear-gradient(135deg, rgba(15,23,42,0.98), rgba(15,118,110,0.94)),
            radial-gradient(circle at top right, rgba(96,165,250,0.28), transparent 15rem);
          padding: 14px 16px 12px;
          display: flex; align-items: center;
          justify-content: space-between;
          position: sticky; top: 0; z-index: 20;
          box-shadow: 0 12px 32px rgba(15,23,42,0.18);
          gap: 10px;
        }

        .portal-logo {
          width:38px; height:38px; background:rgba(255,255,255,0.16);
          border:1px solid rgba(255,255,255,0.18);
          border-radius:12px; display:flex; align-items:center;
          justify-content:center; backdrop-filter:blur(8px); flex-shrink:0;
        }
        .portal-header-text { min-width:0; flex:1; }
        .portal-header-text h1 {
          font-size:15px; font-weight:850; color:white;
          line-height:1.2; letter-spacing:-0.02em;
          overflow:hidden; text-overflow:ellipsis; white-space:nowrap;
        }
        .portal-header-text p {
          font-size:11px; color:rgba(255,255,255,0.75); font-weight:600;
          margin-top:1px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;
        }

        .portal-icon-btn {
          width:36px; height:36px; display:flex; align-items:center;
          justify-content:center; background:rgba(255,255,255,0.15);
          border:1px solid rgba(255,255,255,0.12); border-radius:11px; cursor:pointer; color:white;
          transition:background 0.15s; touch-action:manipulation; flex-shrink:0;
        }
        .portal-icon-btn:hover { background:rgba(255,255,255,0.25); }

        .portal-main {
          flex:1; overflow-y:auto; padding:18px 16px calc(104px + env(safe-area-inset-bottom, 0px));
          -webkit-overflow-scrolling:touch;
        }

        .portal-bottom-nav {
          position:fixed; bottom:0; left:50%; transform:translateX(-50%);
          width:100%; max-width:520px; background:rgba(255,255,255,0.96);
          border-top:1px solid rgba(203,213,225,0.8); display:flex; z-index:30;
          box-shadow:0 -12px 34px rgba(15,23,42,0.12);
          backdrop-filter:blur(16px);
          padding-bottom:env(safe-area-inset-bottom, 0px);
        }
        .portal-nav-item {
          flex:1; display:flex; flex-direction:column; align-items:center;
          justify-content:center; padding:7px 4px 5px; text-decoration:none;
          border:none; background:transparent; cursor:pointer;
          transition:all 0.15s; gap:2px; touch-action:manipulation;
          -webkit-tap-highlight-color:transparent; min-height:54px;
        }
        .portal-nav-item span {
          font-size:9.5px; font-weight:700;
          font-family:var(--font-sans); letter-spacing:0.01em;
        }
        .portal-nav-active   { color:#0f766e; }
        .portal-nav-inactive { color:#94a3b8; }

        .portal-active-strip {
          background:rgba(255,255,255,0.92); border-bottom:1px solid rgba(203,213,225,0.72);
          padding:8px 16px; display:flex; align-items:center;
          justify-content:space-between; cursor:pointer;
          border:none; width:100%; font-family:var(--font-sans);
          touch-action:manipulation;
        }

        /* Portal pages use intentionally varied backgrounds (hero gradients,
           warning/info banners, the blue payment-breakdown panel, etc.).
           Earlier this rule matched any element whose inline style contained
           "background: white"/"#fff", which clobbered those backgrounds with a
           uniform box-shadow/border-radius and produced mismatched, overlapping
           card styling. We now scope styling to the explicit .card class only. */
        .portal-main .card {
          border-radius: 16px;
          box-shadow: var(--shadow-card);
        }

        @media (min-width:521px) {
          .portal-shell { box-shadow:0 0 44px rgba(15,23,42,0.12); }
        }
        @media (min-width:900px) {
          .portal-root { padding: 18px; }
          .portal-shell {
            max-width: 1340px;
            min-height: calc(100vh - 36px);
            border-radius: 28px;
            overflow: hidden;
            background: rgba(255,255,255,0.72);
            border: 1px solid rgba(203,213,225,0.72);
            display: grid;
            grid-template-columns: 282px minmax(0, 1fr);
            grid-template-rows: auto auto minmax(0, 1fr);
            grid-template-areas:
              "sidebar header"
              "sidebar strip"
              "sidebar main";
            box-shadow:
              0 28px 60px rgba(15,23,42,0.12),
              0 6px 22px rgba(15,23,42,0.07);
          }
          .portal-sidebar {
            grid-area: sidebar;
            display: flex;
            flex-direction: column;
            border-right: 1px solid #e2e8f0;
            background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
            min-height: 100%;
          }
          .portal-header {
            grid-area: header;
            top: 0;
            padding: 18px 24px 14px;
            gap: 14px;
            border-bottom: 1px solid rgba(255,255,255,0.2);
          }
          .portal-logo { width: 42px; height: 42px; border-radius: 13px; }
          .portal-header-text h1 { font-size: 18px; }
          .portal-header-text p { font-size: 12px; margin-top: 2px; }
          .portal-icon-btn { width: 38px; height: 38px; border-radius: 12px; }
          .portal-active-strip {
            grid-area: strip;
            padding: 10px 24px;
            border-bottom: 1px solid rgba(203,213,225,0.64);
          }
          .portal-main {
            grid-area: main;
            padding: 24px 26px 30px;
          }
          .portal-main > * {
            max-width: 980px;
          }
          .portal-bottom-nav {
            display: none;
          }
        }
      `}</style>

      <div className="portal-root">
        <div className="portal-shell">
          <aside className="portal-sidebar">
            <div className="portal-sidebar-header">
              <div className="portal-sidebar-brand">
                <div className="portal-sidebar-logo">
                  <svg width="18" height="18" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5}
                      d="M12 14l9-5-9-5-9 5 9 5z" />
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5}
                      d="M12 14l6.16-3.422a12.083 12.083 0 01.665 6.479A11.952 11.952 0 0012 20.055a11.952 11.952 0 00-6.824-2.998 12.078 12.078 0 01.665-6.479L12 14z" />
                  </svg>
                </div>
                <div style={{ minWidth: 0 }}>
                  <div className="portal-sidebar-title">Student & Parent Portal</div>
                  <div className="portal-sidebar-sub">{SCHOOL_NAME}</div>
                </div>
              </div>
            </div>
            <nav className="portal-sidebar-nav">
              {NAV_ITEMS.map(item => (
                <NavLink
                  key={`side-${item.to}`}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `portal-sidebar-nav-item ${isActive ? 'portal-sidebar-nav-active' : 'portal-sidebar-nav-inactive'}`
                  }
                >
                  {({ isActive }) => (
                    <>
                      {item.icon(isActive)}
                      <span>{item.label}</span>
                    </>
                  )}
                </NavLink>
              ))}
            </nav>
            <div className="portal-sidebar-footer">
              {profile?.academic_year_label ? `Current view: ${profile.academic_year_label}` : 'Optimized for mobile, tablet, and desktop workflows.'}
            </div>
          </aside>

          {/* ── Header ── */}
          <header className="portal-header">
            {/* Logo */}
            <div className="portal-logo">
              <svg width="18" height="18" fill="none" stroke="white" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5}
                  d="M12 14l9-5-9-5-9 5 9 5z" />
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5}
                  d="M12 14l6.16-3.422a12.083 12.083 0 01.665 6.479A11.952 11.952 0 0012 20.055a11.952 11.952 0 00-6.824-2.998 12.078 12.078 0 01.665-6.479L12 14z" />
              </svg>
            </div>

            {/* Title */}
            <div className="portal-header-text">
              <h1>{displayName}</h1>
              <p>{displaySub}</p>
            </div>

            {/* Action buttons */}
            <div style={{ display: 'flex', gap: 6, flexShrink: 0 }}>
              {/* Switch student — parent only */}
              {isParent && children.length > 0 && (
                <button
                  className="portal-icon-btn"
                  onClick={() => setDrawerOpen(true)}
                  aria-label={`Switch student - ${children.length} linked`}
                  title={`Switch student (${children.length} linked)`}
                  style={{ position: 'relative' }}
                >
                  <svg width="17" height="17" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                      d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z" />
                  </svg>
                  {/* Count badge */}
                  <span style={{
                    position: 'absolute', top: -4, right: -4,
                    width: 16, height: 16, background: '#f59e0b',
                    borderRadius: '50%', fontSize: 9, fontWeight: 900,
                    color: 'white', display: 'flex', alignItems: 'center',
                    justifyContent: 'center', border: '2px solid #0d7377',
                  }}>
                    {children.length}
                  </span>
                </button>
              )}
              {/* Logout */}
              <button className="portal-icon-btn" onClick={handleLogout} title="Logout" aria-label="Log out of portal">
                <svg width="16" height="16" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                    d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1" />
                </svg>
              </button>
            </div>
          </header>

          {/* ── Active child strip (parent with >1 child) ── */}
          {isParent && children.length > 1 && profile && (
            <button className="portal-active-strip" onClick={() => setDrawerOpen(true)} aria-label={`Switch student. Current student ${profile.name_en}`}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                {/* Avatar chips */}
                <div style={{ display: 'flex' }}>
                  {children.slice(0, 4).map((c, i) => {
                    const color  = CHILD_COLORS[i % CHILD_COLORS.length]
                    const active = c.id === selectedChildId
                    return (
                      <div key={c.id} title={c.name_en} style={{
                        width: 24, height: 24, borderRadius: 7,
                        background: active ? color : '#e2e8f0',
                        color: active ? 'white' : '#94a3b8',
                        fontSize: 9, fontWeight: 900,
                        display: 'flex', alignItems: 'center', justifyContent: 'center',
                        border: `2px solid ${active ? color : '#f8fafc'}`,
                        marginRight: 3,
                      }}>
                        {initials(c.name_en)}
                      </div>
                    )
                  })}
                </div>
                <span style={{ fontSize: 12, fontWeight: 800, color: '#0f172a' }}>
                  {profile.name_en}
                </span>
                <span style={{ fontSize: 11, color: '#94a3b8', fontWeight: 600 }}>
                  · tap to switch
                </span>
              </div>
              <svg width="14" height="14" fill="none" stroke="#94a3b8" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
              </svg>
            </button>
          )}

          {/* ── Main content ── */}
          <main className="portal-main">
            <Outlet context={ctxValue} />
          </main>

          {/* ── Bottom nav ── */}
          <nav className="portal-bottom-nav">
            {NAV_ITEMS.map(item => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `portal-nav-item ${isActive ? 'portal-nav-active' : 'portal-nav-inactive'}`
                }
              >
                {({ isActive }) => (
                  <>
                    {item.icon(isActive)}
                    <span>{item.label}</span>
                  </>
                )}
              </NavLink>
            ))}
          </nav>
        </div>
      </div>

      {/* Child-switcher drawer */}
      <ChildSwitcherDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        childList={children}
        selectedChildId={selectedChildId}
        onSelect={(id) => setSelectedChildId(id)}
      />
    </PortalContext.Provider>
  )
}

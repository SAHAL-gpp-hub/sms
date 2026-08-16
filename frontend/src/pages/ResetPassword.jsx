import { useState, useEffect } from 'react'
import { Link, useSearchParams, useNavigate } from 'react-router-dom'
import logo from '../assets/logo.svg'
import classroomBg from '../assets/classroom_green_bg.png'
import { authAPI, extractError } from '../services/api'
import { SCHOOL_NAME } from '../config'

// ── SVG Icons ──────────────────────────────────────────────────────────────────
const LockSVG = () => (
  <svg width="17" height="17" viewBox="0 0 34 34" fill="none">
    <rect x="5" y="15" width="24" height="16" rx="3" stroke="currentColor" strokeWidth="1.8"/>
    <path d="M10 15 L10 10 C10 6.134 13.134 3 17 3 C20.866 3 24 6.134 24 10 L24 15" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"/>
    <circle cx="17" cy="23" r="2.5" fill="currentColor" opacity="0.7"/>
    <path d="M17 25.5 L17 28" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"/>
  </svg>
)
const EyeSVG = ({ open }) => open ? (
  <svg width="17" height="17" viewBox="0 0 34 34" fill="none">
    <path d="M3 17 C3 17 8 7 17 7 C26 7 31 17 31 17 C31 17 26 27 17 27 C8 27 3 17 3 17Z" stroke="currentColor" strokeWidth="1.8"/>
    <circle cx="17" cy="17" r="4" stroke="currentColor" strokeWidth="1.8"/>
    <path d="M5 5 L29 29" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"/>
  </svg>
) : (
  <svg width="17" height="17" viewBox="0 0 34 34" fill="none">
    <path d="M3 17 C3 17 8 7 17 7 C26 7 31 17 31 17 C31 17 26 27 17 27 C8 27 3 17 3 17Z" stroke="currentColor" strokeWidth="1.8"/>
    <circle cx="17" cy="17" r="4" stroke="currentColor" strokeWidth="1.8"/>
  </svg>
)
const ShieldSVG = () => (
  <svg width="15" height="15" viewBox="0 0 30 30" fill="none">
    <path d="M15 2 L26 6.5 L26 15 C26 20.5 21.5 25.5 15 28 C8.5 25.5 4 20.5 4 15 L4 6.5 Z" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round"/>
    <path d="M10 15 L13 18 L20 11" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
  </svg>
)
const ArrowSVG = () => (
  <svg width="15" height="15" viewBox="0 0 30 30" fill="none">
    <path d="M6 15 L24 15" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/>
    <path d="M17 8 L24 15 L17 22" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
  </svg>
)
const SpinnerSVG = () => (
  <svg width="18" height="18" viewBox="0 0 36 36" fill="none" style={{ animation: 'spin 0.75s linear infinite', flexShrink: 0 }}>
    <circle cx="18" cy="18" r="14" stroke="rgba(255,255,255,0.25)" strokeWidth="3"/>
    <path d="M18 4 A14 14 0 0 1 32 18" stroke="white" strokeWidth="3" strokeLinecap="round"/>
  </svg>
)
const VisionSVG = () => (
  <svg width="24" height="24" viewBox="0 0 36 36" fill="none">
    <path d="M2 18 C2 18 7 8 18 8 C29 8 34 18 34 18 C34 18 29 28 18 28 C7 28 2 18 2 18Z" stroke="currentColor" strokeWidth="2"/>
    <circle cx="18" cy="18" r="5" stroke="currentColor" strokeWidth="2"/>
    <circle cx="18" cy="18" r="2" fill="currentColor"/>
  </svg>
)
const MissionSVG = () => (
  <svg width="24" height="24" viewBox="0 0 36 36" fill="none">
    <circle cx="18" cy="18" r="14" stroke="currentColor" strokeWidth="2"/>
    <circle cx="18" cy="18" r="7" stroke="currentColor" strokeWidth="1.5"/>
    <circle cx="18" cy="18" r="3" fill="currentColor"/>
    <path d="M18 4 L18 8M32 18 L28 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/>
  </svg>
)

const DotsGrid = () => (
  <svg className="dots-grid" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <pattern id="dotPattern" x="0" y="0" width="24" height="24" patternUnits="userSpaceOnUse">
        <circle fill="rgba(255,255,255,0.06)" cx="2" cy="2" r="1.5"></circle>
      </pattern>
    </defs>
    <rect x="0" y="0" width="100%" height="100%" fill="url(#dotPattern)"></rect>
  </svg>
)

export default function ResetPassword() {
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token')
  const navigate = useNavigate()

  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [success, setSuccess] = useState(false)

  useEffect(() => {
    if (!token) {
      setError("Invalid or missing reset token.")
    }
  }, [token])

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!token) return
    
    if (password.length < 8) {
      setError("Password must be at least 8 characters.")
      return
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.")
      return
    }

    setError(null)
    setLoading(true)

    try {
      await authAPI.resetPassword(token, password)
      setSuccess(true)
      setTimeout(() => navigate('/login'), 3000)
    } catch (err) {
      setError(extractError(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <>
      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=Playfair+Display:ital,wght@0,700;0,800;1,700&family=DM+Sans:opsz,wght@9..40,300;9..40,400;9..40,500;9..40,600;9..40,700&display=swap');
        *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

        @keyframes spin    { to { transform: rotate(360deg); } }
        @keyframes fadeUp  { from { opacity:0; transform:translateY(20px); } to { opacity:1; transform:translateY(0); } }
        @keyframes bgExpand{ 0% { transform:scale(1); } 100% { transform:scale(1.15); } }
        @keyframes errShake{
          0%,100%{transform:translateX(0);}
          20%,60%{transform:translateX(-5px);}
          40%,80%{transform:translateX(5px);}
        }

        /* ── Root ── */
        .lr {
          min-height: 100vh;
          display: flex;
          font-family: 'DM Sans', system-ui, sans-serif;
          background: #f0f2f0;
          position: relative;
          overflow: hidden;
        }

        /* ────────────────────────────────────────────────────────────────────
           LEFT PANEL
           Width = exactly 48%. The curved edge is created by clip-path.
           clip-path path() draws the S-curve on the right side of the panel.
           The path goes: top-left corner → along the S-curve right edge →
           bottom-right corner → bottom-left corner → close.
           
           The S-curve control points (in % of element width/height):
             Start : (100%, 0%)        — top right
             CP1   : (97%,  30%)       — pulls slightly left near top
             CP2   : (93%,  50%)       — inflection, furthest left at midpoint  
             CP3   : (97%,  70%)       — pulls back right
             End   : (100%, 100%)      — bottom right
           
           We use clip-path with polygon approximation for broad support,
           then a real SVG overlay for the golden line.
        ─────────────────────────────────────────────────────────────────── */
        .lr-left {
          width: 48%;
          min-height: 100vh;
          position: relative;
          display: flex;
          flex-direction: column;
          padding: 48px 52px 120px;
          flex-shrink: 0;
          overflow: hidden;
          z-index: 2;
          /* 
           * clip-path: S-curve on the right edge.
           * Points trace: left edge top → curve right edge → left edge bottom
           * The curve uses polygon with many steps to approximate the bezier.
           * For the real bezier we use the SVG overlay below.
           */
          clip-path: polygon(
            0% 0%,
            /* S-curve right edge — 20 steps approximating the bezier */
            98.5% 0%,
            98.2% 5%,
            97.8% 10%,
            97.2% 15%,
            96.5% 20%,
            95.7% 25%,
            95.0% 30%,
            94.5% 35%,
            94.2% 40%,
            94.0% 45%,
            94.2% 50%,
            94.5% 55%,
            95.2% 60%,
            96.0% 65%,
            96.8% 70%,
            97.5% 75%,
            98.0% 80%,
            98.4% 85%,
            98.6% 90%,
            98.8% 95%,
            99.0% 100%,
            0% 100%
          );
        }

        .lr-left-bg {
          position: absolute; inset: -10%;
          background-size: cover; background-position: center 25%;
          z-index: 0;
          animation: bgExpand 25s infinite alternate linear;
        }
        .lr-left-overlay {
          position: absolute; inset: 0;
          background: linear-gradient(155deg,
            rgba(5,35,20,0.85) 0%,
            rgba(8,45,25,0.78) 45%,
            rgba(5,35,20,0.88) 100%
          );
          z-index: 1;
        }
        .dots-grid {
          position: absolute; bottom: 80px; left: 40px;
          width: 140px; z-index: 3; pointer-events: none;
        }
        .lr-left-content {
          position: relative; z-index: 5;
          display: flex; flex-direction: column; height: 100%;
        }

        /* ────────────────────────────────────────────────────────────────────
           GOLDEN CURVE SVG OVERLAY
           Position: fixed over the full .lr container.
           Draws the EXACT same S-curve as the clip-path, as a golden stroke.
           This sits above both panels (z-index 20).
        ─────────────────────────────────────────────────────────────────── */
        .lr-curve-overlay {
          position: absolute;
          top: 0; left: 0;
          width: 100%; height: 100%;
          z-index: 20;
          pointer-events: none;
          overflow: visible;
        }

        /* ── Right panel ── */
        .lr-right {
          flex: 1;
          display: flex; align-items: center; justify-content: center;
          padding: 48px 52px;
          position: relative;
          background: #f0f2f0;
          z-index: 1;
        }

        /* ── Form card ── */
        .lr-form-card {
          width: 100%; max-width: 480px;
          position: relative; z-index: 10;
          background: #fff;
          padding: 44px 44px 36px;
          border-radius: 28px;
          box-shadow:
            0 4px 12px rgba(14,62,38,0.04),
            0 12px 32px rgba(14,62,38,0.08),
            0 48px 80px rgba(14,62,38,0.12);
          border: 1px solid rgba(14,62,38,0.06);
          animation: fadeUp .6s ease-out .2s both;
        }

        /* Brand */
        .lr-brand { display:flex; align-items:center; gap:22px; margin-bottom:40px; animation:fadeUp .6s ease-out .1s both; }
        .lr-logo { width:110px; height:110px; object-fit:contain; border-radius:50%; background:#fff; padding:4px; box-shadow:0 6px 24px rgba(0,0,0,0.35),0 0 0 3px rgba(234,179,8,0.5); flex-shrink:0; }
        .lr-brand-text { display:flex; flex-direction:column; }
        .lr-brand-name { font-family:'Playfair Display',Georgia,serif; font-size:38px; font-weight:700; color:#fff; line-height:1.05; letter-spacing:-.02em; }
        .lr-brand-loc { font-size:13.5px; font-weight:700; color:rgba(255,255,255,0.68); letter-spacing:.14em; text-transform:uppercase; margin-top:7px; }
        .lr-brand-trust { font-size:10.5px; font-weight:500; color:rgba(255,255,255,0.42); letter-spacing:.07em; text-transform:uppercase; margin-top:3px; }

        /* Eyebrow */
        .lr-eyebrow { display:flex; align-items:center; gap:10px; font-size:11px; font-weight:800; letter-spacing:.18em; text-transform:uppercase; color:#eab308; margin-bottom:16px; animation:fadeUp .6s ease-out .2s both; }
        .lr-eyebrow-icon { width:28px; height:28px; border-radius:8px; background:rgba(234,179,8,0.15); border:1px solid rgba(234,179,8,0.3); display:flex; align-items:center; justify-content:center; flex-shrink:0; color:#eab308; }

        /* Hero */
        .lr-h1 { font-family:'Playfair Display',Georgia,serif; font-size:clamp(34px,3.8vw,52px); font-weight:800; color:#fff; line-height:1.06; letter-spacing:-.03em; margin-bottom:36px; animation:fadeUp .65s ease-out .25s both; }
        .lr-h1 em { font-style:italic; color:#eab308; }

        /* VM card */
        .lr-vm { background:rgba(255,255,255,0.055); backdrop-filter:blur(18px); border:1px solid rgba(255,255,255,0.11); border-radius:20px; padding:28px 30px; display:flex; flex-direction:column; animation:fadeUp .7s ease-out .35s both; flex:1; }
        .lr-vm-divider { height:1px; background:rgba(255,255,255,0.09); margin:22px 0; }
        .lr-vm-row { display:flex; gap:18px; align-items:flex-start; }
        .lr-vm-icon-wrap { width:52px; height:52px; border-radius:50%; flex-shrink:0; background:rgba(234,179,8,0.12); border:1.5px solid rgba(234,179,8,0.28); display:flex; align-items:center; justify-content:center; color:#eab308; }
        .lr-vm-label { font-size:11.5px; font-weight:800; text-transform:uppercase; letter-spacing:.13em; color:#eab308; margin-bottom:9px; }
        .lr-vm-text { font-size:14.5px; line-height:1.68; color:rgba(255,255,255,0.76); }
        .lr-vm-text + .lr-vm-text { margin-top:7px; }

        /* Form header */
        .lr-form-eyebrow { font-size:11px; font-weight:800; letter-spacing:.16em; text-transform:uppercase; color:#0e3e26; margin-bottom:8px; }
        .lr-form-title { font-family:'Playfair Display',Georgia,serif; font-size:36px; font-weight:700; color:#0c1f15; letter-spacing:-.025em; line-height:1.1; margin-bottom:10px; }
        .lr-title-accent { display:block; width:36px; height:3px; background:#eab308; border-radius:2px; margin-bottom:10px; }
        .lr-form-sub { font-size:14px; color:#8a92a0; line-height:1.5; margin-bottom:28px; font-weight:400; }

        /* Error */
        .lr-error { display:flex; align-items:flex-start; gap:10px; background:#fff5f5; border:1px solid #fecaca; border-radius:12px; padding:12px 14px; margin-bottom:20px; font-size:13.5px; color:#b91c1c; font-weight:500; animation:errShake .4s ease-out; }

        /* Tabs */
        .lr-tabs-label { font-size:12px; font-weight:700; color:#374151; margin-bottom:10px; display:block; }
        .lr-tabs { display:grid; grid-template-columns:repeat(4,1fr); gap:8px; margin-bottom:26px; }
        .lr-tab { display:flex; flex-direction:row; align-items:center; justify-content:center; gap:7px; padding:10px 6px; font-size:12.5px; font-weight:600; color:#9ca3af; background:#f3f4f6; border:1.5px solid #e9eaec; border-radius:10px; cursor:pointer; transition:all .18s ease; white-space:nowrap; }
        .lr-tab:hover:not(.lr-tab--active) { color:#374151; background:#edf0ed; border-color:#d1d5db; }
        .lr-tab--active { background:var(--tab-bg); border-color:var(--tab-border); color:var(--tab-color); box-shadow:0 2px 8px rgba(0,0,0,0.08); }

        /* Fields */
        .lr-fields { display:flex; flex-direction:column; gap:18px; margin-bottom:10px; }
        .lr-field-label { display:block; font-size:12.5px; font-weight:700; color:#374151; margin-bottom:8px; }
        .lr-field-wrap { position:relative; }
        .lr-input { width:100%; padding:13px 16px 13px 46px; font-family:'DM Sans',sans-serif; font-size:14.5px; color:#0c1f15; background:#fafbfa; border:1.5px solid #e5e7eb; border-radius:12px; outline:none; transition:border-color .2s,box-shadow .2s,background .2s; -webkit-appearance:none; }
        .lr-input:hover { border-color:#c5cdd6; }
        .lr-input:focus { border-color:#0e3e26; box-shadow:0 0 0 3px rgba(14,62,38,0.09); background:#fff; }
        .lr-input::placeholder { color:#b8bfc8; }
        .lr-field-icon { position:absolute; left:15px; top:50%; transform:translateY(-50%); color:#c0c8d4; pointer-events:none; display:flex; align-items:center; transition:color .2s; }
        .lr-field-wrap:focus-within .lr-field-icon { color:#0e3e26; }
        .lr-field-action { position:absolute; right:12px; top:50%; transform:translateY(-50%); background:none; border:none; cursor:pointer; color:#b0b8c4; padding:4px; display:flex; align-items:center; transition:color .15s; }
        .lr-field-action:hover { color:#0e3e26; }
        .lr-forgot-password { display:flex; justify-content:flex-end; margin-bottom:24px; margin-top:8px; }
        .lr-forgot-password a { font-size:13px; font-weight:700; color:#0e3e26; text-decoration:none; transition:opacity 0.2s; }
        .lr-forgot-password a:hover { opacity:0.8; text-decoration:underline; }
        .lr-otp-hint { font-size:13px; color:#78839a; line-height:1.5; margin-bottom:10px; }
        .lr-otp-input { text-align:center; font-size:26px; letter-spacing:10px; font-weight:900; padding-left:26px; }

        /* Submit */
        .lr-submit { width:100%; padding:14px; font-family:'DM Sans',sans-serif; font-size:15px; font-weight:700; color:#fff; background:#11452c; border:none; border-radius:12px; cursor:pointer; display:flex; align-items:center; justify-content:center; gap:9px; transition:transform .15s,box-shadow .15s,background .2s; box-shadow:0 4px 16px rgba(14,62,38,0.22); margin-bottom:20px; }
        .lr-submit:hover:not(:disabled) { background:#0b301e; transform:translateY(-1.5px); box-shadow:0 8px 24px rgba(14,62,38,0.32); }
        .lr-submit:active:not(:disabled) { transform:translateY(0); }
        .lr-submit:disabled { opacity:.7; cursor:not-allowed; }

        /* Divider */
        .lr-divider { display:flex; align-items:center; gap:12px; margin-bottom:18px; font-size:12.5px; color:#c8cdd6; font-weight:500; }
        .lr-divider::before,.lr-divider::after { content:''; flex:1; height:1px; background:#e9eaec; }

        /* Secondary */
        .lr-secondary { display:flex; justify-content:space-between; align-items:center; margin-bottom:22px; }
        .lr-sec-link { display:flex; align-items:center; gap:7px; font-size:13px; font-weight:600; color:#0e3e26; text-decoration:none; opacity:.85; transition:opacity .15s; }
        .lr-sec-link:hover { opacity:1; }
        .lr-sec-link-amber { display:flex; align-items:center; gap:7px; font-size:13px; font-weight:600; color:#10b981; text-decoration:none; opacity:.85; transition:opacity .15s; }
        .lr-sec-link-amber:hover { opacity:1; }
        .lr-badge { display:flex; align-items:center; justify-content:center; gap:7px; font-size:12px; color:#a0adb8; font-weight:500; }
        .lr-badge svg { color:#10b981; }

        /* Responsive */
        @media (max-width: 1024px) {
          .lr-left { width:44%; padding:40px 40px 100px; }
          .lr-right { padding:40px 36px; }
          .lr-form-card { padding:38px 36px 32px; }
        }
        @media (max-width: 768px) {
          .lr { flex-direction: column; overflow-y: auto; }
          .dots-grid { display: none; }
          /* Compact banner — logo + name side by side, no wasted height */
          .lr-left {
            width: 100%;
            min-height: unset;
            padding: 24px 20px 28px;
            clip-path: none;
          }
          .lr-brand { gap: 14px; margin-bottom: 16px; }
          .lr-logo  { width: 90px; height: 90px; }
          .lr-brand-name { font-size: 22px; }
          .lr-h1 { font-size: 22px; margin-bottom: 0; }

          /* Hide the vision/mission card — not useful on mobile login */
          .lr-vm { display: none; }

          .lr-right { padding: 20px 16px 36px; }
          .lr-form-card { max-width: 100%; padding: 24px 20px 20px; border-radius: 20px; }

          /* 2×2 grid instead of 4-col row */
          .lr-tabs { grid-template-columns: repeat(2, 1fr); gap: 6px; }
          .lr-tab  { padding: 11px 6px; font-size: 13px; }

          /* Stack activate + setup links vertically */
          .lr-secondary { flex-direction: column; align-items: flex-start; gap: 12px; }

          .lr-curve-overlay { display: none; }
        }
        @media (prefers-reduced-motion: reduce) {
          .lr-brand,.lr-eyebrow,.lr-h1,.lr-vm,.lr-form-card { animation:none !important; opacity:1 !important; }
          .lr-left-bg { animation:none !important; }
        }
      `}
      </style>

      <div className="lr">
        {/* ── Left panel ── */}
        <aside className="lr-left">
          <div className="lr-left-bg" style={{ backgroundImage: `url(${classroomBg})` }} />
          <div className="lr-left-overlay" />
          <DotsGrid />
          <div className="lr-left-content">
            <div className="lr-brand">
              <img src={logo} alt={`${SCHOOL_NAME} Logo`} className="lr-logo" />
              <div className="lr-brand-text">
                <span className="lr-brand-name">{SCHOOL_NAME}</span>
                <span className="lr-brand-loc">Chadotar</span>
                <span className="lr-brand-trust">Kohetoor Education &amp; Charitable Trust</span>
              </div>
            </div>
            <div className="lr-eyebrow">
              <div className="lr-eyebrow-icon"><ShieldSVG /></div>
              Management System
            </div>
            <h1 className="lr-h1">Educating <em>minds</em>,<br />shaping futures.</h1>
            <div className="lr-vm">
              <div className="lr-vm-row">
                <div className="lr-vm-icon-wrap"><VisionSVG /></div>
                <div>
                  <div className="lr-vm-label">Our Vision</div>
                  <div className="lr-vm-text">To be a leading institution that empowers every learner with knowledge, character, and confidence to excel academically and contribute meaningfully to society.</div>
                </div>
              </div>
              <div className="lr-vm-divider" />
              <div className="lr-vm-row">
                <div className="lr-vm-icon-wrap"><MissionSVG /></div>
                <div>
                  <div className="lr-vm-label">Our Mission</div>
                  <div className="lr-vm-text">To nurture a generation of lifelong learners grounded in knowledge, integrity, and compassion.</div>
                </div>
              </div>
            </div>
          </div>
        </aside>

        {/* ── Right panel ── */}
        <main className="lr-right">
          <div className="lr-form-card">
            <div className="lr-form-eyebrow">Password Management</div>
            <h2 className="lr-form-title">Reset Password</h2>
            <span className="lr-title-accent" />
            <p className="lr-form-sub">Enter your new password below.</p>

            {error && (
              <div className="lr-error">
                <svg width="20" height="20" viewBox="0 0 20 20" fill="currentColor" style={{flexShrink:0, marginTop:'2px'}}>
                  <path fillRule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.28 7.22a.75.75 0 00-1.06 1.06L8.94 10l-1.72 1.72a.75.75 0 101.06 1.06L10 11.06l1.72 1.72a.75.75 0 101.06-1.06L11.06 10l1.72-1.72a.75.75 0 00-1.06-1.06L10 8.94 8.28 7.22z" clipRule="evenodd"/>
                </svg>
                <div>{error}</div>
              </div>
            )}
            
            {success && (
              <div className="lr-success">
                <svg width="20" height="20" viewBox="0 0 20 20" fill="currentColor" style={{flexShrink:0, marginTop:'2px'}}>
                  <path fillRule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.857-9.809a.75.75 0 00-1.214-.882l-3.483 4.79-1.88-1.88a.75.75 0 10-1.06 1.061l2.5 2.5a.75.75 0 001.137-.089l4-5.5z" clipRule="evenodd"/>
                </svg>
                <div>Password successfully reset! Redirecting to login...</div>
              </div>
            )}

            <form onSubmit={handleSubmit}>
              <div className="lr-fields">
                <div className="lr-field">
                  <label className="lr-field-label" htmlFor="lr-pwd">New Password</label>
                  <div className="lr-field-wrap">
                    <input id="lr-pwd" type={showPassword?'text':'password'} className="lr-input"
                      value={password} onChange={e=>setPassword(e.target.value)}
                      placeholder="At least 8 characters" required disabled={loading}
                      style={{paddingRight:'44px'}} />
                    <span className="lr-field-icon"><LockSVG /></span>
                    <button type="button" className="lr-field-action"
                      onClick={()=>setShowPassword(s=>!s)}
                      aria-label={showPassword?'Hide password':'Show password'}>
                      <EyeSVG open={showPassword} />
                    </button>
                  </div>
                </div>
                
                <div className="lr-field">
                  <label className="lr-field-label" htmlFor="lr-cpwd">Confirm Password</label>
                  <div className="lr-field-wrap">
                    <input id="lr-cpwd" type={showPassword?'text':'password'} className="lr-input"
                      value={confirmPassword} onChange={e=>setConfirmPassword(e.target.value)}
                      placeholder="Type it again" required disabled={loading}
                      style={{paddingRight:'44px'}} />
                    <span className="lr-field-icon"><LockSVG /></span>
                  </div>
                </div>
              </div>

              <button type="submit" className="lr-submit" disabled={loading || success || !token}>
                {loading ? <SpinnerSVG /> : (
                  <>
                    <span>Reset Password</span>
                    <ArrowSVG />
                  </>
                )}
              </button>
            </form>
            
            <div style={{ textAlign: "center", marginTop: "1rem" }}>
              <Link to="/login" style={{ fontSize: "14px", fontWeight: 600, color: "#64748b", textDecoration: "none" }}>← Back to Login</Link>
            </div>
          </div>
        </main>
      </div>
    </>
  )
}

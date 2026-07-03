import { useMemo, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import logo from '../assets/logo.svg'
import classroomBg from '../assets/classroom_green_bg.png'
import { authAPI, extractError } from '../services/api'
import { normalizeAuthUser, setAuthUser, setToken } from '../services/auth'
import { SCHOOL_NAME } from '../config'

const LockIcon = () => (
  <svg width="17" height="17" viewBox="0 0 34 34" fill="none" aria-hidden="true">
    <rect x="5" y="15" width="24" height="16" rx="3" stroke="currentColor" strokeWidth="1.8" />
    <path d="M10 15v-5a7 7 0 0 1 14 0v5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    <circle cx="17" cy="23" r="2.5" fill="currentColor" opacity="0.7" />
  </svg>
)

const ShieldIcon = () => (
  <svg width="15" height="15" viewBox="0 0 30 30" fill="none" aria-hidden="true">
    <path d="M15 2 26 6.5V15c0 5.5-4.5 10.5-11 13C8.5 25.5 4 20.5 4 15V6.5Z" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
    <path d="m10 15 3 3 7-7" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
)

const ArrowIcon = () => (
  <svg width="15" height="15" viewBox="0 0 30 30" fill="none" aria-hidden="true">
    <path d="M6 15h18M17 8l7 7-7 7" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
)

const SpinnerIcon = () => (
  <svg width="18" height="18" viewBox="0 0 36 36" fill="none" style={{ animation: 'cr-spin .75s linear infinite', flexShrink: 0 }} aria-hidden="true">
    <circle cx="18" cy="18" r="14" stroke="rgba(255,255,255,.25)" strokeWidth="3" />
    <path d="M18 4a14 14 0 0 1 14 14" stroke="white" strokeWidth="3" strokeLinecap="round" />
  </svg>
)

const DotsGrid = () => {
  const dots = []
  for (let r = 0; r < 5; r += 1) {
    for (let c = 0; c < 8; c += 1) {
      dots.push(<circle key={`${r}-${c}`} cx={c * 18 + 9} cy={r * 18 + 9} r="2.5" fill="#eab308" opacity="0.6" />)
    }
  }
  return <svg className="cr-dots" viewBox="0 0 153 99" fill="none" aria-hidden="true">{dots}</svg>
}

export default function CompleteRegistration() {
  const navigate = useNavigate()
  const location = useLocation()
  const registrationToken = useMemo(
    () => new URLSearchParams(location.search).get('token') || '',
    [location.search],
  )
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [loading, setLoading] = useState(false)

  const complete = async e => {
    e.preventDefault()
    if (!registrationToken) {
      toast.error('Registration link is missing')
      return
    }
    if (password.length < 8) {
      toast.error('Password must be at least 8 characters')
      return
    }
    if (password !== confirmPassword) {
      toast.error('Passwords do not match')
      return
    }
    setLoading(true)
    try {
      const res = await authAPI.completeStaffRegistration(registrationToken, password)
      setToken(res.data.access_token)
      setAuthUser(normalizeAuthUser(res.data))
      toast.success('Teacher account is ready')
      navigate('/', { replace: true })
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <>
      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=Playfair+Display:wght@700;800&family=DM+Sans:opsz,wght@9..40,400;500;600;700;800&display=swap');
        *,*::before,*::after{box-sizing:border-box}
        @keyframes cr-spin{to{transform:rotate(360deg)}}
        @keyframes cr-fade{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:translateY(0)}}
        @keyframes cr-bg{from{transform:scale(1)}to{transform:scale(1.12)}}
        .cr{min-height:100vh;display:flex;background:#f0f2f0;font-family:'DM Sans',system-ui,sans-serif;overflow:hidden;color:#0c1f15}
        .cr-left{width:48%;min-height:100vh;position:relative;overflow:hidden;padding:48px 52px 96px;clip-path:polygon(0 0,98.5% 0,98.2% 8%,97.2% 18%,95.5% 30%,94.2% 43%,94.4% 55%,95.7% 68%,97.6% 84%,99% 100%,0 100%)}
        .cr-bg{position:absolute;inset:-10%;background-size:cover;background-position:center 25%;animation:cr-bg 25s linear infinite alternate}
        .cr-overlay{position:absolute;inset:0;background:linear-gradient(155deg,rgba(5,35,20,.86),rgba(8,45,25,.77) 48%,rgba(5,35,20,.9))}
        .cr-dots{position:absolute;left:40px;bottom:72px;width:140px;z-index:3;pointer-events:none}
        .cr-left-content{position:relative;z-index:4;height:100%;display:flex;flex-direction:column}
        .cr-brand{display:flex;align-items:center;gap:22px;margin-bottom:42px;animation:cr-fade .55s ease-out both}
        .cr-logo{width:110px;height:110px;object-fit:contain;border-radius:50%;background:white;padding:4px;box-shadow:0 6px 24px rgba(0,0,0,.35),0 0 0 3px rgba(234,179,8,.5);flex-shrink:0}
        .cr-school{font-family:'Playfair Display',Georgia,serif;font-size:38px;font-weight:700;color:white;line-height:1.05}
        .cr-loc{font-size:13px;font-weight:800;color:rgba(255,255,255,.68);letter-spacing:.14em;text-transform:uppercase;margin-top:7px}
        .cr-trust{font-size:10.5px;font-weight:600;color:rgba(255,255,255,.42);letter-spacing:.07em;text-transform:uppercase;margin-top:3px}
        .cr-eyebrow{display:flex;align-items:center;gap:10px;font-size:11px;font-weight:900;letter-spacing:.18em;text-transform:uppercase;color:#eab308;margin-bottom:16px;animation:cr-fade .6s ease-out .08s both}
        .cr-eyebrow-icon{width:28px;height:28px;border-radius:8px;background:rgba(234,179,8,.15);border:1px solid rgba(234,179,8,.3);display:grid;place-items:center}
        .cr-title{font-family:'Playfair Display',Georgia,serif;font-size:clamp(34px,3.8vw,52px);font-weight:800;color:white;line-height:1.06;margin:0 0 34px;animation:cr-fade .65s ease-out .15s both}
        .cr-title em{font-style:normal;color:#eab308}
        .cr-note{margin-top:auto;max-width:540px;border:1px solid rgba(255,255,255,.11);background:rgba(255,255,255,.055);backdrop-filter:blur(18px);border-radius:20px;padding:26px 28px;animation:cr-fade .7s ease-out .22s both}
        .cr-note-label{font-size:11px;font-weight:900;letter-spacing:.14em;text-transform:uppercase;color:#eab308;margin-bottom:9px}
        .cr-note-text{font-size:14.5px;line-height:1.7;color:rgba(255,255,255,.76);margin:0}
        .cr-right{flex:1;display:grid;place-items:center;padding:48px 52px;position:relative}
        .cr-curve{position:absolute;inset:0;pointer-events:none}
        .cr-card{width:100%;max-width:480px;background:white;border:1px solid rgba(14,62,38,.06);border-radius:28px;padding:44px 44px 36px;box-shadow:0 4px 12px rgba(14,62,38,.04),0 12px 32px rgba(14,62,38,.08),0 48px 80px rgba(14,62,38,.12);animation:cr-fade .55s ease-out .12s both;position:relative;z-index:2}
        .cr-form-eyebrow{font-size:11px;font-weight:900;letter-spacing:.16em;text-transform:uppercase;color:#0e3e26;margin-bottom:8px}
        .cr-form-title{font-family:'Playfair Display',Georgia,serif;font-size:34px;font-weight:700;line-height:1.1;margin:0 0 10px;color:#0c1f15}
        .cr-form-title em{font-style:normal;color:#eab308}
        .cr-accent{display:block;width:36px;height:3px;background:#eab308;border-radius:2px;margin-bottom:10px}
        .cr-sub{font-size:14px;color:#78839a;line-height:1.55;margin:0 0 24px}
        .cr-form{display:grid;gap:16px}
        .cr-label{display:grid;gap:8px;font-size:12.5px;font-weight:800;color:#374151}
        .cr-field{position:relative}
        .cr-input{width:100%;padding:13px 16px 13px 46px;font:500 14.5px 'DM Sans',sans-serif;color:#0c1f15;background:#fafbfa;border:1.5px solid #e5e7eb;border-radius:12px;outline:none;transition:border-color .2s,box-shadow .2s,background .2s}
        .cr-input:focus{border-color:#0e3e26;box-shadow:0 0 0 3px rgba(14,62,38,.09);background:white}
        .cr-icon{position:absolute;left:15px;top:50%;transform:translateY(-50%);color:#c0c8d4;display:flex}
        .cr-field:focus-within .cr-icon{color:#0e3e26}
        .cr-submit,.cr-link-btn{width:100%;min-height:48px;border:0;border-radius:12px;font:800 15px 'DM Sans',sans-serif;display:flex;align-items:center;justify-content:center;gap:9px;text-decoration:none}
        .cr-submit{color:white;background:#11452c;box-shadow:0 4px 16px rgba(14,62,38,.22);cursor:pointer;margin-top:6px}
        .cr-submit:hover:not(:disabled){background:#0b301e;transform:translateY(-1px)}
        .cr-submit:disabled{opacity:.72;cursor:not-allowed}
        .cr-link-btn{color:#0e3e26;background:#f3f8f5;border:1px solid rgba(14,62,38,.12)}
        .cr-alert{padding:13px 14px;border-radius:12px;background:#fff1f2;border:1px solid #fecdd3;color:#be123c;font-size:13px;font-weight:700;line-height:1.5}
        .cr-badge{display:flex;align-items:center;justify-content:center;gap:7px;font-size:12px;color:#9aa6b2;font-weight:600;margin-top:20px}
        .cr-badge svg{color:#10b981}
        @media(max-width:900px){.cr{flex-direction:column;overflow:visible}.cr-left{width:100%;min-height:auto;clip-path:none;padding:22px 18px 26px}.cr-brand{gap:12px;margin-bottom:16px;align-items:center}.cr-brand>div{min-width:0}.cr-logo{width:72px;height:72px}.cr-school{font-size:20px;line-height:1.08;overflow-wrap:anywhere}.cr-loc{font-size:11px;margin-top:5px}.cr-trust{font-size:9px;line-height:1.35;overflow-wrap:anywhere}.cr-eyebrow{font-size:10px;letter-spacing:.12em;flex-wrap:wrap}.cr-title{font-size:24px;margin-bottom:0;overflow-wrap:anywhere}.cr-note,.cr-dots,.cr-curve{display:none}.cr-right{padding:20px 16px 36px}.cr-card{max-width:100%;padding:26px 20px 22px;border-radius:20px}}
        @media(prefers-reduced-motion:reduce){.cr-bg,.cr-brand,.cr-eyebrow,.cr-title,.cr-note,.cr-card{animation:none!important}}
      `}</style>

      <div className="cr">
        <aside className="cr-left">
          <div className="cr-bg" style={{ backgroundImage: `url(${classroomBg})` }} />
          <div className="cr-overlay" />
          <DotsGrid />
          <div className="cr-left-content">
            <div className="cr-brand">
              <img className="cr-logo" src={logo} alt={`${SCHOOL_NAME} Logo`} />
              <div>
                <div className="cr-school">{SCHOOL_NAME}</div>
                <div className="cr-loc">Chadotar</div>
                <div className="cr-trust">Kohetoor Education &amp; Charitable Trust</div>
              </div>
            </div>
            <div className="cr-eyebrow"><span className="cr-eyebrow-icon"><ShieldIcon /></span>Staff Registration</div>
            <h1 className="cr-title">Set up your <em>teacher</em><br />portal access.</h1>
            <div className="cr-note">
              <div className="cr-note-label">Secure Invite</div>
              <p className="cr-note-text">Create your password from the school-issued link, then continue with the regular staff login experience.</p>
            </div>
          </div>
        </aside>

        <main className="cr-right">
          <svg className="cr-curve" viewBox="0 0 100 100" preserveAspectRatio="none" fill="none" aria-hidden="true">
            <path d="M47.3 0C46.5 20 44.2 35 44 50c-.2 15 1.8 30 3.5 50" stroke="#eab308" strokeWidth=".28" opacity=".85" vectorEffect="non-scaling-stroke" />
            <path d="M47.3 0C46.5 20 44.2 35 44 50c-.2 15 1.8 30 3.5 50" stroke="#eab308" strokeWidth="1.2" opacity=".08" vectorEffect="non-scaling-stroke" />
          </svg>
          <section className="cr-card">
            <div className="cr-form-eyebrow">Teacher Account</div>
            <h2 className="cr-form-title">Complete <em>Registration</em></h2>
            <span className="cr-accent" />
            <p className="cr-sub">Choose a password for your staff account. You will be signed in automatically after activation.</p>

            {!registrationToken ? (
              <div className="cr-form">
                <div className="cr-alert">This registration link is missing a token. Ask the school admin to send a new invite.</div>
                <Link className="cr-link-btn" to="/login">Back to Login</Link>
              </div>
            ) : (
              <form className="cr-form" onSubmit={complete}>
                <label className="cr-label">
                  Password
                  <span className="cr-field">
                    <span className="cr-icon"><LockIcon /></span>
                    <input className="cr-input" type="password" minLength={8} value={password} onChange={e => setPassword(e.target.value)} autoComplete="new-password" required />
                  </span>
                </label>
                <label className="cr-label">
                  Confirm password
                  <span className="cr-field">
                    <span className="cr-icon"><LockIcon /></span>
                    <input className="cr-input" type="password" minLength={8} value={confirmPassword} onChange={e => setConfirmPassword(e.target.value)} autoComplete="new-password" required />
                  </span>
                </label>
                <button className="cr-submit" disabled={loading}>
                  {loading ? <><SpinnerIcon /> Activating...</> : <>Complete Registration <ArrowIcon /></>}
                </button>
                <Link className="cr-link-btn" to="/login">Back to Login</Link>
              </form>
            )}
            <div className="cr-badge"><ShieldIcon />Secured school portal registration</div>
          </section>
        </main>
      </div>
    </>
  )
}

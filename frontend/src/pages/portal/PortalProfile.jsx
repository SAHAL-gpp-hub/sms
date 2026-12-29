// frontend/src/pages/portal/PortalProfile.jsx
import { useState, useEffect } from 'react'
import toast from 'react-hot-toast'
import { usePortalContext } from '../../layouts/portalContext'
import { portalAPI } from '../../services/api'
import { getAuthUser } from '../../services/auth'

const CHILD_COLORS = ['#0d7377','#7c3aed','#d97706','#dc2626','#16a34a']

function ProfileRow({ label, value }) {
  if (!value) return null
  return (
    <div style={{ padding:'11px 0', borderBottom:'1px solid #f0f7f7', display:'flex', gap:'12px', alignItems:'baseline' }}>
      <div style={{ fontSize:'10.5px', fontWeight:800, color:'#94a3b8', textTransform:'uppercase', letterSpacing:'0.06em', minWidth:'100px', flexShrink:0 }}>
        {label}
      </div>
      <div style={{ fontSize:'14px', fontWeight:600, color:'#0f172a', flex:1, wordBreak:'break-word' }}>
        {value}
      </div>
    </div>
  )
}

function Section({ title, children }) {
  return (
    <div style={{ background:'white', borderRadius:'16px', padding:'14px 16px', marginBottom:'0', boxShadow:'0 1px 4px rgba(0,0,0,0.05)', minWidth:0, overflow:'hidden' }}>
      <div style={{ fontSize:'10.5px', fontWeight:800, color:'#94a3b8', textTransform:'uppercase', letterSpacing:'0.08em', marginBottom:'4px' }}>{title}</div>
      {children}
    </div>
  )
}

function StudentProfileCard({ student, index, isActive, onClick }) {
  const color = CHILD_COLORS[index % CHILD_COLORS.length]
  const inits = (student.name_en || 'S').split(' ').map(w => w[0]).join('').slice(0,2).toUpperCase()
  return (
    <button
      onClick={onClick}
      style={{
        display:'flex', alignItems:'center', gap:'12px',
        padding:'12px 14px', borderRadius:'14px', width:'100%',
        border:`2px solid ${isActive ? color : '#f1f5f9'}`,
        background: isActive ? color + '0e' : '#fafafa',
        cursor:'pointer', textAlign:'left',
        fontFamily:'Nunito,sans-serif', transition:'all 0.15s',
        touchAction:'manipulation', marginBottom:'8px',
      }}
    >
      <div style={{ width:'42px', height:'42px', borderRadius:'11px', background:`linear-gradient(135deg,${color},${color}bb)`, display:'flex', alignItems:'center', justifyContent:'center', fontSize:'15px', fontWeight:900, color:'white', flexShrink:0, boxShadow:`0 2px 8px ${color}44` }}>
        {inits}
      </div>
      <div style={{ flex:1, minWidth:0 }}>
        <div style={{ fontSize:'13.5px', fontWeight:800, color: isActive ? color : '#0f172a', overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>{student.name_en}</div>
        <div style={{ fontSize:'11px', color:'#64748b', fontWeight:600, marginTop:'1px', overflowWrap:'anywhere' }}>
          {student.class_label || 'Class not assigned'} · Roll {student.roll_number || '—'} · {student.student_id}
        </div>
      </div>
      {isActive && (
        <div style={{ width:'20px', height:'20px', borderRadius:'50%', background:color, display:'flex', alignItems:'center', justifyContent:'center', flexShrink:0 }}>
          <svg width="10" height="10" fill="none" stroke="white" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={3} d="M5 13l4 4L19 7" />
          </svg>
        </div>
      )}
    </button>
  )
}

export default function PortalProfile() {
  const { role, profile: ctxProfile, children, selectedChildId, setSelectedChildId } = usePortalContext()
  const isParent = role === 'parent'
  const authUser = getAuthUser()

  // For student: load own profile directly; for parent: use context profile (already loaded)
  const [ownProfile,  setOwnProfile]  = useState(null)
  const [loadingOwn,  setLoadingOwn]  = useState(!isParent)
  const [correction, setCorrection] = useState({ field_name:'contact', requested_value:'', reason:'' })
  const [submittingCorrection, setSubmittingCorrection] = useState(false)

  useEffect(() => {
    if (isParent) return
    portalAPI.getProfile()
      .then(r => { setOwnProfile(r.data); setLoadingOwn(false) })
      .catch(() => setLoadingOwn(false))
  }, [isParent])

  const profile  = isParent ? ctxProfile : ownProfile
  const loading  = isParent ? !ctxProfile : loadingOwn

  const fmtDate = (d) => {
    if (!d) return '—'
    try { return new Date(d + 'T00:00:00').toLocaleDateString('en-IN', { day:'numeric', month:'long', year:'numeric' }) }
    catch { return d }
  }

  const activeChildIndex = isParent ? children.findIndex(c => c.id === selectedChildId) : -1
  const avatarColor = isParent && activeChildIndex >= 0
    ? CHILD_COLORS[activeChildIndex % CHILD_COLORS.length]
    : '#0d7377'
  const inits = (profile?.name_en || authUser?.name || 'S').split(' ').map(w => w[0]).join('').slice(0,2).toUpperCase()

  const submitCorrection = async (event) => {
    event.preventDefault()
    if (!profile?.id) return
    if (!correction.requested_value.trim()) {
      toast.error('Enter the corrected value')
      return
    }
    try {
      setSubmittingCorrection(true)
      await portalAPI.createCorrectionRequest({
        student_id: profile.id,
        field_name: correction.field_name,
        requested_value: correction.requested_value,
        reason: correction.reason,
      })
      toast.success('Correction request sent to admin')
      setCorrection(f => ({ ...f, requested_value:'', reason:'' }))
    } catch {
      toast.error('Could not submit correction request')
    } finally {
      setSubmittingCorrection(false)
    }
  }

  return (
    <>
      <style>{`
        .portal-profile-layout { display: grid; gap: 12px; width: 100%; min-width: 0; }
        .portal-profile-side,
        .portal-profile-main { display: grid; gap: 12px; align-content: start; min-width: 0; width: 100%; }
        @media (min-width: 960px) {
          .portal-profile-layout {
            grid-template-columns: minmax(0, 320px) minmax(0, 1fr);
            gap: 16px;
            align-items: start;
          }
          .portal-profile-side {
            position: sticky;
            top: 12px;
            z-index: 1;
          }
        }
      `}</style>
      <div style={{ marginBottom:'14px' }}>
        <h2 style={{ fontSize:'18px', fontWeight:900, color:'#0f172a', letterSpacing:'-0.02em' }}>Profile</h2>
        <p style={{ fontSize:'12.5px', color:'#64748b', marginTop:'2px', fontWeight:600 }}>
          {isParent ? 'Read-only student records' : 'Read-only student record'}
        </p>
      </div>

      <div className="portal-profile-layout">
        <aside className="portal-profile-side">
          {/* Parent: linked children switcher at top of profile */}
          {isParent && children.length > 0 && (
            <Section title={`Linked Students — ${children.length} total`}>
              {children.map((c, i) => (
                <StudentProfileCard
                  key={c.id}
                  student={c}
                  index={i}
                  isActive={c.id === selectedChildId}
                  onClick={() => setSelectedChildId(c.id)}
                />
              ))}
            </Section>
          )}

          {/* Avatar card */}
          <div style={{ background:'white', borderRadius:'18px', padding:'22px 20px', textAlign:'center', boxShadow:'0 1px 4px rgba(0,0,0,0.06)', minWidth:0, overflow:'hidden' }}>
            {loading ? (
              <>
                <div style={{ width:'72px', height:'72px', borderRadius:'50%', background:'#f0f7f7', margin:'0 auto 12px' }} />
                <div style={{ height:'18px', width:'150px', margin:'0 auto 8px', borderRadius:'8px', background:'#f0f7f7' }} />
                <div style={{ height:'13px', width:'100px', margin:'0 auto', borderRadius:'6px', background:'#f0f7f7' }} />
              </>
            ) : (
              <>
                <div style={{ width:'70px', height:'70px', borderRadius:'50%', background:`linear-gradient(135deg,${avatarColor},${avatarColor}bb)`, display:'flex', alignItems:'center', justifyContent:'center', margin:'0 auto 12px', fontSize:'24px', fontWeight:900, color:'white', boxShadow:`0 4px 16px ${avatarColor}44` }}>
                  {inits}
                </div>
                <div style={{ fontSize:'18px', fontWeight:900, color:'#0f172a', letterSpacing:'-0.02em', wordBreak:'break-word' }}>{profile?.name_en || authUser?.name || '—'}</div>
                {profile?.name_gu && <div style={{ fontSize:'14px', color:'#64748b', marginTop:'2px', fontWeight:600 }}>{profile.name_gu}</div>}
                <div style={{ display:'flex', gap:'8px', justifyContent:'center', marginTop:'10px', flexWrap:'wrap' }}>
                  {profile?.student_id && (
                    <span style={{ fontSize:'11px', fontWeight:700, padding:'3px 10px', borderRadius:'20px', background:'#f0f7f7', color:'#0d7377', fontFamily:'monospace' }}>
                      {profile.student_id}
                    </span>
                  )}
                  {profile?.status && (
                    <span style={{ fontSize:'11px', fontWeight:700, padding:'3px 10px', borderRadius:'20px', background: profile.status === 'Active' ? '#dcfce7':'#f1f5f9', color: profile.status === 'Active' ? '#15803d':'#64748b' }}>
                      {profile.status}
                    </span>
                  )}
                </div>
              </>
            )}
          </div>

          {/* Login info footer */}
          <div style={{ padding:'11px 14px', background:'#f0f7f7', borderRadius:'12px', fontSize:'12px', color:'#64748b', fontWeight:600, display:'flex', alignItems:'center', gap:'8px' }}>
            <svg width='14' height='14' fill='none' stroke='currentColor' viewBox='0 0 24 24' aria-hidden='true'><path strokeLinecap='round' strokeLinejoin='round' strokeWidth='2' d='M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z'/></svg>
            <span>
              Logged in as <strong style={{ color:'#0f172a' }}>{authUser?.name}</strong>
              &nbsp;·&nbsp;
              <span style={{ textTransform:'capitalize' }}>{authUser?.role}</span>
              {isParent && children.length > 0 && (
                <> · {children.length} student{children.length !== 1 ? 's':''} linked</>
              )}
            </span>
          </div>
        </aside>

        <section className="portal-profile-main">
          {/* Details */}
          {!loading && profile && (
            <>
              <Section title="Academic Details">
                <ProfileRow label="Class"      value={profile.class_label || null} />
                <ProfileRow label="Roll No."   value={profile.roll_number ? String(profile.roll_number) : null} />
                <ProfileRow label="GR Number"  value={profile.gr_number} />
                <ProfileRow label="Student ID" value={profile.student_id} />
                <ProfileRow label="Admission"  value={fmtDate(profile.admission_date)} />
              </Section>

              <Section title="Personal Details">
                <ProfileRow label="Date of Birth" value={fmtDate(profile.dob)} />
                <ProfileRow label="Gender"         value={profile.gender === 'M' ? 'Male' : profile.gender === 'F' ? 'Female' : profile.gender} />
                <ProfileRow label="Category"       value={profile.category} />
              </Section>

              <Section title="Family & Contact">
                <ProfileRow label="Father"   value={profile.father_name} />
                <ProfileRow label="Mother"   value={profile.mother_name} />
                <ProfileRow label="Contact"  value={profile.contact} />
                <ProfileRow label="Address"  value={profile.address} />
              </Section>

              <Section title="Request Correction">
                <form onSubmit={submitCorrection} style={{ display:'grid', gap:'10px' }}>
                  <div style={{ display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(150px, 1fr))', gap:'8px' }}>
                    <select
                      value={correction.field_name}
                      onChange={e => setCorrection(f => ({ ...f, field_name:e.target.value }))}
                      style={{ height:38, border:'1px solid #cbd5e1', borderRadius:10, padding:'0 10px', fontWeight:800 }}
                    >
                      <option value="contact">Contact</option>
                      <option value="address">Address</option>
                      <option value="guardian_email">Guardian email</option>
                      <option value="guardian_phone">Guardian phone</option>
                      <option value="name_en">Student name</option>
                      <option value="father_name">Father name</option>
                      <option value="mother_name">Mother name</option>
                      <option value="dob">Date of birth</option>
                    </select>
                    <input
                      value={correction.requested_value}
                      onChange={e => setCorrection(f => ({ ...f, requested_value:e.target.value }))}
                      placeholder="Correct value"
                      style={{ height:38, border:'1px solid #cbd5e1', borderRadius:10, padding:'0 10px', fontWeight:700 }}
                    />
                  </div>
                  <textarea
                    value={correction.reason}
                    onChange={e => setCorrection(f => ({ ...f, reason:e.target.value }))}
                    placeholder="Optional note for admin"
                    rows={3}
                    style={{ border:'1px solid #cbd5e1', borderRadius:10, padding:'10px', fontWeight:700, resize:'vertical' }}
                  />
                  <button type="submit" disabled={submittingCorrection} style={{ height:40, border:0, borderRadius:10, background:'#0d7377', color:'white', fontWeight:900 }}>
                    {submittingCorrection ? 'Sending…' : 'Send correction request'}
                  </button>
                </form>
              </Section>
            </>
          )}
        </section>
      </div>
    </>
  )
}

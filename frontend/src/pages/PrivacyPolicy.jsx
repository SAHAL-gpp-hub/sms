// frontend/src/pages/PrivacyPolicy.jsx
// Public page — no authentication required.
// Accessible at /privacy from both the admin panel and the student/parent portal.

import { Link } from 'react-router-dom'
import { SCHOOL_NAME, CONTACT_EMAIL } from '../config'
import logo from '../assets/logo.svg'
import classroomBg from '../assets/classroom_green_bg.png'

const EFFECTIVE_DATE = '1 July 2025'

// ── Shared layout helpers ─────────────────────────────────────────────────────

function Section({ id, title, children }) {
  return (
    <section id={id} style={{ marginBottom: '4rem' }}>
      <h2 style={{
        fontFamily: "'Playfair Display', Georgia, serif",
        fontSize: '1.65rem',
        fontWeight: 800,
        color: '#0f172a',
        marginBottom: '1.5rem',
        paddingBottom: '0.75rem',
        borderBottom: '1px solid #e2e8f0',
        letterSpacing: '-0.01em'
      }}>
        {title}
      </h2>
      <div style={{ color: '#334155', lineHeight: 1.9, fontSize: '1.05rem', letterSpacing: '0.01em' }}>
        {children}
      </div>
    </section>
  )
}

function Dt({ label, children }) {
  return (
    <div className="ed-dt-row">
      <span style={{ fontWeight: 700, color: '#0f172a' }}>{label}</span>
      <span style={{ color: '#475569', minWidth: 0, overflowWrap: 'anywhere', wordBreak: 'break-word' }}>{children}</span>
    </div>
  )
}

function Ul({ items }) {
  return (
    <ul style={{ paddingLeft: '1.5rem', margin: '1rem 0', display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
      {items.map((item, i) => <li key={i} style={{ paddingLeft: '0.5rem' }}>{item}</li>)}
    </ul>
  )
}

// ── Page ─────────────────────────────────────────────────────────────────────

export default function PrivacyPolicy() {
  return (
    <>
      <style>{`
        .editorial-root, .editorial-root *, .editorial-root *::before, .editorial-root *::after { box-sizing: border-box; }

        html { scroll-behavior: smooth; }
        
        .editorial-root {
          font-family: 'DM Sans', system-ui, -apple-system, sans-serif;
          background: #f8fafc;
          min-height: 100vh;
          position: relative;
        }

        /* ── Hero Banner ── */
        .ed-hero {
          position: relative;
          width: 100%;
          min-height: 460px;
          padding: 4.5rem 0 5.5rem;
          background: #0a2e1b;
          display: flex;
          align-items: center;
          justify-content: center;
          overflow: hidden;
        }
        
        .ed-hero-bg {
          position: absolute; inset: -5%;
          background-size: cover; background-position: center 30%;
          filter: contrast(1.05) brightness(0.45);
          animation: edExpand 30s ease-out forwards;
          z-index: 1;
        }
        
        @keyframes edExpand { 0% { transform:scale(1); } 100% { transform:scale(1.1); } }
        
        .ed-hero-overlay {
          position: absolute; inset: 0;
          background: linear-gradient(180deg, rgba(5,35,20,0.78) 0%, rgba(5,35,20,0.92) 100%);
          z-index: 2;
        }

        .ed-hero-content {
          position: relative; z-index: 10;
          text-align: center;
          color: #ffffff;
          padding: 0 1.5rem;
          animation: fadeUp 0.8s ease-out both;
        }

        .ed-hero-content strong {
          color: #ffffff;
        }
        
        @keyframes fadeUp { from { opacity:0; transform:translateY(30px); } to { opacity:1; transform:translateY(0); } }

        .ed-logo {
          width: 96px; height: 96px;
          object-fit: contain;
          border-radius: 50%;
          background: #fff;
          padding: 4px;
          box-shadow: 0 12px 36px rgba(0,0,0,0.4), 0 0 0 3px rgba(234,179,8,0.5);
          margin-bottom: 28px;
        }

        .ed-eyebrow {
          font-size: 12px;
          font-weight: 800;
          letter-spacing: 0.25em;
          text-transform: uppercase;
          color: #eab308;
          margin-bottom: 18px;
          display: block;
        }

        .ed-title {
          font-family: 'Playfair Display', Georgia, serif;
          font-size: clamp(38px, 6vw, 72px);
          font-weight: 800;
          line-height: 1.05;
          letter-spacing: -0.02em;
          margin-bottom: 20px;
          color: #ffffff;
          text-shadow: 0 2px 12px rgba(0,0,0,0.4);
        }

        .ed-subtitle {
          font-size: 1.15rem;
          color: rgba(255,255,255,0.92);
          max-width: 650px;
          margin: 0 auto;
          line-height: 1.6;
        }

        .ed-dt-row {
          display: grid;
          grid-template-columns: 14rem minmax(0, 1fr);
          gap: 1rem;
          margin-bottom: 1.25rem;
        }

        /* ── Main Content ── */
        .ed-container {
          max-width: 820px;
          margin: -70px auto 100px;
          background: #ffffff;
          border-radius: 24px;
          padding: 5rem 6rem;
          position: relative;
          z-index: 20;
          box-shadow: 0 20px 40px -10px rgba(0,0,0,0.06), 0 1px 3px rgba(0,0,0,0.04);
        }

        /* ── Nav ── */
        .ed-nav-grid {
          display: grid;
          grid-template-columns: 1fr 1fr;
          gap: 0.85rem;
          margin: 2rem 0 5rem;
          padding: 2.5rem;
          background: #f8fafc;
          border-radius: 16px;
          border: 1px solid #f1f5f9;
        }
        
        .ed-nav-link {
          color: #475569;
          text-decoration: none;
          font-size: 1rem;
          font-weight: 500;
          padding: 0.5rem 0.75rem;
          border-radius: 8px;
          transition: all 0.2s ease;
          display: flex;
          align-items: center;
          gap: 12px;
        }
        
        .ed-nav-link:hover {
          background: #f1f5f9;
          color: #0f172a;
          transform: translateX(4px);
        }

        .ed-nav-link::before {
          content: "—";
          color: #cbd5e1;
          font-weight: 700;
        }
        
        .back-nav {
          position: absolute;
          top: 2.5rem; left: 3rem;
          z-index: 30;
        }
        
        .back-nav a {
          color: rgba(255,255,255,0.95);
          background: rgba(5,35,20,0.55);
          padding: 7px 14px;
          border-radius: 999px;
          border: 1px solid rgba(255,255,255,0.22);
          text-decoration: none;
          font-size: 14px;
          font-weight: 600;
          display: flex; align-items: center; gap: 8px;
          transition: background 0.2s, color 0.2s;
        }
        .back-nav a:hover { color: #fff; background: rgba(5,35,20,0.8); }

        @media (max-width: 768px) {
          .ed-hero { min-height: 380px; padding: 5rem 0 4.5rem; }
          .ed-container {
            margin: -40px 1rem 4rem;
            padding: 2.25rem 1.35rem;
            border-radius: 20px;
          }
          .ed-nav-grid { grid-template-columns: 1fr; padding: 1.25rem; margin: 1.5rem 0 3rem; }
          .back-nav { top: 1rem; left: 1rem; }
        }
        @media (max-width: 640px) {
          .ed-dt-row {
            grid-template-columns: 1fr;
            gap: 0.25rem;
          }
        }
      `}</style>

      <div className="editorial-root">
        
        {/* Back Button */}
        <div className="back-nav">
          <Link to="/login">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <path d="M19 12H5M12 19l-7-7 7-7"/>
            </svg>
            Back to Login
          </Link>
        </div>

        {/* Hero Banner */}
        <header className="ed-hero">
          <div className="ed-hero-bg" style={{ backgroundImage: `url(${classroomBg})` }} />
          <div className="ed-hero-overlay" />
          
          <div className="ed-hero-content">
            <img src={logo} alt={`${SCHOOL_NAME} Logo`} className="ed-logo" />
            <span className="ed-eyebrow">Privacy & Data Protection</span>
            <h1 className="ed-title">Privacy Policy</h1>
            <p className="ed-subtitle">
              Effective date: {EFFECTIVE_DATE} &nbsp;·&nbsp; Applies to the <strong>{SCHOOL_NAME} Student Management System</strong>
            </p>
          </div>
        </header>

        {/* Main Content */}
        <main className="ed-container">
          
          <div style={{ marginBottom: '4rem', fontSize: '1.2rem', color: '#475569', lineHeight: 1.8, textAlign: 'center', maxWidth: '650px', margin: '0 auto 4rem' }}>
            <p>
              This document details how we collect, store, and process sensitive student and parent data within the school's internal management systems.
            </p>
          </div>

          <div className="ed-nav-grid">
            <a href="#who-we-are" className="ed-nav-link">1. Who we are</a>
            <a href="#data-collected" className="ed-nav-link">2. What data we collect</a>
            <a href="#why-we-collect" className="ed-nav-link">3. Why we collect it</a>
            <a href="#who-sees-it" className="ed-nav-link">4. Who can see it</a>
            <a href="#retention" className="ed-nav-link">5. How long we keep it</a>
            <a href="#security" className="ed-nav-link">6. How we protect it</a>
            <a href="#your-rights" className="ed-nav-link">7. Your rights</a>
            <a href="#cookies" className="ed-nav-link">8. Cookies & session tokens</a>
            <a href="#changes" className="ed-nav-link">9. Changes to this policy</a>
            <a href="#contact" className="ed-nav-link">10. Contact us</a>
          </div>

          <article>
            <Section id="who-we-are" title="1. Who we are">
            <p>
              This Privacy Policy applies to the Student Management System operated by{' '}
              <strong>{SCHOOL_NAME}</strong> ("the School", "we", "us"). The SMS is an internal
              web application used exclusively by school staff, students, and parents for managing
              admissions, academic records, attendance, fee payments, and related administrative tasks.
            </p>
            <p style={{ marginTop: '0.75rem' }}>
              The School is the <strong>Data Fiduciary</strong> for all personal data processed
              through this system, as defined under the{' '}
              <em>Digital Personal Data Protection Act, 2023 (DPDP Act)</em> of India.
            </p>
          </Section>

          <Section id="data-collected" title="2. What data we collect">
            <p style={{ marginBottom: '1rem' }}>
              We collect and store the following categories of personal data:
            </p>

            <p style={{ fontWeight: 700, color: 'var(--text-primary, #0f172a)', margin: '1.5rem 0 0.5rem' }}>Student records</p>
            <Ul items={[
              'Full name, date of birth (DOB), gender',
              'Home address and phone number',
              'Admission date and current class/section',
              'Last 4 digits of Aadhaar number (we do not store the full 12-digit Aadhaar)',
            ]} />

            <p style={{ fontWeight: 700, color: 'var(--text-primary, #0f172a)', margin: '1.5rem 0 0.5rem' }}>Guardian / parent information</p>
            <Ul items={[
              "Father's and mother's names",
              'Primary contact phone number',
              'Guardian email address (used for portal access and SMS notifications)',
              'Guardian phone number',
            ]} />

            <p style={{ fontWeight: 700, color: 'var(--text-primary, #0f172a)', margin: '1.5rem 0 0.5rem' }}>Academic and financial records</p>
            <Ul items={[
              'Exam marks and report card data',
              'Attendance records (daily, per class)',
              'Fee payment history, outstanding balances',
            ]} />

            <p style={{ fontWeight: 700, color: 'var(--text-primary, #0f172a)', margin: '1.5rem 0 0.5rem' }}>System / security data</p>
            <Ul items={[
              'IP address of login sessions (retained in authentication logs)',
              'Login timestamps and session tokens (HttpOnly cookies, not accessible to JavaScript)',
              'Staff account credentials (passwords are bcrypt-hashed and never stored in plain text)',
            ]} />
          </Section>

          <Section id="why-we-collect" title="3. Why we collect it">
            <Dt label="Student records">To maintain accurate academic, attendance, and fee records as required by school administration and applicable regulations.</Dt>
            <Dt label="Guardian contacts">To send fee reminders, result notifications, and urgent school communications via SMS and email. Portal login is linked to the guardian email.</Dt>
            <Dt label="Aadhaar (last 4 digits)">Solely for identity verification purposes during admission; we do not store or transmit the full Aadhaar number.</Dt>
            <Dt label="IP addresses">Security logging — to detect unusual login patterns and protect accounts against unauthorized access.</Dt>
            <Dt label="Session tokens">To keep you securely logged in for the duration of your browser session without requiring repeated logins.</Dt>
          </Section>

          <Section id="who-sees-it" title="4. Who can see it">
            <p style={{ marginBottom: '0.75rem' }}>
              Access is strictly role-based. Users can only see data they are authorized to view:
            </p>
            <Ul items={[
              'Administrators — full access to all records within the school.',
              'Teachers — access limited to students and classes they are assigned to teach.',
              'Students — access to their own records only (marks, attendance, fees, profile).',
              'Parents / Guardians — access to records of their linked children only.',
            ]} />
            <p style={{ marginTop: '0.75rem' }}>
              We do <strong>not</strong> sell, rent, or share student or guardian personal data with
              any third-party companies, advertisers, or data brokers.
            </p>
            <p style={{ marginTop: '0.5rem' }}>
              PDF reports (marksheets, fee receipts) are made available via short-lived, signed
              download tokens. These tokens expire in 30 seconds and cannot be reused.
            </p>
          </Section>

          <Section id="retention" title="5. How long we keep it">
            <Dt label="Active students">Retained for the full duration of enrolment plus any period required by board or government regulations after leaving the school.</Dt>
            <Dt label="Alumni records">Retained for a minimum of 7 years after leaving (required for board mark verification).</Dt>
            <Dt label="Login / IP logs">Authentication logs are retained for 90 days, then deleted.</Dt>
            <Dt label="Guardian accounts">Guardian portal accounts are deactivated when no linked student remains enrolled. Account data is retained for 2 years in case of disputes, then deleted on request.</Dt>
          </Section>

          <Section id="security" title="6. How we protect it">
            <Ul items={[
              'All passwords are stored as bcrypt hashes — we cannot recover plain-text passwords.',
              'Session tokens are stored in HttpOnly cookies; they are not accessible to JavaScript.',
              'All data is transmitted over HTTPS (TLS). HTTP connections are redirected.',
              'API endpoints are protected by role-based access control (RBAC); unauthenticated requests are rejected.',
              'PDF download links are signed and expire after 30 seconds.',
              'Rate limiting is applied to authentication and document-generation endpoints to prevent brute-force and denial-of-service attacks.',
            ]} />
          </Section>

          <Section id="your-rights" title="7. Your rights">
            <p style={{ marginBottom: '0.75rem' }}>
              Under the <em>Digital Personal Data Protection Act, 2023</em> you have the right to:
            </p>
            <Ul items={[
              'Access a summary of your personal data that we hold.',
              'Correct inaccurate data (e.g. wrong DOB, contact number).',
              'Request erasure of data that is no longer necessary, subject to legal retention requirements.',
              'Nominate a representative to exercise these rights on your behalf.',
              'Lodge a grievance with the school or escalate to the Data Protection Board of India.',
            ]} />
            <p style={{ marginTop: '0.75rem' }}>
              To exercise these rights, contact us at{' '}
              <a href={`mailto:${CONTACT_EMAIL}`} style={{ color: 'var(--brand-600, #2563eb)', fontWeight: 600, overflowWrap: 'anywhere', wordBreak: 'break-word' }}>{CONTACT_EMAIL}</a>.
              We will respond within 30 days.
            </p>
          </Section>

          <Section id="cookies" title="8. Cookies &amp; session tokens">
            <p>
              This system uses a single <strong>HttpOnly, Secure</strong> session cookie
              (<code>sms_refresh_token</code>) to maintain your login session. This cookie:
            </p>
            <Ul items={[
              'Is set only after a successful login.',
              'Cannot be read or modified by JavaScript (HttpOnly flag).',
              'Is only sent over HTTPS connections (Secure flag).',
              'Expires automatically when you log out or after the configured session lifetime.',
            ]} />
            <p style={{ marginTop: '0.75rem' }}>
              We do <strong>not</strong> use tracking cookies, advertising cookies, or any
              third-party analytics cookies.
            </p>
          </Section>

          <Section id="changes" title="9. Changes to this policy">
            <p>
              We may update this policy when the system adds new data-collection features. Changes
              will be reflected by updating the <strong>Effective date</strong> at the top of this
              page. Significant changes (e.g., a new category of data collected) will be communicated
              to administrators via the system's notification channel at least 14 days in advance.
            </p>
          </Section>

          <Section id="contact" title="10. Contact us">
            <p>
              For privacy questions, data access requests, or complaints, contact the school's
              designated data contact:
            </p>
            <div style={{ marginTop: '1.25rem' }}>
              <Dt label="School">{SCHOOL_NAME}</Dt>
              <Dt label="Email">
                <a href={`mailto:${CONTACT_EMAIL}`} style={{ color: 'var(--brand-600, #2563eb)', fontWeight: 600, overflowWrap: 'anywhere', wordBreak: 'break-word' }}>{CONTACT_EMAIL}</a>
              </Dt>
            </div>
          </Section>
          </article>
          
          <footer style={{
            marginTop: '5rem',
            paddingTop: '3rem',
            borderTop: '1px solid #e2e8f0',
            fontSize: '0.9rem',
            color: '#64748b',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '1rem',
          }}>
            <span>© {new Date().getFullYear()} {SCHOOL_NAME}. All rights reserved.</span>
            <span>Effective: {EFFECTIVE_DATE}</span>
          </footer>

        </main>
      </div>
    </>
  )
}

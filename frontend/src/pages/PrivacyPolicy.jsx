// frontend/src/pages/PrivacyPolicy.jsx
// Public page — no authentication required.
// Accessible at /privacy from both the admin panel and the student/parent portal.

import { Link } from 'react-router-dom'
import { SCHOOL_NAME, CONTACT_EMAIL } from '../config'
import logo from '../assets/logo.svg'

const EFFECTIVE_DATE = '1 July 2025'

// ── Shared layout helpers ─────────────────────────────────────────────────────

function Section({ id, title, children }) {
  return (
    <section id={id} style={{ marginBottom: '2.5rem' }}>
      <h2 style={{
        fontSize: '1.2rem',
        fontWeight: 700,
        color: 'var(--text-primary, #0f172a)',
        marginBottom: '1rem',
        paddingBottom: '0.5rem',
        borderBottom: '2px solid var(--brand-100, #dbeafe)',
      }}>
        {title}
      </h2>
      <div style={{ color: 'var(--text-secondary, #475569)', lineHeight: 1.8, fontSize: '0.95rem' }}>
        {children}
      </div>
    </section>
  )
}

function Dt({ label, children }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '12rem 1fr', gap: '0.75rem', marginBottom: '0.75rem' }}>
      <span style={{ fontWeight: 600, color: 'var(--text-primary, #0f172a)' }}>{label}</span>
      <span style={{ color: 'var(--text-secondary, #475569)' }}>{children}</span>
    </div>
  )
}

function Ul({ items }) {
  return (
    <ul style={{ paddingLeft: '1.25rem', margin: '0.75rem 0', display: 'flex', flexDirection: 'column', gap: '0.45rem' }}>
      {items.map((item, i) => <li key={i}>{item}</li>)}
    </ul>
  )
}

// ── Page ─────────────────────────────────────────────────────────────────────

export default function PrivacyPolicy() {
  return (
    <div style={{
      minHeight: '100vh',
      background: 'var(--surface-1, #f8fafc)',
      fontFamily: 'var(--font-sans, sans-serif)',
    }}>

      {/* ── Top bar ── */}
      <header style={{
        background: 'var(--surface-0, #fff)',
        borderBottom: '1px solid var(--border-default, #e2e8f0)',
        padding: '0 2rem',
        height: '64px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        position: 'sticky',
        top: 0,
        zIndex: 10,
        boxShadow: '0 1px 3px rgba(0,0,0,0.05)',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <img src={logo} alt={`${SCHOOL_NAME} Logo`} style={{ width: '36px', height: '36px', borderRadius: '6px' }} />
          <span style={{ fontWeight: 800, fontSize: '1.1rem', color: 'var(--brand-600, #2563eb)', letterSpacing: '-0.02em' }}>
            {SCHOOL_NAME}
          </span>
        </div>
        <Link
          to="/login"
          style={{
            fontSize: '0.875rem',
            color: 'var(--brand-600, #2563eb)',
            textDecoration: 'none',
            fontWeight: 600,
            padding: '8px 16px',
            borderRadius: '8px',
            background: 'var(--brand-50, #eff6ff)',
            transition: 'background 0.2s',
          }}
        >
          ← Back to login
        </Link>
      </header>

      {/* ── Main content ── */}
      <main style={{ maxWidth: '800px', margin: '0 auto', padding: '3rem 2rem 5rem' }}>

        {/* Hero container */}
        <div style={{
          background: 'var(--surface-0, #fff)',
          border: '1px solid var(--border-default, #e2e8f0)',
          borderRadius: '16px',
          padding: '2.5rem',
          boxShadow: '0 4px 6px -1px rgba(0,0,0,0.05), 0 2px 4px -1px rgba(0,0,0,0.03)',
          marginBottom: '2.5rem',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '16px', marginBottom: '1.5rem' }}>
            <img src={logo} alt="" style={{ width: '64px', height: '64px', borderRadius: '12px', boxShadow: '0 4px 12px rgba(0,0,0,0.08)' }} />
            <div>
              <span style={{
                display: 'inline-block',
                background: 'var(--brand-50, #eff6ff)',
                color: 'var(--brand-700, #1d4ed8)',
                fontSize: '0.75rem',
                fontWeight: 700,
                letterSpacing: '0.08em',
                textTransform: 'uppercase',
                padding: '4px 10px',
                borderRadius: '99px',
                marginBottom: '0.5rem',
              }}>
                Privacy &amp; Data Protection
              </span>
              <h1 style={{ fontSize: '2rem', fontWeight: 800, color: 'var(--text-primary, #0f172a)', margin: 0, letterSpacing: '-0.03em' }}>
                Privacy Policy
              </h1>
            </div>
          </div>
          <p style={{ color: 'var(--text-secondary, #475569)', fontSize: '0.95rem', margin: 0, lineHeight: 1.6 }}>
            Effective date: {EFFECTIVE_DATE} &nbsp;·&nbsp; Applies to the{' '}
            <strong>{SCHOOL_NAME} Student Management System (SMS)</strong>. This document details how we collect, store, and process sensitive student and parent data.
          </p>
        </div>

        {/* Card containing content */}
        <div style={{
          background: 'var(--surface-0, #fff)',
          border: '1px solid var(--border-default, #e2e8f0)',
          borderRadius: '16px',
          padding: '3rem 2.5rem',
          boxShadow: '0 4px 6px -1px rgba(0,0,0,0.05), 0 2px 4px -1px rgba(0,0,0,0.03)',
        }}>
          {/* Quick-nav */}
          <div style={{
            background: 'var(--surface-1, #f8fafc)',
            border: '1px solid var(--border-default, #e2e8f0)',
            borderRadius: '12px',
            padding: '1.25rem 1.5rem',
            marginBottom: '3rem',
            fontSize: '0.9rem',
          }}>
            <p style={{ fontWeight: 700, color: 'var(--text-primary, #0f172a)', margin: '0 0 0.75rem' }}>Quick Navigation</p>
            <ol style={{ paddingLeft: '1.25rem', margin: 0, lineHeight: 2.2, color: 'var(--brand-600, #2563eb)' }}>
              {[
                ['#who-we-are',       'Who we are'],
                ['#data-collected',   'What data we collect'],
                ['#why-we-collect',   'Why we collect it'],
                ['#who-sees-it',      'Who can see it'],
                ['#retention',        'How long we keep it'],
                ['#security',         'How we protect it'],
                ['#your-rights',      'Your rights'],
                ['#cookies',          'Cookies &amp; session tokens'],
                ['#changes',          'Changes to this policy'],
                ['#contact',          'Contact us'],
              ].map(([href, label]) => (
                <li key={href}>
                  <a href={href} style={{ color: 'var(--brand-600, #2563eb)', textDecoration: 'none', fontWeight: 600 }}
                     dangerouslySetInnerHTML={{ __html: label }} />
                </li>
              ))}
            </ol>
          </div>

          {/* ── Sections ── */}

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
              <a href={`mailto:${CONTACT_EMAIL}`} style={{ color: 'var(--brand-600, #2563eb)', fontWeight: 600 }}>{CONTACT_EMAIL}</a>.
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
                <a href={`mailto:${CONTACT_EMAIL}`} style={{ color: 'var(--brand-600, #2563eb)', fontWeight: 600 }}>{CONTACT_EMAIL}</a>
              </Dt>
            </div>
          </Section>
        </div>

        {/* Footer */}
        <footer style={{
          marginTop: '3.5rem',
          paddingTop: '2.5rem',
          borderTop: '1px solid var(--border-default, #e2e8f0)',
          fontSize: '0.85rem',
          color: 'var(--text-secondary, #64748b)',
          display: 'flex',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '1rem',
        }}>
          <span>© {new Date().getFullYear()} {SCHOOL_NAME}. All rights reserved.</span>
          <span>Effective: {EFFECTIVE_DATE}</span>
        </footer>
      </main>
    </div>
  )
}

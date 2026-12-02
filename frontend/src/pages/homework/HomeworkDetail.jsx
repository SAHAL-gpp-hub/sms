import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { useParams, useNavigate, Link } from 'react-router-dom'
import toast from 'react-hot-toast'
import { homeworkAPI } from '../../services/api'
import { PageHeader, SectionPanel, StatusBadge, EmptyState, IconArrowLeft } from '../../components/UI'

// Tinted KPI card — soft background block, muted uppercase label, bold colored value
function KpiTintCard({ label, value, sub, tint, valueColor, borderColor }) {
  return (
    <div
      style={{
        padding: '18px 20px',
        borderRadius: '16px',
        background: tint,
        border: `1px solid ${borderColor || 'var(--border-default, #e2e8f0)'}`,
        boxShadow: '0 1px 3px rgba(0, 0, 0, 0.03)',
        minWidth: 0,
      }}
    >
      <div
        style={{
          fontSize: '0.72rem',
          fontWeight: 700,
          letterSpacing: '0.06em',
          textTransform: 'uppercase',
          color: 'var(--text-tertiary, #94a3b8)',
          marginBottom: '10px',
        }}
      >
        {label}
      </div>
      <div style={{ fontSize: '1.6rem', fontWeight: 800, color: valueColor, lineHeight: 1.1 }}>
        {value}
      </div>
      {sub && (
        <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', marginTop: '4px', fontWeight: 500 }}>
          {sub}
        </div>
      )}
    </div>
  )
}

export default function HomeworkDetail() {
  const { id } = useParams()
  const navigate = useNavigate()

  // 1. Homework details
  const homeworkQuery = useQuery({
    queryKey: ['homework-detail', id],
    queryFn: async () => {
      const r = await homeworkAPI.getById(id)
      return r.data
    },
  })

  // 2. Completion stats
  const completionsQuery = useQuery({
    queryKey: ['homework-completions', id],
    queryFn: async () => {
      const r = await homeworkAPI.getCompletions(id)
      return r.data
    },
  })

  const hw = homeworkQuery.data
  const stats = completionsQuery.data || { total_students: 0, completed_count: 0, pending_count: 0, completion_rate: 0, completions: [] }

  if (homeworkQuery.isLoading) {
    return <div className="page-shell"><div style={{ padding: 24 }}>Loading homework details...</div></div>
  }

  if (!hw) {
    return <div className="page-shell"><EmptyState title="Homework not found" description="The requested homework assignment does not exist." /></div>
  }

  return (
    <div className="page-shell">
      <button
        onClick={() => navigate(-1)}
        aria-label="Go back"
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: '6px',
          marginBottom: '12px',
          padding: '6px 10px 6px 8px',
          fontSize: '13px',
          fontWeight: 600,
          color: 'var(--text-secondary)',
          background: 'transparent',
          border: 'none',
          borderRadius: '8px',
          cursor: 'pointer',
        }}
        onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--surface-1, rgba(0,0,0,0.04))'; e.currentTarget.style.color = 'var(--text-primary)' }}
        onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; e.currentTarget.style.color = 'var(--text-secondary)' }}
      >
        <IconArrowLeft />
        Back
      </button>

      <PageHeader
        title={hw.title}
        subtitle={`Class ${hw.class_name || hw.class_id} · ${hw.subject_name || 'Subject'}`}
        actions={
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            <Link to={`/homework/${id}/edit`} className="btn btn-secondary btn-md">
              Edit Assignment
            </Link>
            <Link to="/homework" className="btn btn-secondary btn-md">
              Back to List
            </Link>
          </div>
        }
      />

      {/* Completion Stat Cards */}
      <div
        className="kpi-grid"
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))',
          gap: '14px',
          marginBottom: 20,
        }}
      >
        <KpiTintCard
          label="Completion Rate"
          value={`${Math.round(stats.completion_rate)}%`}
          tint="rgba(34, 197, 94, 0.05)"
          borderColor="rgba(34, 197, 94, 0.25)"
          valueColor="var(--success-600, #16a34a)"
        />
        <KpiTintCard
          label="Completed"
          value={stats.completed_count}
          sub={`of ${stats.total_students} students`}
          tint="rgba(8, 145, 178, 0.05)"
          borderColor="rgba(8, 145, 178, 0.25)"
          valueColor="#0891b2"
        />
        <KpiTintCard
          label="Pending"
          value={stats.pending_count}
          tint="rgba(245, 158, 11, 0.05)"
          borderColor="rgba(245, 158, 11, 0.25)"
          valueColor="#f59e0b"
        />
        <KpiTintCard
          label="Due Date"
          value={new Date(hw.due_date).toLocaleDateString('en-IN')}
          tint="rgba(99, 102, 241, 0.05)"
          borderColor="rgba(99, 102, 241, 0.25)"
          valueColor="#6366f1"
        />
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(280px, 100%), 1fr))', gap: 20 }}>
        {/* Homework Description & Details */}
        <SectionPanel title="Assignment Overview">
          <div style={{ display: 'grid', gap: 12 }}>
            <div>
              <strong>Status: </strong>
              <StatusBadge status={hw.status === 'published' ? 'success' : 'neutral'}>
                {hw.status.toUpperCase()}
              </StatusBadge>
            </div>
            <div>
              <strong>Priority: </strong>
              <StatusBadge status={hw.priority === 'urgent' || hw.priority === 'high' ? 'error' : 'info'}>
                {hw.priority.toUpperCase()}
              </StatusBadge>
            </div>
            <div>
              <strong>Estimated Time: </strong> {hw.estimated_minutes ? `${hw.estimated_minutes} minutes` : 'N/A'}
            </div>
            {hw.description && (
              <div>
                <strong>Description:</strong>
                <p style={{ marginTop: 4, color: 'var(--text-secondary)' }}>{hw.description}</p>
              </div>
            )}
            {hw.instructions && (
              <div>
                <strong>Instructions:</strong>
                <p style={{ marginTop: 4, color: 'var(--text-secondary)' }}>{hw.instructions}</p>
              </div>
            )}
            {hw.attachments?.length > 0 && (
              <div>
                <strong>Attachments:</strong>
                <ul style={{ marginTop: 4, paddingLeft: 20 }}>
                  {hw.attachments.map((att) => (
                    <li key={att.id}>
                      <button
                        type="button"
                        onClick={() => {
                          homeworkAPI.downloadAttachment(att.id, att.file_name).catch(() => {
                            toast.error('Failed to download attachment')
                          })
                        }}
                        style={{
                          background: 'none',
                          border: 'none',
                          padding: 0,
                          cursor: 'pointer',
                          color: 'var(--brand-600)',
                          textDecoration: 'underline',
                          font: 'inherit',
                        }}
                      >
                        {att.file_name} ({Math.round(att.file_size / 1024)} KB)
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </SectionPanel>

        {/* Student Completions Table */}
        <SectionPanel title={`Student Confirmations (${stats.completed_count})`}>
          {stats.completions.length === 0 ? (
            <EmptyState
              title="No confirmations yet"
              description="Parents/students have not marked this assignment as completed yet."
            />
          ) : (
            <div className="table-scroll-wrapper" style={{ width: '100%' }}>
              <table className="data-table data-table-responsive" style={{ width: '100%', minWidth: '400px' }}>
                <thead>
                  <tr>
                    <th style={{ textAlign: 'left', padding: '12px 16px', borderBottom: '1px solid var(--border-subtle)' }}>Student Name</th>
                    <th style={{ textAlign: 'left', padding: '12px 16px', borderBottom: '1px solid var(--border-subtle)' }}>Confirmed By</th>
                    <th style={{ textAlign: 'left', padding: '12px 16px', borderBottom: '1px solid var(--border-subtle)' }}>Confirmed At</th>
                  </tr>
                </thead>
                <tbody>
                  {stats.completions.map((comp) => (
                    <tr key={comp.id}>
                      <td data-label="Student" style={{ fontWeight: 600, padding: '12px 16px', borderBottom: '1px solid var(--border-subtle)' }}>{comp.student_name || `Student #${comp.student_id}`}</td>
                      <td data-label="Confirmed by" style={{ padding: '12px 16px', borderBottom: '1px solid var(--border-subtle)' }}>{comp.completed_by_name || 'Parent/Student'}</td>
                      <td data-label="Confirmed at" style={{ padding: '12px 16px', borderBottom: '1px solid var(--border-subtle)' }}>{new Date(comp.completed_at).toLocaleString('en-IN')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </SectionPanel>
      </div>
    </div>
  )
}
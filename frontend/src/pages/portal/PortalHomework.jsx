import React, { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'

import { extractError, homeworkAPI, marksAPI } from '../../services/api'
import { usePortalContext } from '../../layouts/portalContext'
import { PageHeader, EmptyState, StatusBadge, Select, Field } from '../../components/UI'

export default function PortalHomework() {
  const queryClient = useQueryClient()
  const { selectedChildId, children, profile } = usePortalContext()

  const [childFilter, setChildFilter] = useState(selectedChildId || '')
  const [subjectFilter, setSubjectFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('all') // all | pending | completed | overdue

  // Synchronize childFilter when context's selectedChildId changes
  React.useEffect(() => {
    if (selectedChildId) {
      setChildFilter(selectedChildId)
    }
  }, [selectedChildId])

  const activeStudentId = childFilter || selectedChildId
  const activeStudent = (children || []).find((c) => String(c.id) === String(activeStudentId)) || null
  const activeClassId = profile?.class_id || activeStudent?.class_id || null

  // Fetch subjects strictly for student's assigned class
  const subjectsQuery = useQuery({
    queryKey: ['portal-subjects-list', activeStudentId, activeClassId],
    enabled: Boolean(activeClassId),
    queryFn: async () => {
      if (!activeClassId) return []
      const r = await marksAPI.getSubjects(activeClassId)
      return Array.isArray(r.data) ? r.data : (r.data?.subjects || r.data?.items || [])
    },
  })

  // 1. Fetch portal homework list with full reactive filters
  const homeworkQuery = useQuery({
    queryKey: ['portal-homework', activeStudentId, subjectFilter, statusFilter],
    queryFn: async () => {
      const params = {}
      if (activeStudentId) params.student_id = activeStudentId
      if (subjectFilter) params.subject_id = subjectFilter
      if (statusFilter && statusFilter !== 'all') params.status = statusFilter
      const r = await homeworkAPI.getPortalList(params)
      return r.data || []
    },
  })

  // 2. Mark completed mutation
  const completeMutation = useMutation({
    mutationFn: (homeworkId) =>
      homeworkAPI.completeHomework(homeworkId, { student_id: activeStudentId }),
    onSuccess: () => {
      toast.success('Homework marked as completed!')
      queryClient.invalidateQueries({ queryKey: ['portal-homework'] })
    },
    onError: (err) => {
      toast.error(extractError(err) || 'Failed to mark completed.')
    },
  })

  // Format subjects list strictly for the student's class
  const subjectOptions = React.useMemo(() => {
    const rawSubjects = Array.isArray(subjectsQuery.data) ? subjectsQuery.data : []
    const map = new Map()

    for (const s of rawSubjects) {
      const name = s?.name?.trim()
      if (name && !map.has(s.id)) {
        map.set(s.id, { id: s.id, name })
      }
    }

    // Fallback if class subjects API is empty: extract subjects from active student's homework
    if (map.size === 0) {
      const currentHomework = homeworkQuery.data || []
      for (const hw of currentHomework) {
        if (hw.subject_id && hw.subject_name && !map.has(hw.subject_id)) {
          map.set(hw.subject_id, { id: hw.subject_id, name: hw.subject_name.trim() })
        }
      }
    }

    return Array.from(map.values()).sort((a, b) => a.name.localeCompare(b.name))
  }, [subjectsQuery.data, homeworkQuery.data])

  const items = homeworkQuery.data || []

  return (
    <div className="portal-container" style={{ padding: '16px 12px', maxWidth: 960, margin: '0 auto' }}>
      <style>{`
        .portal-hw-card {
          transition: transform 0.15s ease, box-shadow 0.15s ease;
        }
        .portal-hw-card:hover {
          box-shadow: 0 4px 16px rgba(0, 0, 0, 0.06) !important;
        }
        .portal-hw-chip {
          display: inline-flex;
          align-items: center;
          gap: 5px;
          font-size: 0.78rem;
          font-weight: 500;
          color: var(--text-secondary, #475569);
          background: var(--surface-50, #f8fafc);
          border: 1px solid var(--border-subtle, #e2e8f0);
          padding: 4px 9px;
          border-radius: 8px;
        }
        .portal-hw-att-link {
          display: inline-flex;
          align-items: center;
          gap: 8px;
          max-width: 100%;
          padding: 8px 12px;
          border-radius: 10px;
          background: var(--surface-50, #f8fafc);
          border: 1px solid var(--border-default, #cbd5e1);
          font-size: 0.83rem;
          font-weight: 500;
          color: var(--text-main, #0f172a);
          text-decoration: none;
          transition: all 0.15s ease;
        }
        .portal-hw-att-link:hover {
          background: var(--brand-50, #eff6ff);
          border-color: var(--brand-300, #93c5fd);
          color: var(--brand-700, #1d4ed8);
        }
        @media (max-width: 640px) {
          .portal-hw-header {
            flex-direction: column !important;
            align-items: flex-start !important;
            gap: 8px !important;
          }
          .portal-hw-badges {
            width: 100% !important;
            justify-content: flex-start !important;
          }
          .portal-hw-action-btn {
            width: 100% !important;
            justify-content: center !important;
          }
          .portal-hw-card {
            padding: 16px !important;
          }
        }
      `}</style>

      <PageHeader
        title="Homework & Assignments"
        subtitle="View assigned homework, download resources, and confirm completion"
      />

      {/* Filter Bar */}
      <div
        className="panel"
        style={{
          marginBottom: 16,
          padding: 16,
          borderRadius: 14,
          background: 'var(--surface-0, #ffffff)',
          border: '1px solid var(--border-default, #e2e8f0)',
          boxShadow: '0 1px 3px rgba(0,0,0,0.04)',
        }}
      >
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 12 }}>
          {children && children.length > 0 && (
            <Field label="Student">
              <Select value={childFilter} onChange={(e) => setChildFilter(e.target.value)}>
                {children.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name_en} ({c.class_label || 'Student'})
                  </option>
                ))}
              </Select>
            </Field>
          )}

          <Field label="Filter by Subject">
            <Select value={subjectFilter} onChange={(e) => setSubjectFilter(e.target.value)}>
              <option value="">All Subjects</option>
              {subjectOptions.map((s) => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </Select>
          </Field>

          <Field label="Filter by Status">
            <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="all">All Statuses</option>
              <option value="pending">Pending</option>
              <option value="completed">Completed</option>
              <option value="overdue">Overdue</option>
            </Select>
          </Field>
        </div>
      </div>

      <div>
        {homeworkQuery.isLoading ? (
          <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-muted)' }}>Loading assignments...</div>
        ) : items.length === 0 ? (
          <EmptyState
            title="No assignments found"
            description={
              statusFilter === 'pending'
                ? 'Great job! All pending homework is completed.'
                : 'No homework assignments match your selected filters.'
            }
          />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            {items.map((hw) => {
              const isOverdue = !hw.is_completed_by_me && new Date(hw.due_date) < new Date()
              const borderColor = hw.is_completed_by_me
                ? '#10b981'
                : isOverdue
                ? '#ef4444'
                : '#4f46e5'

              return (
                <div
                  key={hw.id}
                  className="card portal-hw-card"
                  style={{
                    padding: '18px 20px',
                    borderRadius: '16px',
                    background: 'var(--surface-0, #ffffff)',
                    border: '1px solid var(--border-default, #e2e8f0)',
                    borderLeft: `5px solid ${borderColor}`,
                    boxShadow: '0 2px 6px rgba(0,0,0,0.03)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '12px',
                  }}
                >
                  {/* Top Header Row */}
                  <div className="portal-hw-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px' }}>
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                        <span
                          style={{
                            fontSize: '0.72rem',
                            fontWeight: 700,
                            color: 'var(--brand-600, #4f46e5)',
                            textTransform: 'uppercase',
                            letterSpacing: '0.05em',
                            background: 'rgba(79, 70, 229, 0.08)',
                            padding: '2px 8px',
                            borderRadius: '6px',
                            display: 'inline-block',
                          }}
                        >
                          {hw.subject_name || 'General Subject'}
                        </span>
                      </div>
                      <h3 style={{ margin: '4px 0 8px 0', fontSize: '1.1rem', fontWeight: 700, color: 'var(--text-main, #0f172a)', lineHeight: 1.3 }}>
                        {hw.title}
                      </h3>

                      {/* Clean Responsive Chips */}
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px 10px', flexWrap: 'wrap' }}>
                        {hw.teacher_name && (
                          <span className="portal-hw-chip">
                            <span>Teacher: {hw.teacher_name}</span>
                          </span>
                        )}
                        <span className="portal-hw-chip">
                          <span>Due: <strong>{new Date(hw.due_date).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}</strong></span>
                        </span>
                        {hw.estimated_minutes && (
                          <span className="portal-hw-chip">
                            <span>Est. {hw.estimated_minutes} mins</span>
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="portal-hw-badges" style={{ flexShrink: 0, display: 'flex', gap: 6, alignItems: 'center' }}>
                      {hw.priority && hw.priority !== 'normal' && (
                        <StatusBadge status={hw.priority === 'urgent' || hw.priority === 'high' ? 'error' : 'info'}>
                          {hw.priority.toUpperCase()}
                        </StatusBadge>
                      )}
                      {hw.is_completed_by_me ? (
                        <StatusBadge status="success">Completed</StatusBadge>
                      ) : isOverdue ? (
                        <StatusBadge status="error">Overdue</StatusBadge>
                      ) : (
                        <StatusBadge status="info">Due Soon</StatusBadge>
                      )}
                    </div>
                  </div>

                  {/* Description */}
                  {hw.description && (
                    <div
                      style={{
                        fontSize: '0.88rem',
                        color: 'var(--text-secondary, #475569)',
                        lineHeight: 1.55,
                        background: 'var(--surface-50, #f8fafc)',
                        padding: '10px 14px',
                        borderRadius: '10px',
                        border: '1px solid var(--border-subtle, #f1f5f9)',
                      }}
                    >
                      {hw.description}
                    </div>
                  )}

                  {/* Special Instructions */}
                  {hw.instructions && (
                    <div
                      style={{
                        fontSize: '0.84rem',
                        color: '#92400e',
                        padding: '10px 14px',
                        background: '#fffbe6',
                        border: '1px solid #ffe58f',
                        borderRadius: '10px',
                        lineHeight: 1.5,
                      }}
                    >
                      <strong>Instructions:</strong> {hw.instructions}
                    </div>
                  )}

                  {/* Attachments Section */}
                  {hw.attachments?.length > 0 && (
                    <div style={{ marginTop: '2px' }}>
                      <div style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--text-tertiary, #94a3b8)', letterSpacing: '0.04em', marginBottom: '6px' }}>
                        ATTACHMENTS
                      </div>
                      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                        {hw.attachments.map((att) => (
                          <button
                            key={att.id}
                            type="button"
                            onClick={() => {
                              homeworkAPI.downloadAttachment(att.id, att.file_name).catch((err) => {
                                toast.error(extractError(err) || 'Failed to download attachment')
                              })
                            }}
                            className="portal-hw-att-link"
                            style={{ cursor: 'pointer', font: 'inherit', textAlign: 'left' }}
                          >
                            <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: '240px' }}>
                              {att.file_name}
                            </span>
                            <span style={{ opacity: 0.6, fontSize: '0.75rem', fontWeight: 400 }}>
                              ({Math.round(att.file_size / 1024)} KB)
                            </span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Bottom Action Footer */}
                  <div style={{ paddingTop: '10px', marginTop: '4px', borderTop: '1px solid var(--border-subtle, #f1f5f9)', display: 'flex', justifyContent: 'flex-end', alignItems: 'center' }}>
                    {hw.is_completed_by_me ? (
                      <div
                        style={{
                          fontSize: '0.83rem',
                          color: '#059669',
                          fontWeight: 600,
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: '6px',
                          background: '#ecfdf5',
                          border: '1px solid #a7f3d0',
                          padding: '6px 14px',
                          borderRadius: '8px',
                        }}
                      >
                        {hw.my_completion?.completed_at
                          ? `Confirmed on ${new Date(hw.my_completion.completed_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}`
                          : 'Completed'}
                      </div>
                    ) : (
                      <button
                        className="btn btn-primary btn-sm portal-hw-action-btn"
                        onClick={() => completeMutation.mutate(hw.id)}
                        disabled={completeMutation.isPending}
                        style={{
                          padding: '8px 18px',
                          borderRadius: '10px',
                          fontSize: '0.85rem',
                          fontWeight: 600,
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: '6px',
                          boxShadow: '0 2px 4px rgba(79, 70, 229, 0.2)',
                        }}
                      >
                        {completeMutation.isPending ? 'Marking...' : 'Mark as Completed'}
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}

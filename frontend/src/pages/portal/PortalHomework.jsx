import React, { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'

import { homeworkAPI, marksAPI } from '../../services/api'
import { usePortalContext } from '../../layouts/portalContext'
import { PageHeader, EmptyState, StatusBadge, Select, Field } from '../../components/UI'

export default function PortalHomework() {
  const queryClient = useQueryClient()
  const { selectedChildId, children } = usePortalContext()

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

  // Fetch subjects for student's class (if known) or general list
  const subjectsQuery = useQuery({
    queryKey: ['portal-subjects-list', activeStudentId],
    enabled: Boolean(activeStudentId),
    queryFn: async () => {
      const r = await marksAPI.getSubjects()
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
      toast.error(err.response?.data?.detail || 'Failed to mark completed.')
    },
  })

  const items = homeworkQuery.data || []

  return (
    <div className="portal-container" style={{ padding: 16 }}>
      <PageHeader
        title="Homework & Assignments"
        subtitle="View assigned homework, download resources, and confirm completion"
      />

      {/* Filter Bar matching SaaS Design */}
      <div className="panel" style={{ marginBottom: 20, padding: 16, borderRadius: 14, background: 'var(--surface-0)', border: '1px solid var(--border-default)', boxShadow: '0 1px 3px rgba(0,0,0,0.05)' }}>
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
              {(subjectsQuery.data || []).map((s) => (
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

      <div style={{ marginTop: 16 }}>
        {homeworkQuery.isLoading ? (
          <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-muted)' }}>Loading assignments...</div>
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
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {items.map((hw) => {
              const isOverdue = !hw.is_completed_by_me && new Date(hw.due_date) < new Date()
              const borderColor = hw.is_completed_by_me
                ? '#10b981'
                : isOverdue
                ? '#ef4444'
                : '#3b82f6'

              return (
                <div
                  key={hw.id}
                  className="card"
                  style={{
                    padding: '20px',
                    borderRadius: '16px',
                    background: 'var(--surface-0)',
                    border: '1px solid var(--border-default)',
                    borderLeft: `5px solid ${borderColor}`,
                    boxShadow: '0 2px 8px rgba(0,0,0,0.04)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '12px'
                  }}
                >
                  {/* Top Header Row: Subject, Title, Status */}
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '16px' }}>
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div style={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--brand-600)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                        {hw.subject_name || 'General Subject'}
                      </div>
                      <h3 style={{ margin: '4px 0 6px 0', fontSize: '1.15rem', fontWeight: 700, color: 'var(--text-main)' }}>
                        {hw.title}
                      </h3>
                      {/* Clean Single Line Metadata */}
                      <div style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                        <span>Teacher: <strong>{hw.teacher_name || 'Assigned Teacher'}</strong></span>
                        <span>•</span>
                        <span>Due: <strong>{new Date(hw.due_date).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}</strong></span>
                        {hw.estimated_minutes && (
                          <>
                            <span>•</span>
                            <span>Est: {hw.estimated_minutes} mins</span>
                          </>
                        )}
                      </div>
                    </div>

                    <div style={{ flexShrink: 0 }}>
                      {hw.is_completed_by_me ? (
                        <StatusBadge status="success">Completed</StatusBadge>
                      ) : isOverdue ? (
                        <StatusBadge status="error">Overdue</StatusBadge>
                      ) : (
                        <StatusBadge status="info">Due Soon</StatusBadge>
                      )}
                    </div>
                  </div>

                  {hw.description && (
                    <div style={{ fontSize: '0.92rem', color: 'var(--text-secondary)', lineHeight: 1.5, background: 'var(--surface-50)', padding: '10px 14px', borderRadius: '10px' }}>
                      {hw.description}
                    </div>
                  )}

                  {hw.instructions && (
                    <div style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', padding: '10px 14px', background: '#fffbe6', border: '1px solid #ffe58f', borderRadius: '10px' }}>
                      <strong style={{ color: '#d48806' }}>Instructions:</strong> {hw.instructions}
                    </div>
                  )}

                  {/* Attachments Section */}
                  {hw.attachments?.length > 0 && (
                    <div style={{ marginTop: '4px' }}>
                      <div style={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--text-tertiary)', marginBottom: '6px' }}>
                        ATTACHMENTS
                      </div>
                      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                        {hw.attachments.map((att) => (
                          <a
                            key={att.id}
                            href={`/api/v1/homework/attachments/${att.id}/download`}
                            target="_blank"
                            rel="noreferrer"
                            className="btn btn-secondary btn-sm"
                            style={{ borderRadius: '8px', padding: '6px 12px', fontSize: '0.82rem', display: 'inline-flex', alignItems: 'center', gap: '6px' }}
                          >
                            📎 {att.file_name}
                          </a>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Bottom Action Footer */}
                  <div style={{ paddingTop: '12px', marginTop: '4px', borderTop: '1px solid var(--border-subtle)', display: 'flex', justifyContent: 'flex-end', alignItems: 'center' }}>
                    {hw.is_completed_by_me ? (
                      <div style={{ fontSize: '0.85rem', color: '#10b981', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '4px' }}>
                        ✓ Confirmed on {new Date(hw.my_completion?.completed_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}
                      </div>
                    ) : (
                      <button
                        className="btn btn-primary btn-sm"
                        onClick={() => completeMutation.mutate(hw.id)}
                        disabled={completeMutation.isPending}
                        style={{ padding: '8px 18px', borderRadius: '10px', fontSize: '0.875rem', fontWeight: 600 }}
                      >
                        {completeMutation.isPending ? 'Marking...' : '✓ Mark as Completed'}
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

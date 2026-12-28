import React, { useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import toast from 'react-hot-toast'

import { homeworkAPI, setupAPI, marksAPI } from '../../services/api'
import { getAuthUser, getRole } from '../../services/auth'
import { useAcademicYear } from '../../contexts/academicYearContext'
import { PageHeader, SectionPanel, EmptyState, ConfirmModal, StatusBadge } from '../../components/UI'

// Tinted KPI card — soft background block, muted uppercase label, bold colored value
function KpiTintCard({ label, value, tint, valueColor, borderColor }) {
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
    </div>
  )
}

export default function HomeworkList() {
  const queryClient = useQueryClient()
  const { selectedYearId } = useAcademicYear()

  const [classFilter, setClassFilter] = useState('')
  const [subjectFilter, setSubjectFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [deleteTargetId, setDeleteTargetId] = useState(null)

  // 1. Load classes for dropdown — scoped to this teacher's assignments
  const classesQuery = useQuery({
    queryKey: ['classes-list', selectedYearId],
    enabled: Boolean(selectedYearId),
    queryFn: async () => {
      const r = await setupAPI.getClasses()
      const allClasses = Array.isArray(r.data) ? r.data : (r.data?.classes || r.data?.items || [])
      const role = getRole()
      if (role === 'teacher') {
        const user = getAuthUser()
        const assignedIds = user?.assignedClassIds ?? []
        if (assignedIds.length > 0) {
          return allClasses.filter(c => assignedIds.includes(c.id))
        }
        return []
      }
      return allClasses
    },
  })

  // 2. Load subjects for dropdown if class selected
  const subjectsQuery = useQuery({
    queryKey: ['subjects-list', classFilter],
    enabled: Boolean(classFilter),
    queryFn: async () => {
      const r = await marksAPI.getSubjects(classFilter)
      return Array.isArray(r.data) ? r.data : (r.data?.subjects || r.data?.items || [])
    },
  })

  // 3. Load homework list
  const homeworkQuery = useQuery({
    queryKey: ['homework-list', selectedYearId, classFilter, subjectFilter, statusFilter],
    enabled: Boolean(selectedYearId),
    queryFn: async () => {
      const params = { academic_year_id: selectedYearId }
      if (classFilter) params.class_id = classFilter
      if (subjectFilter) params.subject_id = subjectFilter
      if (statusFilter) params.status = statusFilter
      const r = await homeworkAPI.list(params)
      return r.data
    },
  })

  // 4. Delete mutation
  const deleteMutation = useMutation({
    mutationFn: (id) => homeworkAPI.delete(id),
    onSuccess: () => {
      toast.success('Homework deleted successfully')
      queryClient.invalidateQueries({ queryKey: ['homework-list'] })
      setDeleteTargetId(null)
    },
    onError: (err) => {
      toast.error(err.response?.data?.detail || 'Failed to delete homework')
      setDeleteTargetId(null)
    },
  })

  const rawItems = useMemo(
    () => homeworkQuery.data?.items || [],
    [homeworkQuery.data?.items]
  )

  // Client-side search filtering by title or subject name
  const items = useMemo(() => {
    if (!searchQuery.trim()) return rawItems
    const q = searchQuery.toLowerCase()
    return rawItems.filter(item =>
      (item.title && item.title.toLowerCase().includes(q)) ||
      (item.subject_name && item.subject_name.toLowerCase().includes(q))
    )
  }, [rawItems, searchQuery])

  // Metric computations
  const metrics = useMemo(() => {
    const total = rawItems.length
    const published = rawItems.filter(i => i.status === 'published').length
    const urgent = rawItems.filter(i => i.priority === 'urgent' || i.priority === 'high').length
    const drafts = rawItems.filter(i => i.status === 'draft').length
    return { total, published, urgent, drafts }
  }, [rawItems])

  return (
    <div className="page-shell" style={{ maxWidth: '100%', width: '100%', margin: '0 auto', padding: '0 4px' }}>
      <PageHeader
        title="Homework Management"
        subtitle="Assign, track, and manage homework across your assigned classes"
        actions={
          <Link to="/homework/new" className="btn btn-primary" style={{ borderRadius: '10px', display: 'inline-flex', alignItems: 'center', gap: '6px', padding: '9px 18px', fontWeight: 600 }}>
            <span>+</span> Create Homework
          </Link>
        }
      />

      {/* KPI Metric Summary Strip */}
      <div
        className="kpi-grid"
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))',
          gap: '14px',
          marginBottom: '24px',
        }}
      >
        <KpiTintCard
          label="Total Assignments"
          value={homeworkQuery.isLoading ? '—' : metrics.total}
          tint="rgba(99, 102, 241, 0.05)"
          borderColor="rgba(99, 102, 241, 0.25)"
          valueColor="var(--brand-600, #4f46e5)"
        />
        <KpiTintCard
          label="Published"
          value={homeworkQuery.isLoading ? '—' : metrics.published}
          tint="rgba(34, 197, 94, 0.05)"
          borderColor="rgba(34, 197, 94, 0.25)"
          valueColor="var(--success-600, #16a34a)"
        />
        <KpiTintCard
          label="High Priority"
          value={homeworkQuery.isLoading ? '—' : metrics.urgent}
          tint="rgba(239, 68, 68, 0.05)"
          borderColor="rgba(239, 68, 68, 0.25)"
          valueColor="var(--danger-600, #dc2626)"
        />
        <KpiTintCard
          label="Drafts"
          value={homeworkQuery.isLoading ? '—' : metrics.drafts}
          tint="var(--surface-0, #ffffff)"
          borderColor="var(--border-default, #e2e8f0)"
          valueColor="var(--gray-600, #475569)"
        />
      </div>

      {/* Filter & Search Bar */}
      <div
        className="panel"
        style={{
          marginBottom: '24px',
          padding: '18px 20px',
          borderRadius: '16px',
          background: 'var(--surface-0)',
          border: '1px solid var(--border-default)',
          boxShadow: 'var(--shadow-sm)',
        }}
      >
        <div className="homework-filter-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '14px', alignItems: 'end' }}>
          {/* Search Box */}
          <div style={{ gridColumn: 'span 1' }}>
            <label className="label" style={{ fontSize: '0.8rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--text-tertiary)', marginBottom: '6px', display: 'block' }}>
              Search
            </label>
            <div style={{ position: 'relative' }}>
              <input
                type="text"
                className="input"
                placeholder="Search homework…"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                style={{ width: '100%', paddingLeft: '34px', borderRadius: '10px', height: '40px' }}
              />
              <span style={{ position: 'absolute', left: '12px', top: '50%', transform: 'translateY(-50%)', color: 'var(--text-tertiary)', pointerEvents: 'none' }}>
                🔍
              </span>
            </div>
          </div>

          {/* Class Filter */}
          <div>
            <label className="label" style={{ fontSize: '0.8rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--text-tertiary)', marginBottom: '6px', display: 'block' }}>
              Filter by Class
            </label>
            <select
              className="input"
              value={classFilter}
              onChange={(e) => { setClassFilter(e.target.value); setSubjectFilter(''); }}
              style={{ width: '100%', borderRadius: '10px', height: '40px', cursor: 'pointer' }}
            >
              <option value="">All Classes</option>
              {(classesQuery.data || []).map((c) => (
                <option key={c.id} value={c.id}>
                  Class {c.name}-{c.division}
                </option>
              ))}
            </select>
          </div>

          {/* Subject Filter */}
          <div>
            <label className="label" style={{ fontSize: '0.8rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--text-tertiary)', marginBottom: '6px', display: 'block' }}>
              Filter by Subject
            </label>
            <select
              className="input"
              value={subjectFilter}
              onChange={(e) => setSubjectFilter(e.target.value)}
              disabled={!classFilter}
              style={{ width: '100%', borderRadius: '10px', height: '40px', cursor: 'pointer' }}
            >
              <option value="">All Subjects</option>
              {(subjectsQuery.data || []).map((s) => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </select>
          </div>

          {/* Status Filter */}
          <div>
            <label className="label" style={{ fontSize: '0.8rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--text-tertiary)', marginBottom: '6px', display: 'block' }}>
              Status
            </label>
            <select
              className="input"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              style={{ width: '100%', borderRadius: '10px', height: '40px', cursor: 'pointer' }}
            >
              <option value="">All Statuses</option>
              <option value="published">Published</option>
              <option value="draft">Draft</option>
              <option value="archived">Archived</option>
            </select>
          </div>
        </div>
      </div>

      {/* Homework Content Area */}
      <SectionPanel title={`Assignments (${items.length})`}>
        {homeworkQuery.isLoading ? (
          <div style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>
            <span className="spinner" style={{ display: 'inline-block', width: '20px', height: '20px', marginRight: '8px' }} />
            Loading assignments...
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            title="No homework found"
            description={searchQuery ? "No homework matching your search query." : "Create your first homework assignment for your students."}
          />
        ) : (
          <div>
            {/* Desktop Table View (Hidden on Small Screens) */}
            <div className="table-responsive desktop-only-table" style={{ width: '100%', overflowX: 'auto' }}>
              <table className="table" style={{ width: '100%', borderCollapse: 'collapse', tableLayout: 'auto' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border-default)', background: 'var(--surface-1)' }}>
                    <th style={{ padding: '12px 16px', textAlign: 'left', fontWeight: 700, fontSize: '0.8rem', color: 'var(--text-tertiary)', textTransform: 'uppercase' }}>Assignment & Details</th>
                    <th style={{ padding: '12px 16px', textAlign: 'left', fontWeight: 700, fontSize: '0.8rem', color: 'var(--text-tertiary)', textTransform: 'uppercase' }}>Class</th>
                    <th style={{ padding: '12px 16px', textAlign: 'left', fontWeight: 700, fontSize: '0.8rem', color: 'var(--text-tertiary)', textTransform: 'uppercase' }}>Due Date</th>
                    <th style={{ padding: '12px 16px', textAlign: 'left', fontWeight: 700, fontSize: '0.8rem', color: 'var(--text-tertiary)', textTransform: 'uppercase' }}>Priority</th>
                    <th style={{ padding: '12px 16px', textAlign: 'left', fontWeight: 700, fontSize: '0.8rem', color: 'var(--text-tertiary)', textTransform: 'uppercase' }}>Status</th>
                    <th style={{ padding: '12px 16px', textAlign: 'left', fontWeight: 700, fontSize: '0.8rem', color: 'var(--text-tertiary)', textTransform: 'uppercase' }}>Attachments</th>
                    <th style={{ padding: '12px 16px', textAlign: 'right', fontWeight: 700, fontSize: '0.8rem', color: 'var(--text-tertiary)', textTransform: 'uppercase' }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => (
                    <tr
                      key={item.id}
                      style={{
                        borderBottom: '1px solid var(--border-subtle)',
                        transition: 'background 0.15s ease',
                      }}
                      onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--surface-1)')}
                      onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}
                    >
                      <td style={{ padding: '16px' }}>
                        <Link to={`/homework/${item.id}`} style={{ fontSize: '0.95rem', fontWeight: 700, color: 'var(--brand-700)', textDecoration: 'none' }}>
                          {item.title}
                        </Link>
                        <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: '4px', fontWeight: 600 }}>
                          {item.subject_name || 'General Subject'}
                        </div>
                      </td>
                      <td style={{ padding: '16px', whiteSpace: 'nowrap', fontWeight: 600, color: 'var(--text-main)' }}>
                        Class {item.class_name || item.class_id}
                      </td>
                      <td style={{ padding: '16px', whiteSpace: 'nowrap', fontSize: '0.875rem', color: 'var(--text-secondary)' }}>
                        {new Date(item.due_date).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}
                      </td>
                      <td style={{ padding: '16px', whiteSpace: 'nowrap' }}>
                        <StatusBadge status={item.priority === 'urgent' || item.priority === 'high' ? 'error' : 'info'}>
                          {item.priority ? item.priority.toUpperCase() : 'NORMAL'}
                        </StatusBadge>
                      </td>
                      <td style={{ padding: '16px', whiteSpace: 'nowrap' }}>
                        <StatusBadge status={item.status === 'published' ? 'success' : 'neutral'}>
                          {item.status ? item.status.charAt(0).toUpperCase() + item.status.slice(1) : 'Draft'}
                        </StatusBadge>
                      </td>
                      <td style={{ padding: '16px', whiteSpace: 'nowrap', fontSize: '0.85rem', color: 'var(--text-muted)' }}>
                        {item.attachments?.length || 0} file(s)
                      </td>
                      <td style={{ padding: '16px', textAlign: 'right', whiteSpace: 'nowrap' }}>
                        <div style={{ display: 'inline-flex', gap: '8px', alignItems: 'center' }}>
                          <Link to={`/homework/${item.id}`} className="btn btn-secondary btn-sm" style={{ padding: '6px 14px', borderRadius: '8px', fontSize: '0.82rem', fontWeight: 600 }}>
                            View
                          </Link>
                          <button
                            onClick={() => setDeleteTargetId(item.id)}
                            className="btn btn-danger btn-sm"
                            style={{ padding: '6px 14px', borderRadius: '8px', fontSize: '0.82rem', fontWeight: 600 }}
                          >
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Mobile / Card List View (Visible on Small Screens) */}
            <div className="mobile-only-cards" style={{ display: 'none', flexDirection: 'column', gap: '12px' }}>
              {items.map((item) => (
                <div
                  key={item.id}
                  style={{
                    padding: '16px',
                    borderRadius: '14px',
                    border: '1px solid var(--border-default)',
                    background: 'var(--surface-0)',
                    boxShadow: 'var(--shadow-xs)',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '10px', marginBottom: '8px' }}>
                    <div>
                      <span style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--brand-600)', textTransform: 'uppercase' }}>
                        {item.subject_name || 'Subject'}
                      </span>
                      <Link to={`/homework/${item.id}`} style={{ fontSize: '1rem', fontWeight: 700, color: 'var(--text-main)', textDecoration: 'none', display: 'block', marginTop: '2px' }}>
                        {item.title}
                      </Link>
                    </div>
                    <StatusBadge status={item.status === 'published' ? 'success' : 'neutral'}>
                      {item.status ? item.status.charAt(0).toUpperCase() + item.status.slice(1) : 'Draft'}
                    </StatusBadge>
                  </div>

                  <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', display: 'flex', gap: '12px', flexWrap: 'wrap', marginBottom: '12px' }}>
                    <span>Class {item.class_name || item.class_id}</span>
                    <span>•</span>
                    <span>Due: {new Date(item.due_date).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</span>
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingTop: '10px', borderTop: '1px solid var(--border-subtle)' }}>
                    <StatusBadge status={item.priority === 'urgent' || item.priority === 'high' ? 'error' : 'info'}>
                      {item.priority ? item.priority.toUpperCase() : 'NORMAL'}
                    </StatusBadge>

                    <div style={{ display: 'flex', gap: '8px' }}>
                      <Link to={`/homework/${item.id}`} className="btn btn-secondary btn-sm" style={{ padding: '6px 12px', fontSize: '0.8rem' }}>
                        View
                      </Link>
                      <button
                        onClick={() => setDeleteTargetId(item.id)}
                        className="btn btn-danger btn-sm"
                        style={{ padding: '6px 12px', fontSize: '0.8rem' }}
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>

            {/* CSS helper for responsive display toggle */}
            <style>{`
              @media (max-width: 768px) {
                .desktop-only-table { display: none !important; }
                .mobile-only-cards { display: flex !important; }
              }
            `}</style>
          </div>
        )}
      </SectionPanel>

      <ConfirmModal
        open={Boolean(deleteTargetId)}
        title="Delete Homework"
        message="Are you sure you want to delete this homework assignment? This will soft-delete the assignment."
        confirmLabel="Delete"
        loading={deleteMutation.isPending}
        onConfirm={() => deleteMutation.mutate(deleteTargetId)}
        onCancel={() => setDeleteTargetId(null)}
      />
    </div>
  )
}
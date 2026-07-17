import { Link } from 'react-router-dom'
import { memo, useState, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { adminAPI, attendanceAPI, formatINR, marksAPI, setupAPI, analyticsAPI } from '../services/api'
import { getAuthUser } from '../services/auth'
import { EmptyState, MetricCard, SectionPanel, Skeleton } from '../components/UI'
import { useAcademicYear } from '../contexts/academicYearContext'
import TodayAttendanceSummary from '../components/TodayAttendanceSummary'
// recharts removed — replaced by CSS-only progress bars


// Academic order: Nursery → LKG → UKG → Class 1 → Class 2 ... → Class 10
const ACADEMIC_ORDER = [
  'nursery', 'lkg', 'ukg',
  '1', '2', '3', '4', '5', '6', '7', '8', '9', '10'
];

function getAcademicOrderIndex(className) {
  if (!className) return 999;
  let cleanName = className.toString().trim().replace(/^(Class\s+)/i, '').toLowerCase();
  const idx = ACADEMIC_ORDER.indexOf(cleanName);
  return idx !== -1 ? idx : 999;
}

export function sortClasses(classes, getName = (c) => c) {
  return [...classes].sort((a, b) => {
    const idxA = getAcademicOrderIndex(getName(a));
    const idxB = getAcademicOrderIndex(getName(b));
    if (idxA !== idxB) return idxA - idxB;
    return getName(a).toString().localeCompare(getName(b).toString());
  });
}

// Modern SVG Icons
const Icons = {
  students: (props) => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M22 10v6M2 10l10-5 10 5-10 5z"/>
      <path d="M6 12v5c0 2 2 3 6 3s6-1 6-3v-5"/>
    </svg>
  ),
  teachers: (props) => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/>
      <circle cx="9" cy="7" r="4"/>
      <path d="M23 21v-2a4 4 0 0 0-3-3.87"/>
      <path d="M16 3.13a4 4 0 0 1 0 7.75"/>
    </svg>
  ),
  fees: (props) => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <rect x="2" y="4" width="20" height="16" rx="2" ry="2"/>
      <line x1="2" y1="10" x2="22" y2="10"/>
    </svg>
  ),
  clock: (props) => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <circle cx="12" cy="12" r="10"/>
      <polyline points="12 6 12 12 16 14"/>
    </svg>
  ),
  alert: (props) => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/>
      <line x1="12" y1="9" x2="12" y2="13"/>
      <line x1="12" y1="17" x2="12.01" y2="17"/>
    </svg>
  ),
  marks: (props) => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
      <polyline points="14 2 14 8 20 8"/>
      <line x1="16" y1="13" x2="8" y2="13"/>
      <line x1="16" y1="17" x2="8" y2="17"/>
    </svg>
  ),
  report: (props) => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <line x1="18" y1="20" x2="18" y2="10"/>
      <line x1="12" y1="20" x2="12" y2="4"/>
      <line x1="6" y1="20" x2="6" y2="14"/>
    </svg>
  ),
  calendar: (props) => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <rect x="3" y="4" width="18" height="18" rx="2" ry="2"/>
      <line x1="16" y1="2" x2="16" y2="6"/>
      <line x1="8" y1="2" x2="8" y2="6"/>
      <line x1="3" y1="10" x2="21" y2="10"/>
    </svg>
  ),
  message: (props) => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
    </svg>
  ),
  warning: (props) => (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/>
      <line x1="12" y1="9" x2="12" y2="13"/>
      <line x1="12" y1="17" x2="12.01" y2="17"/>
    </svg>
  ),
  errorIcon: (props) => (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <circle cx="12" cy="12" r="10"/>
      <line x1="12" y1="8" x2="12" y2="12"/>
      <line x1="12" y1="16" x2="12.01" y2="16"/>
    </svg>
  ),
  infoIcon: (props) => (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <circle cx="12" cy="12" r="10"/>
      <line x1="12" y1="16" x2="12" y2="12"/>
      <line x1="12" y1="8" x2="12.01" y2="8"/>
    </svg>
  ),
};

const ICONS = {
  students: <Icons.students />,
  fees: <Icons.fees />,
  clock: <Icons.clock />,
  alert: <Icons.alert />,
  marks: <Icons.marks />,
  report: <Icons.report />,
  calendar: <Icons.calendar />,
  message: <Icons.message />
};

// Severity → icon + colour, so the action queue conveys priority by more
// than colour alone (accessibility / faster scanning).
const SEVERITY_META = {
  error:   { icon: <Icons.errorIcon />,   border: '#ef4444' },
  danger:  { icon: <Icons.errorIcon />,   border: '#ef4444' },
  warning: { icon: <Icons.warning />,     border: '#f59e0b' },
  info:    { icon: <Icons.infoIcon />,    border: '#3b82f6' },
}

// ── Legacy flat action tiles (used by the teacher dashboard sub-panels) ───

function ActionTiles({ actions }) {
  return (
    <div className="action-grid">
      {actions.map(action => (
        <Link key={action.label} to={action.to} className="action-tile" style={{ '--action-color': action.color }}>
          <span className="action-tile-icon">{action.icon}</span>
          <span className="action-tile-label">{action.label}</span>
        </Link>
      ))}
    </div>
  )
}

// ── KPI Cards (memoised) ──────────────────────────────────────────────────

const KpiCards = memo(function KpiCards({ stats, loading }) {
  return (
    <div className="metric-grid">
      <MetricCard
        label="Total Students"
        value={(stats?.total_students ?? 0).toLocaleString()}
        sub="Active enrollments"
        color="#3b82f6"
        accentSide
        icon={ICONS.students}
        loading={loading}
      />
      <MetricCard
        label="Collected This Month"
        value={formatINR(stats?.fees_this_month ?? 0)}
        sub="Payments received"
        color="#22c55e"
        accentSide
        icon={ICONS.fees}
        loading={loading}
      />
      <MetricCard
        label="Outstanding Dues"
        value={formatINR(stats?.total_outstanding ?? 0)}
        sub="Total pending fees"
        color="#ef4444"
        accentSide
        icon={ICONS.clock}
        loading={loading}
      />
      <MetricCard
        label="Fee Defaulters"
        value={stats?.defaulter_count ?? 0}
        sub="Students with balance due"
        color="#f59e0b"
        accentSide
        icon={ICONS.alert}
        loading={loading}
      />
    </div>
  )
})

// ── Hero ──────────────────────────────────────────────────────────────────

function Hero({ title, copy, today, actions, attendanceSummary }) {
  return (
    <section className="dashboard-hero">
      <div className="dashboard-hero-main">
        <div className="dashboard-kicker">School operations</div>
        <h1 className="dashboard-title">{title}</h1>
        <p className="dashboard-copy">{copy}</p>
        <div className="dashboard-hero-actions">{actions}</div>
      </div>

      <aside className="dashboard-hero-side">
        <div className="dashboard-date-card">
          <small>Today</small>
          <strong>{today}</strong>

          {/* Separator */}
          <div style={{
            margin: '14px 0 0',
            height: 1,
            background: 'rgba(255,255,255,0.1)',
          }} />

          {/* Attendance donut chart */}
          <TodayAttendanceSummary
            present={attendanceSummary?.present ?? 0}
            absent={attendanceSummary?.absent ?? 0}
            not_marked={attendanceSummary?.not_marked ?? 0}
            total={attendanceSummary?.total ?? 0}
          />
        </div>
      </aside>
    </section>
  )
}

// ── Small inline error fallback for a single panel ────────────────────────
// Used instead of blanking the entire dashboard when one query fails —
// the rest of the page (which may depend on different queries) still works.

function PanelError({ message = "Couldn't load this section.", onRetry }) {
  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 10,
      padding: '14px 12px', color: '#991b1b', background: '#fef2f2',
      borderRadius: 10, fontSize: 13, fontWeight: 600,
    }}>
      <Icons.errorIcon />
      <span style={{ flex: 1 }}>{message}</span>
      {onRetry && (
        <button className="btn btn-secondary btn-sm" onClick={onRetry}>Retry</button>
      )}
    </div>
  )
}

// ── Teacher Dashboard ─────────────────────────────────────────────────────

function TeacherDashboard({ today }) {
  const authUser = getAuthUser()
  const { selectedYearId, selectedYear } = useAcademicYear()
  const todayIso = new Date().toISOString().slice(0, 10)
  const classesQuery = useQuery({
    queryKey: ['classes', selectedYearId],
    enabled: Boolean(selectedYearId),
    queryFn: async () => {
      const r = await setupAPI.getClasses(selectedYearId)
      return r.data || []
    },
  })
  const classes = classesQuery.data || []
  const loadingClasses = classesQuery.isLoading
  const currentYearId = selectedYearId

  const classTeacherClassIds = authUser?.classTeacherClassIds || []
  const subjectAssignments = authUser?.subjectAssignments || []
  const assignedClassIds = authUser?.assignedClassIds || []
  const uniqueSubjectClasses = [...new Set(subjectAssignments.map(a => a.class_id))]

  const classLabel = (id) => {
    const cls = classes.find(c => c.id === id)
    if (!cls) return `Class ${id}`
    return `Class ${cls.name}${cls.division ? ` - ${cls.division}` : ''}`
  }

  const attendanceQuery = useQuery({
    queryKey: ['teacher-today-attendance', classTeacherClassIds, todayIso, currentYearId],
    enabled: Boolean(currentYearId) && classTeacherClassIds.length > 0,
    queryFn: async () => {
      const rows = await Promise.all(classTeacherClassIds.map(async classId => {
        const r = await attendanceAPI.getDaily(classId, todayIso)
        const roster = r.data || []
        const unmarked = roster.filter(s => !s.status || s.status === 'UNMARKED').length
        return { classId, total: roster.length, unmarked }
      }))
      return rows
    },
    staleTime: 60_000,
  })

  const marksProgressQuery = useQuery({
    queryKey: ['teacher-marks-progress', uniqueSubjectClasses, currentYearId],
    enabled: !!currentYearId && uniqueSubjectClasses.length > 0,
    queryFn: async () => {
      const rows = await Promise.all(uniqueSubjectClasses.slice(0, 6).map(async classId => {
        const examsRes = await marksAPI.getExams({ class_id: classId, academic_year_id: currentYearId })
        const latestExam = (examsRes.data || [])[0]
        if (!latestExam) return { classId, status: 'no-exam' }
        const gridRes = await marksAPI.getMarksEntry(latestExam.id, classId)
        const grid = gridRes.data
        const teacherSubjectIds = subjectAssignments
          .filter(assignment => Number(assignment.class_id) === Number(classId))
          .map(assignment => Number(assignment.subject_id))
        const subjects = (grid.subjects || []).filter(subject => teacherSubjectIds.includes(Number(subject.id)))
        let entered = 0
        let total = 0
        ;(grid.students || []).forEach(student => {
          subjects.forEach(subject => {
            total += 1
            const marks = student.marks?.[subject.id]
            if (marks?.is_absent || marks?.theory !== null || marks?.practical !== null) entered += 1
          })
        })
        return { classId, status: 'ready', examName: latestExam.name, entered, total }
      }))
      return rows
    },
    staleTime: 2 * 60_000,
  })

  const actions = [
    ...(classTeacherClassIds.length ? [{ label: 'Mark Attendance', to: '/attendance', color: '#0f766e', icon: ICONS.clock }] : []),
    ...(subjectAssignments.length ? [{ label: 'Enter Marks', to: '/marks', color: '#0891b2', icon: ICONS.marks }] : []),
    { label: 'View Students', to: '/students', color: 'var(--brand-600)', icon: ICONS.students },
    { label: 'Reports', to: '/reports', color: '#b45309', icon: ICONS.report },
  ]

  return (
    <div>
      <Hero
        title={`Good day${authUser?.name ? `, ${authUser.name.split(' ')[0]}` : ''}.`}
        copy={`Your assigned classes, attendance responsibilities, and marks workflows are organized for ${selectedYear?.label || 'the selected academic year'}.`}
        today={today}
        actions={<ActionTiles actions={actions} />}
        attendanceSummary={null}
      />

      <div className="metric-grid" style={{ marginBottom: 16 }}>
        <MetricCard label="Assigned Classes" value={assignedClassIds.length} sub="Classes you can view" color="var(--brand-600)" icon={ICONS.students} loading={loadingClasses} />
        <MetricCard label="Class Teacher" value={classTeacherClassIds.length} sub="Attendance control" color="#0f766e" icon={ICONS.clock} loading={loadingClasses} />
        <MetricCard label="Subject Assignments" value={subjectAssignments.length} sub={`${uniqueSubjectClasses.length} class${uniqueSubjectClasses.length === 1 ? '' : 'es'}`} color="#0891b2" icon={ICONS.marks} loading={loadingClasses} />
      </div>

      <div className="dashboard-grid">
        <SectionPanel title="Today's Attendance" subtitle="Start here before the day gets noisy">
          {attendanceQuery.isError ? (
            <PanelError onRetry={() => attendanceQuery.refetch()} />
          ) : attendanceQuery.isLoading ? (
            <div style={{ display: 'grid', gap: 12 }}>{[1, 2].map(i => <Skeleton key={i} height="18px" width={`${76 + i * 5}%`} />)}</div>
          ) : classTeacherClassIds.length === 0 ? (
            <EmptyState icon={ICONS.clock} title="No attendance assignment" description="Attendance controls appear after admin assigns you as class teacher." />
          ) : (
            (attendanceQuery.data || []).map(row => (
              <div key={row.classId} className="list-row">
                <div>
                  <div className="list-row-title">{classLabel(row.classId)}</div>
                  <div className="list-row-meta">
                    {row.unmarked === 0 ? `${row.total} students marked today` : `${row.unmarked} of ${row.total} students unmarked`}
                  </div>
                </div>
                <Link to="/attendance" className={`btn btn-sm ${row.unmarked === 0 ? 'btn-secondary' : 'btn-primary'}`}>
                  {row.unmarked === 0 ? 'Review' : 'Mark Now'}
                </Link>
              </div>
            ))
          )}
        </SectionPanel>

        <SectionPanel title="Marks Pending" subtitle="Latest exam progress for your assigned subjects">
          {marksProgressQuery.isError ? (
            <PanelError onRetry={() => marksProgressQuery.refetch()} />
          ) : marksProgressQuery.isLoading ? (
            <div style={{ display: 'grid', gap: 12 }}>{[1, 2].map(i => <Skeleton key={i} height="18px" width={`${70 + i * 8}%`} />)}</div>
          ) : subjectAssignments.length === 0 ? (
            <EmptyState icon={ICONS.marks} title="No marks assignment" description="Marks entry appears after admin assigns subjects to you." />
          ) : (
            (marksProgressQuery.data || []).map(row => (
              <div key={row.classId} className="list-row">
                <div>
                  <div className="list-row-title">{classLabel(row.classId)}</div>
                  <div className="list-row-meta">
                    {row.status === 'no-exam' ? 'No exam created yet' : `${row.examName} · ${row.entered}/${row.total} entered`}
                  </div>
                </div>
                <Link to="/marks" className="btn btn-secondary btn-sm">{row.status === 'no-exam' ? 'Open' : 'Continue'}</Link>
              </div>
            ))
          )}
        </SectionPanel>
      </div>

      <div className="dashboard-grid" style={{ marginTop: 16 }}>
        <SectionPanel title="Attendance Classes" subtitle="Classes where you can mark daily attendance">
          {loadingClasses ? (
            <div style={{ display: 'grid', gap: 12 }}>{[1, 2, 3].map(i => <Skeleton key={i} height="16px" width={`${70 + i * 6}%`} />)}</div>
          ) : classTeacherClassIds.length === 0 ? (
            <EmptyState icon={ICONS.clock} title="No attendance assignment" description="Attendance controls appear after admin assigns you as class teacher." />
          ) : (
            classTeacherClassIds.map(id => (
              <div key={id} className="list-row">
                <div>
                  <div className="list-row-title">{classLabel(id)}</div>
                  <div className="list-row-meta">Daily attendance workflow</div>
                </div>
                <Link to="/attendance" className="btn btn-secondary btn-sm">Open</Link>
              </div>
            ))
          )}
        </SectionPanel>

        <SectionPanel title="Marks Assignments" subtitle="Subject coverage by class">
          {loadingClasses ? (
            <div style={{ display: 'grid', gap: 12 }}>{[1, 2, 3].map(i => <Skeleton key={i} height="16px" width={`${68 + i * 7}%`} />)}</div>
          ) : subjectAssignments.length === 0 ? (
            <EmptyState icon={ICONS.marks} title="No marks assignment" description="Marks entry appears after admin assigns subjects to you." />
          ) : (
            uniqueSubjectClasses.map(id => {
              const count = subjectAssignments.filter(a => a.class_id === id).length
              return (
                <div key={id} className="list-row">
                  <div>
                    <div className="list-row-title">{classLabel(id)}</div>
                    <div className="list-row-meta">{count} subject{count === 1 ? '' : 's'}</div>
                  </div>
                  <Link to="/marks" className="btn btn-secondary btn-sm">Open</Link>
                </div>
              )
            })
          )}
        </SectionPanel>
      </div>
    </div>
  )
}

// ── Admin Dashboard ───────────────────────────────────────────────────────

export default function Dashboard() {
  const authUser = getAuthUser()
  const isTeacher = authUser?.role === 'teacher'
  const { selectedYearId, selectedYear } = useAcademicYear()
  const [selectedExamName, setSelectedExamName] = useState(null)
  const [classAttendancePeriod, setClassAttendancePeriod] = useState('today')

  // 1. Fetch main dashboard stats
  const statsQuery = useQuery({
    queryKey: ['dashboard-stats', selectedYearId],
    enabled: !isTeacher && Boolean(selectedYearId),
    queryFn: async () => {
      const r = await attendanceAPI.getDashboardStats(selectedYearId)
      return r.data
    },
    staleTime: 20_000,
  })
  const stats = statsQuery.data

  // 2. Fetch teacher count dynamically via role counts
  const teachersQuery = useQuery({
    queryKey: ['admin-teachers-count', selectedYearId],
    enabled: !isTeacher && Boolean(selectedYearId),
    queryFn: async () => {
      const r = await adminAPI.listUsers({ page: 1, page_size: 1 })
      return r.data?.role_counts?.teacher || 1
    },
    staleTime: 60_000,
  })
  const teacherCount = teachersQuery.data ?? 1

  // 3. Fetch deduplicated exam names (one per exam type, not per class)
  const examNamesQuery = useQuery({
    queryKey: ['dashboard-exam-names', selectedYearId],
    enabled: !isTeacher && Boolean(selectedYearId),
    queryFn: async () => {
      const r = await marksAPI.getExamNames({ academic_year_id: selectedYearId })
      return r.data || []
    },
    staleTime: 60_000,
  })
  const examNames = examNamesQuery.data || []
  const activeExamName = selectedExamName || examNames[0] || null

  // 4. Fetch class performance for the selected exam name (all classes, one request)
  const classPerfQuery = useQuery({
    queryKey: ['dashboard-class-perf', selectedYearId, activeExamName],
    enabled: !isTeacher && Boolean(selectedYearId) && Boolean(activeExamName),
    queryFn: async () => {
      const r = await analyticsAPI.classPerformance({
        academic_year_id: selectedYearId,
        exam_name: activeExamName,
      })
      return r.data
    },
    staleTime: 60_000,
  })

  // Build display list from real API data — no hardcoded fallbacks
  const combinedPerformance = useMemo(() => {
    const classes = classPerfQuery.data?.classes
    if (!classes || classes.length === 0) return []

    return classes.map((item, idx) => {
      let displayName = item.class_name
      if (/^\d+$/.test(displayName)) {
        displayName = `Class ${displayName}`
      } else if (/^(nursery|lkg|ukg)$/i.test(displayName)) {
        displayName = displayName.charAt(0).toUpperCase() + displayName.slice(1).toLowerCase()
        if (displayName.toLowerCase() === 'nursery') displayName = 'Nursery'
      }
      return {
        name: displayName,
        value: item.avg_percentage,
        color: ['#3b82f6', '#60a5fa', '#10b981', '#f59e0b', '#8b5cf6'][idx % 5],
      }
    })
  }, [classPerfQuery.data])

  // Real school average from API — show '—' while loading or no data
  const realAvgMarks = useMemo(() => {
    if (classPerfQuery.isLoading) return '…'
    if (classPerfQuery.data?.school_average != null) {
      return `${classPerfQuery.data.school_average}%`
    }
    return '—'
  }, [classPerfQuery.data, classPerfQuery.isLoading])

  // Top performer class from API
  const topPerformerClass = useMemo(() => {
    const top = classPerfQuery.data?.top_class
    return { name: top ?? '—', value: null }
  }, [classPerfQuery.data])


  // 5. Fetch action queue / notification counts
  const actionQueueQuery = useQuery({
    queryKey: ['admin-action-queue', selectedYearId],
    enabled: !isTeacher && Boolean(selectedYearId),
    queryFn: async () => {
      const [corrections, otpFailures] = await Promise.all([
        adminAPI.listCorrectionRequests({ status: 'pending' }).catch(() => ({ data: [] })),
        adminAPI.getOtpFailures({ status: 'failed', limit: 5 }).catch(() => ({ data: { total: 0 } })),
      ])
      const items = []
      const correctionCount = corrections.data?.length || corrections.data?.items?.length || 0
      if (correctionCount > 0) {
        items.push({ severity: 'warning', label: `${correctionCount} profile correction${correctionCount === 1 ? '' : 's'} pending approval`, href: '/admin/users?tab=corrections', action: 'Review' })
      }
      const failureCount = otpFailures.data?.total || otpFailures.data?.length || 0
      if (failureCount > 0) {
        items.push({ severity: 'error', label: `${failureCount} parent/student activation email${failureCount === 1 ? '' : 's'} failed`, href: '/admin/users?tab=portal', action: 'Check' })
      }
      if ((stats?.defaulter_count || 0) > 0) {
        items.push({ severity: 'danger', label: `${stats.defaulter_count} fee defaulter${stats.defaulter_count === 1 ? '' : 's'} need follow-up`, href: '/fees/defaulters', action: 'Open' })
      }
      return {
        items,
        corrections: correctionCount,
        defaulters: stats?.defaulter_count || 0
      }
    },
    refetchInterval: 5 * 60 * 1000,
  })

  const loading = !isTeacher && (statsQuery.isLoading || statsQuery.isFetching)

  const today = new Date().toLocaleDateString('en-IN', {
    weekday: 'long', year: 'numeric', month: 'long', day: 'numeric',
  })


  // 7. Compute class list for attendance widget (academically sorted)
  const attendanceClassNames = useMemo(() => {
    const names = (stats?.class_counts || []).map(c => {
      const n = c.class_name
      if (/^\d+$/.test(n)) return `Class ${n}`
      const low = n.toLowerCase()
      if (low === 'nursery') return 'Nursery'
      if (low === 'lkg') return 'LKG'
      if (low === 'ukg') return 'UKG'
      return n
    })
    return sortClasses(names, c => c)
  }, [stats])

  // 8. Fetch per-class attendance trends — ONE batched request for all
  // classes instead of firing one analyticsAPI.attendanceTrends() call per
  // class in parallel (was up to 13 requests for 13 classes).
  const classAttendanceQuery = useQuery({
    queryKey: ['dashboard-class-attendance-batch', selectedYearId, attendanceClassNames],
    enabled: !isTeacher && Boolean(selectedYearId) && attendanceClassNames.length > 0,
    queryFn: async () => {
      // Batch endpoint expects raw DB class names (no "Class " prefix).
      const rawNames = attendanceClassNames.map(n => n.replace(/^Class\s+/i, '').toLowerCase())
      const r = await analyticsAPI.attendanceTrendsBatch(rawNames)
      const byRawName = r.data || {}
      // Re-attach the display name for each raw name, preserving sort order.
      return attendanceClassNames.map((displayName, i) => ({
        displayName,
        days: byRawName[rawNames[i]] || [],
      }))
    },
    staleTime: 2 * 60_000,
  })

  // Compute per-class attendance % for the selected period
  const classAttendanceRows = useMemo(() => {
    const raw = classAttendanceQuery.data || []
    return raw.map(({ displayName, days }) => {
      let pct = null
      if (days.length > 0) {
        if (classAttendancePeriod === 'today') {
          // Last day in the 7-day window
          const today = days[days.length - 1]
          pct = today?.attendance_pct ?? null
        } else if (classAttendancePeriod === 'yesterday') {
          const yesterday = days[days.length - 2]
          pct = yesterday?.attendance_pct ?? null
        } else if (classAttendancePeriod === 'last7') {
          const valid = days.filter(d => d.attendance_pct != null)
          pct = valid.length > 0
            ? Math.round(valid.reduce((s, d) => s + d.attendance_pct, 0) / valid.length * 10) / 10
            : null
        }
      }
      const color = pct == null ? '#94a3b8'
        : pct >= 90 ? '#10b981'
        : pct >= 75 ? '#3b82f6'
        : pct >= 60 ? '#f59e0b'
        : '#ef4444'
      return { name: displayName, pct, color }
    })
  }, [classAttendanceQuery.data, classAttendancePeriod])

  // School-wide attendance from stats
  const schoolAttendanceSummary = useMemo(() => {
    const s = stats?.attendance_summary
    return {
      present: s?.present ?? 0,
      total: s?.total ?? 0,
      pct: s?.total > 0 ? Math.round((s.present / s.total) * 1000) / 10 : 0,
    }
  }, [stats])

  // Best and lowest class from classAttendanceRows
  const { bestClass, lowestClass } = useMemo(() => {
    const withData = classAttendanceRows.filter(r => r.pct != null)
    if (withData.length === 0) return { bestClass: null, lowestClass: null }
    const sorted = [...withData].sort((a, b) => b.pct - a.pct)
    return { bestClass: sorted[0], lowestClass: sorted[sorted.length - 1] }
  }, [classAttendanceRows])

  // Recent Activity: payments + new students merged and sorted by actual
  // date (most recent first). Previously these were just concatenated —
  // payments always appeared above students regardless of which happened
  // more recently.
  const recentActivity = useMemo(() => {
    const payments = (stats?.recent_payments || []).map(p => ({ type: 'payment', ...p }))
    const students = (stats?.recent_students || []).map(s => ({ type: 'student', ...s }))
    return [...payments, ...students].sort((a, b) => {
      const da = a.date ? new Date(a.date).getTime() : 0
      const db = b.date ? new Date(b.date).getTime() : 0
      return db - da
    })
  }, [stats])

  if (isTeacher) return <TeacherDashboard today={today} />

  // Format collection into clean string (e.g. ₹4.8L or similar)
  const formatCollectedAmt = (amt) => {
    if (amt >= 100000) {
      return `₹${(amt / 100000).toFixed(1)}L`
    }
    return formatINR(amt)
  }

  const collectedVal = stats?.fees_this_year ?? 0

  // Quick actions — badges only shown when backed by real query data.
  // (Previously this list had hardcoded "+2", "+11%", and "3 new" badges
  // that never changed regardless of actual activity — removed rather than
  // left showing numbers that don't reflect reality.)
  const quickActionsList = [
    {
      label: "Today's Work",
      to: "/admin/users?tab=corrections",
      colorClass: "purple",
      icon: (
        <svg width="28" height="28" fill="none" stroke="currentColor" strokeWidth="2.2" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4" />
        </svg>
      ),
      badge: actionQueueQuery.data?.corrections > 0 ? `${actionQueueQuery.data.corrections} pending` : null
    },
    {
      label: "Students",
      to: "/students",
      colorClass: "purple",
      icon: (
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M22 10v6M2 10l10-5 10 5-10 5z"/>
          <path d="M6 12v5c0 2 2 3 6 3s6-1 6-3v-5"/>
        </svg>
      )
    },
    {
      label: "Fees",
      to: "/fees/defaulters",
      colorClass: "green",
      icon: (
        <svg width="28" height="28" fill="none" stroke="currentColor" strokeWidth="2.2" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M12 8c-1.657 0-3 .895-3 2s1.343 2 3 2 3 .895 3 2-1.343 2-3 2m0-8c1.11 0 2.08.402 2.599 1M12 8V7m0 1v8m0 0v1m0-1c-1.11 0-2.08-.402-2.599-1M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
        </svg>
      ),
      badge: actionQueueQuery.data?.defaulters > 0 ? `${actionQueueQuery.data.defaulters} due` : null
    },
    {
      label: "Marks",
      to: "/marks",
      colorClass: "orange",
      icon: (
        <svg width="28" height="28" fill="none" stroke="currentColor" strokeWidth="2.2" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
        </svg>
      )
    },
    {
      label: "Reports",
      to: "/reports",
      colorClass: "blue",
      icon: (
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <line x1="18" y1="20" x2="18" y2="10"/>
          <line x1="12" y1="20" x2="12" y2="4"/>
          <line x1="6" y1="20" x2="6" y2="14"/>
        </svg>
      )
    },
    {
      label: "Year End",
      to: "/yearend",
      colorClass: "purple",
      icon: (
        <svg width="28" height="28" fill="none" stroke="currentColor" strokeWidth="2.2" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
          <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
        </svg>
      )
    },
    {
      label: "Schedule",
      to: "/yearend",
      colorClass: "cyan",
      icon: (
        <svg width="28" height="28" fill="none" stroke="currentColor" strokeWidth="2.2" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z" />
        </svg>
      )
    },
    {
      label: "Messages",
      to: "/admin/notifications",
      colorClass: "rose",
      icon: (
        <svg width="28" height="28" fill="none" stroke="currentColor" strokeWidth="2.2" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z" />
        </svg>
      )
      // No badge — the previous "3 new" here was a hardcoded placeholder,
      // not backed by any query. Wire this to a real unread-count once
      // notificationAPI exposes one (e.g. notificationAPI.list({ status: 'unread' })).
    }
  ]

  return (
    <div className="page-enter" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>

      {/* 1. Top KPI Row — 3 cards */}
      <div className="premium-kpi-grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)' }}>

        {/* KPI 1: Students Attendance */}
        <div className="premium-kpi-card" style={{ justifyContent: 'space-between' }}>
          <div className="premium-kpi-card-header">
            <div className="premium-kpi-icon-wrapper" style={{ background: '#f0fdf4', color: '#10b981' }}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M22 10v6M2 10l10-5 10 5-10 5z"/>
                <path d="M6 12v5c0 2 2 3 6 3s6-1 6-3v-5"/>
              </svg>
            </div>
            {loading ? null : (
              <span className={`premium-trend-badge ${schoolAttendanceSummary.pct >= 85 ? 'up' : 'down'}`}>
                {schoolAttendanceSummary.pct}%
              </span>
            )}
          </div>
          <div className="premium-kpi-body" style={{ gap: 6 }}>
            <span className="premium-kpi-label" style={{ fontWeight: 700, fontSize: 12, textTransform: 'uppercase', letterSpacing: '0.05em' }}>Students Attendance</span>
            {statsQuery.isError ? (
              <PanelError message="Attendance data unavailable." onRetry={() => statsQuery.refetch()} />
            ) : loading ? (
              <div style={{ height: 8, background: '#f1f5f9', borderRadius: 9999, marginTop: 4 }} />
            ) : (
              <>
                {/* Progress bar */}
                <div className="att-kpi-bar-track">
                  <div
                    className="att-kpi-bar-fill"
                    style={{
                      width: `${schoolAttendanceSummary.total > 0 ? (schoolAttendanceSummary.present / schoolAttendanceSummary.total) * 100 : 0}%`,
                      background: schoolAttendanceSummary.pct >= 85 ? '#10b981' : schoolAttendanceSummary.pct >= 70 ? '#3b82f6' : '#f59e0b',
                    }}
                  />
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
                  <span style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text-secondary)' }}>
                    {schoolAttendanceSummary.present.toLocaleString()} / {schoolAttendanceSummary.total.toLocaleString()} Students
                  </span>
                  <span style={{ fontSize: 12, fontWeight: 700, color: schoolAttendanceSummary.pct >= 85 ? '#10b981' : schoolAttendanceSummary.pct >= 70 ? '#3b82f6' : '#f59e0b' }}>
                    {schoolAttendanceSummary.pct}% Present
                  </span>
                </div>
              </>
            )}
          </div>
        </div>

        {/* KPI 2: Total Teachers */}
        <div className="premium-kpi-card">
          <div className="premium-kpi-card-header">
            <div className="premium-kpi-icon-wrapper purple">
              <Icons.teachers />
            </div>
            {/* No trend badge — there is no historical snapshot to diff
                against, so a "+2" here would be fabricated. */}
          </div>
          <div className="premium-kpi-body">
            <span className="premium-kpi-number">
              {teachersQuery.isError ? '—' : teachersQuery.isLoading ? '...' : teacherCount}
            </span>
            <span className="premium-kpi-label">Total Teachers</span>
          </div>
        </div>

        {/* KPI 3: Fees Collected */}
        <div className="premium-kpi-card">
          <div className="premium-kpi-card-header">
            <div className="premium-kpi-icon-wrapper green">
              <Icons.fees />
            </div>
            {/* No trend badge — see Total Teachers note above; "+11%" was
                not computed from any query. */}
          </div>
          <div className="premium-kpi-body">
            <span className="premium-kpi-number">
              {statsQuery.isError ? '—' : loading ? '...' : formatCollectedAmt(collectedVal)}
            </span>
            <span className="premium-kpi-label">Fees Collected</span>
          </div>
        </div>

      </div>

      {/* 2. Interactive Analytics Row */}
      <div className="premium-dashboard-row">

        {/* Today's Attendance Performance Card */}
        <div className="premium-card" style={{ display: 'flex', flexDirection: 'column' }}>
          <div className="premium-card-header" style={{ marginBottom: 12 }}>
            <div>
              <h2 className="premium-card-title">Today's Attendance Performance</h2>
              <p className="premium-card-subtitle">
                {classAttendancePeriod === 'today' ? 'Today · Per class' :
                 classAttendancePeriod === 'yesterday' ? 'Yesterday · Per class' :
                 classAttendancePeriod === 'last7' ? 'Last 7 days average' : 'Live'}
              </p>
            </div>
            <select
              className="input"
              style={{ width: 'auto', fontSize: 12, padding: '4px 8px', height: 'auto', minHeight: 'auto' }}
              value={classAttendancePeriod}
              onChange={e => setClassAttendancePeriod(e.target.value)}
            >
              <option value="today">Today</option>
              <option value="yesterday">Yesterday</option>
              <option value="last7">Last 7 Days</option>
            </select>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', flexGrow: 1 }}>
            {/* Scrollable class list */}
            <div style={{ maxHeight: '280px', overflowY: 'auto', paddingRight: 4, display: 'flex', flexDirection: 'column', gap: 10 }}>
              {classAttendanceQuery.isError ? (
                <PanelError onRetry={() => classAttendanceQuery.refetch()} />
              ) : classAttendanceQuery.isLoading ? (
                [1,2,3,4,5].map(i => <div key={i} style={{ height: 18, background: '#f1f5f9', borderRadius: 4 }} />)
              ) : classAttendanceRows.length === 0 ? (
                <EmptyState icon={ICONS.clock} title="No attendance data" description="Mark attendance to see class-wise performance." />
              ) : (
                classAttendanceRows.map(row => (
                  <div key={row.name} className="class-perf-row" style={{ margin: 0 }}>
                    <span className="class-perf-name" style={{ fontSize: 13, width: 70 }}>{row.name}</span>
                    <div className="class-perf-bar-wrapper" style={{ height: 7 }}>
                      <div
                        className="class-perf-bar-fill"
                        style={{
                          width: row.pct != null ? `${row.pct}%` : '0%',
                          backgroundColor: row.color,
                        }}
                      />
                    </div>
                    <span className="class-perf-value" style={{ fontSize: 12.5, width: 40, color: row.pct != null ? row.color : 'var(--text-tertiary)' }}>
                      {row.pct != null ? `${row.pct}%` : '—'}
                    </span>
                  </div>
                ))
              )}
            </div>

            {/* Summary callouts */}
            <div className="perf-callouts" style={{ marginTop: 14, gap: 10, gridTemplateColumns: 'repeat(3, 1fr)' }}>
              <div className="perf-callout-box" style={{ background: '#eff6ff', color: '#1e40af', padding: 10, borderRadius: 10 }}>
                <span className="perf-callout-value" style={{ fontSize: 16 }}>
                  {loading ? '…' : `${schoolAttendanceSummary.pct}%`}
                </span>
                <span className="perf-callout-label" style={{ fontSize: 10 }}>Overall</span>
              </div>
              <div className="perf-callout-box green" style={{ padding: 10, borderRadius: 10 }}>
                <span className="perf-callout-value" style={{ fontSize: 14, lineHeight: 1.2 }}>
                  {classAttendanceQuery.isLoading ? '…' : (bestClass?.name ?? '—')}
                </span>
                <span className="perf-callout-label" style={{ fontSize: 10 }}>
                  Best {bestClass?.pct != null ? `· ${bestClass.pct}%` : ''}
                </span>
              </div>
              <div className="perf-callout-box" style={{ background: '#fef2f2', color: '#991b1b', padding: 10, borderRadius: 10 }}>
                <span className="perf-callout-value" style={{ fontSize: 14, lineHeight: 1.2 }}>
                  {classAttendanceQuery.isLoading ? '…' : (lowestClass?.name ?? '—')}
                </span>
                <span className="perf-callout-label" style={{ fontSize: 10, opacity: 0.8 }}>
                  Lowest {lowestClass?.pct != null ? `· ${lowestClass.pct}%` : ''}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Recent Activity Feed */}
        <div className="premium-card" style={{ display: 'flex', flexDirection: 'column' }}>
          <div className="premium-card-header" style={{ marginBottom: 12 }}>
            <div>
              <h2 className="premium-card-title">Recent Activity</h2>
              <p className="premium-card-subtitle">Payments &amp; new admissions</p>
            </div>
            <div style={{
              width: 8, height: 8, borderRadius: '50%', background: '#10b981',
              boxShadow: '0 0 0 3px #dcfce7',
            }} />
          </div>
          <div style={{ maxHeight: '280px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 2 }}>
            {statsQuery.isError ? (
              <PanelError onRetry={() => statsQuery.refetch()} />
            ) : loading ? (
              [1,2,3,4,5,6].map(i => (
                <div key={i} style={{ height: 52, background: '#f8fafc', borderRadius: 8, marginBottom: 4 }} />
              ))
            ) : recentActivity.length === 0 ? (
              <EmptyState icon={ICONS.clock} title="No recent activity" description="Activity appears as fees are collected and students are enrolled." />
            ) : (
              recentActivity.map((item, idx) => (
                <div key={`${item.type}-${item.receipt_number || item.student_id || idx}`} className="activity-item">
                  <div className={`activity-item-icon ${item.type === 'payment' ? 'green' : 'purple'}`}>
                    {item.type === 'payment' ? (
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                        <rect x="2" y="4" width="20" height="16" rx="2" ry="2"/>
                        <line x1="2" y1="10" x2="22" y2="10"/>
                      </svg>
                    ) : (
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                        <path d="M22 10v6M2 10l10-5 10 5-10 5z"/>
                        <path d="M6 12v5c0 2 2 3 6 3s6-1 6-3v-5"/>
                      </svg>
                    )}
                  </div>
                  <div className="activity-item-body">
                    <span className="activity-item-action">
                      {item.type === 'payment'
                        ? <><strong>{formatINR(item.amount)}</strong> received · {item.mode || 'Payment'}</>
                        : <>New student: <strong>{item.name}</strong></>}
                    </span>
                    <span className="activity-item-time">
                      {item.date || (item.type === 'student' ? 'Recently enrolled' : '')}
                    </span>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

      </div>

      {/* 3. Quick Actions */}
      <div className="premium-card" style={{ padding: 14 }}>
        <div className="premium-card-header" style={{ marginBottom: 12 }}>
          <h2 className="premium-card-title">Quick Actions</h2>
          <span style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text-tertiary)' }}>{today}</span>
        </div>
        <div className="actions-grid-premium">
          {quickActionsList.map((action) => (
            <Link key={action.label} to={action.to} className="action-card-premium">
              {action.badge && <span className="action-card-badge">{action.badge}</span>}
              <div className={`action-card-icon-circle ${action.colorClass}`}>
                {action.icon}
              </div>
              <span className="action-card-label-premium">{action.label}</span>
            </Link>
          ))}
        </div>
      </div>

      {/* Action Queue — pending items needing attention, shown with icon +
          colour per severity so priority isn't conveyed by colour alone. */}
      {actionQueueQuery.isError ? (
        <SectionPanel title="Action Queue" subtitle="Items needing your attention">
          <PanelError onRetry={() => actionQueueQuery.refetch()} />
        </SectionPanel>
      ) : (actionQueueQuery.data?.items?.length > 0) && (
        <SectionPanel title="Action Queue" subtitle="Items needing your attention">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {actionQueueQuery.data.items.map((item, idx) => {
              const meta = SEVERITY_META[item.severity] || SEVERITY_META.info
              return (
                <div
                  key={idx}
                  className="list-row"
                  style={{ borderLeft: `3px solid ${meta.border}`, paddingLeft: 10 }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <span style={{ color: meta.border, display: 'flex' }}>{meta.icon}</span>
                    <div className="list-row-title">{item.label}</div>
                  </div>
                  <Link to={item.href} className="btn btn-secondary btn-sm">{item.action}</Link>
                </div>
              )
            })}
          </div>
        </SectionPanel>
      )}
    </div>
  )
}
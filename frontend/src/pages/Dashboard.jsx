import { Link } from 'react-router-dom'
import { memo, useState, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip as RechartsTooltip,
  ReferenceLine, ReferenceArea, ResponsiveContainer,
} from 'recharts'
import { adminAPI, attendanceAPI, extractError, formatINR, setupAPI, analyticsAPI } from '../services/api'
import { getAuthUser } from '../services/auth'
import { EmptyState, MetricCard, SectionPanel, Skeleton } from '../components/UI'
import { useAcademicYear } from '../contexts/academicYearContext'
import TodayAttendanceSummary from '../components/TodayAttendanceSummary'
// Admin dashboard charts remain CSS-only (untouched). Teacher dashboard's
// weekly attendance chart below uses recharts.


// Academic order: Nursery → LKG → Balvatika → Class 1 → Class 2 ... → Class 10
const ACADEMIC_ORDER = [
  'nursery', 'lkg', 'balvatika',
  '1', '2', '3', '4', '5', '6', '7', '8', '9', '10'
];

function getAcademicOrderIndex(className) {
  if (!className) return 999;
  let cleanName = className.toString().trim().replace(/^(Class\s+)/i, '').toLowerCase();
  const idx = ACADEMIC_ORDER.indexOf(cleanName);
  return idx !== -1 ? idx : 999;
}

function sortClasses(classes, getName = (c) => c) {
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

// ── Weekly attendance chart (recharts) — teacher dashboard only ──────────

function weeklyAttendanceColor(pct) {
  if (pct == null) return '#94a3b8'
  if (pct >= 90) return '#10b981'
  if (pct >= 75) return '#3b82f6'
  if (pct >= 60) return '#f59e0b'
  return '#ef4444'
}

function WeeklyAttendanceTooltip({ active, payload }) {
  if (!active || !payload || !payload.length) return null
  const point = payload[0].payload
  return (
    <div style={{
      background: '#0f172a', color: '#fff', borderRadius: 8,
      padding: '8px 12px', fontSize: 12.5, fontWeight: 600,
      boxShadow: '0 4px 12px rgba(0,0,0,0.25)',
    }}>
      <div style={{ marginBottom: 2 }}>{point.fullLabel}</div>
      <div style={{ color: weeklyAttendanceColor(point.pct), fontWeight: 700 }}>
        {point.pct != null ? `${point.pct}% present` : 'No data'}
      </div>
    </div>
  )
}

function WeeklyAttendanceDot(props) {
  const { cx, cy, payload, todayIso } = props
  if (cx == null || cy == null) return null
  const isToday = payload.date === todayIso
  const color = weeklyAttendanceColor(payload.pct)
  return (
    <g>
      {isToday && (
        <circle cx={cx} cy={cy} r={10} fill={color} opacity={0.18}>
          <animate attributeName="r" values="8;12;8" dur="2s" repeatCount="indefinite" />
          <animate attributeName="opacity" values="0.25;0.05;0.25" dur="2s" repeatCount="indefinite" />
        </circle>
      )}
      <circle
        cx={cx} cy={cy}
        r={isToday ? 5.5 : 4}
        fill={payload.pct != null ? color : '#cbd5e1'}
        stroke="#fff"
        strokeWidth={2}
      />
    </g>
  )
}

function WeeklyAttendanceChart({ data, isLoading, isError, onRetry, classLabel, todayIso, referenceValue = 75 }) {
  const chartData = useMemo(() => {
    return (data || []).map(day => ({
      date: day.date,
      weekday: new Date(day.date).toLocaleDateString('en-US', { weekday: 'short' }),
      fullLabel: new Date(day.date).toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' }),
      pct: day.attendance_pct ?? null,
    }))
  }, [data])

  const validPts = chartData.filter(d => d.pct != null)
  const weeklyAvg = validPts.length
    ? Math.round((validPts.reduce((s, d) => s + d.pct, 0) / validPts.length) * 10) / 10
    : null
  const bestDay = validPts.length ? validPts.reduce((a, b) => (b.pct > a.pct ? b : a)) : null
  const worstDay = validPts.length ? validPts.reduce((a, b) => (b.pct < a.pct ? b : a)) : null

  // Contiguous runs of days with no attendance marked at all — rendered as
  // a shaded "Not marked yet" band instead of just leaving blank chart
  // space, which otherwise reads as a rendering bug rather than "no data".
  const noDataRuns = useMemo(() => {
    const runs = []
    let start = null
    chartData.forEach((d, i) => {
      if (d.pct == null) {
        if (start == null) start = i
      } else if (start != null) {
        runs.push([start, i - 1])
        start = null
      }
    })
    if (start != null) runs.push([start, chartData.length - 1])
    return runs
  }, [chartData])

  return (
    <div className="premium-card" style={{ display: 'flex', flexDirection: 'column' }}>
      <div className="premium-card-header" style={{ marginBottom: 8, flexWrap: 'wrap', gap: 8 }}>
        <div>
          <h2 className="premium-card-title">Weekly Attendance</h2>
          <p className="premium-card-subtitle">7-day history for {classLabel}</p>
        </div>
        <div className="td-legend">
          {[['\u226590%', '#10b981'], ['\u226575%', '#3b82f6'], ['\u226560%', '#f59e0b'], ['<60%', '#ef4444']].map(([label, color]) => (
            <span key={label} style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 11, fontWeight: 600, color }}>
              <span style={{ width: 9, height: 9, borderRadius: 2, background: color, display: 'inline-block', flexShrink: 0 }} />
              {label}
            </span>
          ))}
        </div>
      </div>

      {/* Stat chips */}
      <div className="td-stat-chips" style={{ marginBottom: 10 }}>
        <div style={{ background: '#eff6ff', color: '#1e40af', padding: '8px 10px', borderRadius: 10, minWidth: 0 }}>
          <div style={{ fontSize: 15, fontWeight: 800, lineHeight: 1.2 }}>{weeklyAvg != null ? `${weeklyAvg}%` : '—'}</div>
          <div style={{ fontSize: 10, fontWeight: 600, opacity: 0.85 }}>Weekly Avg</div>
        </div>
        <div style={{ background: '#f0fdf4', color: '#166534', padding: '8px 10px', borderRadius: 10, minWidth: 0 }}>
          <div style={{ fontSize: 15, fontWeight: 800, lineHeight: 1.2 }}>{bestDay ? `${bestDay.pct}%` : '—'}</div>
          <div style={{ fontSize: 10, fontWeight: 600, opacity: 0.85 }}>Best{bestDay ? ` · ${bestDay.weekday}` : ''}</div>
        </div>
        <div style={{ background: '#fef2f2', color: '#991b1b', padding: '8px 10px', borderRadius: 10, minWidth: 0 }}>
          <div style={{ fontSize: 15, fontWeight: 800, lineHeight: 1.2 }}>{worstDay ? `${worstDay.pct}%` : '—'}</div>
          <div style={{ fontSize: 10, fontWeight: 600, opacity: 0.85 }}>Lowest{worstDay ? ` · ${worstDay.weekday}` : ''}</div>
        </div>
      </div>

      {isLoading ? (
        <div style={{ height: 220, display: 'flex', alignItems: 'flex-end', gap: 12, paddingLeft: 42 }}>
          {[1, 2, 3, 4, 5, 6, 7].map(i => (
            <div key={i} style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8, height: '100%' }}>
              <div className="skeleton" style={{ width: '100%', flex: 1, borderRadius: 12 }} />
              <div className="skeleton" style={{ width: 28, height: 10 }} />
            </div>
          ))}
        </div>
      ) : isError ? (
        <PanelError message="Failed to load trend" onRetry={onRetry} />
      ) : chartData.length === 0 ? (
        <EmptyState icon={ICONS.clock} title="No trend data" description="Mark attendance to see weekly history." />
      ) : (
        <div style={{ width: '100%', height: 220 }}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={chartData} margin={{ top: 14, right: 20, left: 6, bottom: 0 }}>
              <defs>
                <linearGradient id="weeklyAttendanceFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#3b82f6" stopOpacity={0.28} />
                  <stop offset="100%" stopColor="#3b82f6" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />

              {/* Shaded bands for days with no attendance marked at all —
                  makes it clear this is "not marked yet", not a bug. */}
              {noDataRuns.map(([s, e]) => (
                <ReferenceArea
                  key={`nodata-${chartData[s].date}-${chartData[e].date}`}
                  x1={chartData[s].weekday}
                  x2={chartData[e].weekday}
                  fill="#94a3b8"
                  fillOpacity={0.08}
                  stroke="none"
                  ifOverflow="visible"
                  label={{
                    value: e > s ? 'Not marked yet' : 'No data',
                    position: 'insideTop',
                    fontSize: 10.5,
                    fontWeight: 600,
                    fill: '#94a3b8',
                  }}
                />
              ))}

              <XAxis
                dataKey="weekday"
                tick={{ fontSize: 11.5, fontWeight: 600, fill: 'var(--text-tertiary)' }}
                axisLine={false}
                tickLine={false}
              />
              <YAxis
                domain={[0, 100]}
                ticks={[0, 25, 50, 75, 100]}
                tickFormatter={v => `${v}%`}
                tick={{ fontSize: 11, fill: 'var(--text-tertiary)' }}
                axisLine={false}
                tickLine={false}
                width={42}
              />
              <RechartsTooltip content={<WeeklyAttendanceTooltip />} />
              <ReferenceLine
                y={referenceValue}
                stroke="#94a3b8"
                strokeWidth={1.5}
                strokeDasharray="5 4"
                label={{ value: `Target ${referenceValue}%`, position: 'insideTopRight', fontSize: 10.5, fontWeight: 700, fill: '#64748b' }}
              />
              <Area
                type="monotone"
                dataKey="pct"
                stroke="#3b82f6"
                strokeWidth={3}
                fill="url(#weeklyAttendanceFill)"
                dot={<WeeklyAttendanceDot todayIso={todayIso} />}
                activeDot={{ r: 6, stroke: '#fff', strokeWidth: 2 }}
                isAnimationActive
                animationDuration={900}
                animationEasing="ease-out"
                connectNulls
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}

// ── Teacher Dashboard ─────────────────────────────────────────────────────

function TeacherDashboard({ today }) {
  const authUser = getAuthUser()
  const { selectedYearId } = useAcademicYear()
  const todayIso = new Date().toISOString().slice(0, 10)

  const classTeacherClassIds = authUser?.classTeacherClassIds || []
  const assignedClassId = classTeacherClassIds[0]

  // 1. Fetch class info (unconditional hook order; guarded by enabled)
  const classQuery = useQuery({
    queryKey: ['class-info', selectedYearId, assignedClassId],
    enabled: Boolean(selectedYearId) && Boolean(assignedClassId),
    queryFn: async () => {
      const r = await setupAPI.getClasses(selectedYearId)
      return (r.data || []).find(c => c.id === assignedClassId) || null
    },
    staleTime: 60_000,
  })

  // 2. Fetch today's attendance — derives total, present, absent, pct
  const attendanceQuery = useQuery({
    queryKey: ['teacher-today-attendance', assignedClassId, todayIso],
    enabled: Boolean(assignedClassId),
    queryFn: async () => {
      const r = await attendanceAPI.getDaily(assignedClassId, todayIso)
      const roster = r.data || []
      const present = roster.filter(s => s.status === 'P' || s.status === 'PRESENT' || s.status === 'LATE').length
      const absent  = roster.filter(s => s.status === 'A' || s.status === 'ABSENT').length
      const total   = roster.length
      const pct     = total > 0 ? Math.round((present / total) * 1000) / 10 : 0
      return { total, present, absent, pct }
    },
    staleTime: 60_000,
  })

  // 3. Fetch 7-day attendance trend
  const trendQuery = useQuery({
    queryKey: ['teacher-attendance-trend', assignedClassId],
    enabled: Boolean(assignedClassId),
    queryFn: async () => {
      const r = await analyticsAPI.attendanceTrends({ class_id: assignedClassId })
      return r.data || []
    },
    staleTime: 60_000,
  })

  const fallbackActions = [
    { label: 'Mark attendance', to: '/attendance', icon: ICONS.clock },
    { label: 'Enter marks', to: '/marks', icon: ICONS.marks },
    { label: 'View students', to: '/students', icon: ICONS.students },
    { label: 'Create homework', to: '/homework/new', icon: ICONS.report },
  ]

  if (!assignedClassId) {
    return (
      <div style={{ padding: '2rem', maxWidth: '900px', margin: '0 auto' }}>
        <EmptyState
          icon={ICONS.alert}
          title="No class assigned"
          description="You are not currently assigned as a class teacher for any class. The dashboard is scoped to your primary class assignment."
        />
        <div style={{ display: 'grid', gap: '1rem', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', marginTop: '2rem' }}>
          {fallbackActions.map(action => (
            <Link key={action.label} to={action.to} className="btn btn-secondary" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px', padding: '12px' }}>
              {action.icon}
              {action.label}
            </Link>
          ))}
        </div>
      </div>
    )
  }

  const className = classQuery.data?.name
  const classLabel = classQuery.isLoading ? '\u2026' : (className ? `Class ${className}` : 'Your Class')

  const attData  = attendanceQuery.data
  const attPct   = attData?.pct ?? 0
  const attColor = attPct >= 90 ? '#10b981' : attPct >= 75 ? '#3b82f6' : attPct >= 60 ? '#f59e0b' : '#ef4444'

  const quickActions = [
    { label: 'Attendance', to: '/attendance', colorClass: 'blue', icon: (
      <svg width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>
    )},
    { label: 'Marks', to: '/marks', colorClass: 'orange', icon: (
      <svg width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2.2" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z"/></svg>
    )},
    { label: 'Students', to: '/students', colorClass: 'purple', icon: (
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c0 2 2 3 6 3s6-1 6-3v-5"/></svg>
    )},
    { label: 'Homework', to: '/homework/new', colorClass: 'green', icon: (
      <svg width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2"/></svg>
    )},
    { label: 'Reports', to: '/reports', colorClass: 'cyan', icon: (
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>
    )},
  ]

  return (
    <div className="page-enter" style={{ display: 'flex', flexDirection: 'column', gap: 14, minWidth: 0, maxWidth: '100%', overflowX: 'hidden' }}>

      {/* Responsive rules scoped to the teacher dashboard only — collapses
          the 4-up KPI row and 5-up quick actions row on narrower screens
          instead of squishing columns until they overflow sideways. */}
      <style>{`
        .td-kpi-grid {
          display: grid;
          grid-template-columns: repeat(4, minmax(0, 1fr));
          gap: 12px;
        }
        .td-actions-grid {
          display: grid;
          grid-template-columns: repeat(5, minmax(0, 1fr));
          gap: 10px;
        }
        .td-stat-chips {
          display: grid;
          grid-template-columns: repeat(3, minmax(0, 1fr));
          gap: 8px;
        }
        .td-legend {
          display: flex;
          gap: 10px;
          flex-wrap: wrap;
        }
        @media (max-width: 900px) {
          .td-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
          .td-actions-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
        }
        @media (max-width: 560px) {
          .td-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
          .td-actions-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
          .td-stat-chips { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; }
        }
      `}</style>

      {/* Greeting strip */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 2, flexWrap: 'wrap', gap: 6 }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-tertiary)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Class Teacher</div>
          <h1 style={{ fontSize: 22, fontWeight: 800, color: 'var(--text-primary)', margin: '2px 0 0' }}>{classLabel}</h1>
        </div>
        <span style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text-tertiary)' }}>{today}</span>
      </div>

      {/* 1. KPI Cards — 4 cards, collapses to 2x2 on tablet/mobile */}
      <div className="premium-kpi-grid td-kpi-grid">

        {/* KPI 1: Attendance % with progress bar */}
        <div className="premium-kpi-card" style={{ justifyContent: 'space-between', minWidth: 0 }}>
          <div className="premium-kpi-card-header">
            <div className="premium-kpi-icon-wrapper" style={{ background: '#f0fdf4', color: '#10b981' }}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>
              </svg>
            </div>
            {!attendanceQuery.isLoading && (
              <span className={`premium-trend-badge ${attPct >= 75 ? 'up' : 'down'}`}>{attPct}%</span>
            )}
          </div>
          <div className="premium-kpi-body" style={{ gap: 6, minWidth: 0 }}>
            <span className="premium-kpi-label" style={{ fontWeight: 700, fontSize: 12, textTransform: 'uppercase', letterSpacing: '0.05em' }}>Attendance Today</span>
            {attendanceQuery.isError ? (
              <PanelError message="Failed to load" onRetry={() => attendanceQuery.refetch()} />
            ) : attendanceQuery.isLoading ? (
              <div style={{ height: 8, background: '#f1f5f9', borderRadius: 9999, marginTop: 4 }} />
            ) : (
              <>
                <div className="att-kpi-bar-track">
                  <div className="att-kpi-bar-fill" style={{
                    width: `${attData?.total > 0 ? (attData.present / attData.total) * 100 : 0}%`,
                    background: attColor,
                  }} />
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
                  <span style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text-secondary)' }}>
                    {attData?.present ?? 0} / {attData?.total ?? 0} Students
                  </span>
                  <span style={{ fontSize: 12, fontWeight: 700, color: attColor }}>{attPct}% Present</span>
                </div>
              </>
            )}
          </div>
        </div>

        {/* KPI 2: Total Students */}
        <div className="premium-kpi-card" style={{ minWidth: 0 }}>
          <div className="premium-kpi-card-header">
            <div className="premium-kpi-icon-wrapper purple"><Icons.students /></div>
          </div>
          <div className="premium-kpi-body" style={{ minWidth: 0 }}>
            <span className="premium-kpi-number">
              {attendanceQuery.isLoading ? '\u2026' : attendanceQuery.isError ? '\u2014' : (attData?.total ?? 0)}
            </span>
            <span className="premium-kpi-label">Total Students</span>
          </div>
        </div>

        {/* KPI 3: Present Today */}
        <div className="premium-kpi-card" style={{ minWidth: 0 }}>
          <div className="premium-kpi-card-header">
            <div className="premium-kpi-icon-wrapper green">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>
              </svg>
            </div>
          </div>
          <div className="premium-kpi-body" style={{ minWidth: 0 }}>
            <span className="premium-kpi-number" style={{ color: '#10b981' }}>
              {attendanceQuery.isLoading ? '\u2026' : attendanceQuery.isError ? '\u2014' : (attData?.present ?? 0)}
            </span>
            <span className="premium-kpi-label">Present Today</span>
          </div>
        </div>

        {/* KPI 4: Absent Today */}
        <div className="premium-kpi-card" style={{ minWidth: 0 }}>
          <div className="premium-kpi-card-header">
            <div className="premium-kpi-icon-wrapper orange">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/>
              </svg>
            </div>
          </div>
          <div className="premium-kpi-body" style={{ minWidth: 0 }}>
            <span className="premium-kpi-number" style={{ color: '#f59e0b' }}>
              {attendanceQuery.isLoading ? '\u2026' : attendanceQuery.isError ? '\u2014' : (attData?.absent ?? 0)}
            </span>
            <span className="premium-kpi-label">Absent Today</span>
          </div>
        </div>

      </div>

      {/* 2. Weekly Attendance — recharts area chart */}
      <WeeklyAttendanceChart
        data={trendQuery.data}
        isLoading={trendQuery.isLoading}
        isError={trendQuery.isError}
        onRetry={() => trendQuery.refetch()}
        classLabel={classLabel}
        todayIso={todayIso}
        referenceValue={75}
      />

      {/* 3. Quick Actions — same admin-panel action-card-premium style */}
      <div className="premium-card" style={{ padding: 14 }}>
        <div className="premium-card-header" style={{ marginBottom: 12 }}>
          <h2 className="premium-card-title">Quick Actions</h2>
          <span style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text-tertiary)' }}>{today}</span>
        </div>
        <div className="actions-grid-premium td-actions-grid">
          {quickActions.map(action => (
            <Link key={action.label} to={action.to} className="action-card-premium" style={{ minWidth: 0 }}>
              <div className={`action-card-icon-circle ${action.colorClass}`}>{action.icon}</div>
              <span className="action-card-label-premium">{action.label}</span>
            </Link>
          ))}
        </div>
      </div>

    </div>
  )
}

// ── Admin Dashboard ───────────────────────────────────────────────────────
// NOT MODIFIED — untouched per request, identical to the original file.

export default function Dashboard() {
  const authUser = getAuthUser()
  const isTeacher = authUser?.role === 'teacher'
  const { selectedYearId } = useAcademicYear()
  const [classAttendancePeriod, setClassAttendancePeriod] = useState('today')
  const [showAttModal, setShowAttModal] = useState(false)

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

  // 2. Fetch active teacher count (matches Teacher Assignments list; excludes pending invites)
  const teachersQuery = useQuery({
    queryKey: ['admin-teachers-count', selectedYearId],
    enabled: !isTeacher && Boolean(selectedYearId),
    queryFn: async () => {
      const r = await adminAPI.listUsers({ role: 'teacher' })
      const list = Array.isArray(r.data) ? r.data : (r.data?.items || [])
      return list.filter(t => t.is_active).length
    },
    staleTime: 60_000,
  })
  const teacherCount = teachersQuery.data ?? 0

  // 3. Fetch action queue / notification counts
  const actionQueueQuery = useQuery({
    queryKey: ['admin-action-queue', selectedYearId],
    enabled: !isTeacher && Boolean(selectedYearId),
    queryFn: async () => {
      const [correctionsRes, otpFailuresRes] = await Promise.allSettled([
        adminAPI.listCorrectionRequests({ status: 'pending' }),
        adminAPI.getOtpFailures({ status: 'failed', limit: 5 }),
      ])
      const items = []
      let correctionCount = 0
      if (correctionsRes.status === 'fulfilled') {
        const data = correctionsRes.value.data
        correctionCount = data?.length || data?.items?.length || 0
        if (correctionCount > 0) {
          items.push({ severity: 'warning', label: `${correctionCount} profile correction${correctionCount === 1 ? '' : 's'} pending approval`, href: '/admin/users?tab=corrections', action: 'Review' })
        }
      } else {
        items.push({ severity: 'error', label: `Could not check pending correction requests: ${extractError(correctionsRes.reason)}`, href: '/admin/users?tab=corrections', action: 'Open' })
      }
      if (otpFailuresRes.status === 'fulfilled') {
        const data = otpFailuresRes.value.data
        const failureCount = data?.total || data?.length || 0
        if (failureCount > 0) {
          items.push({ severity: 'error', label: `${failureCount} notification/email delivery failure${failureCount === 1 ? '' : 's'} need attention`, href: '/admin/notifications?status=failed', action: 'Check' })
        }
      } else {
        items.push({ severity: 'error', label: `Could not check notification delivery failures: ${extractError(otpFailuresRes.reason)}`, href: '/admin/notifications?status=failed', action: 'Open' })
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
      if (low === 'balvatika') return 'Balvatika'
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
    const present = s?.present ?? 0
    const absent = s?.absent ?? 0
    const notMarked = s?.not_marked ?? 0
    const total = s?.total ?? 0
    const marked = present + absent
    return {
      present,
      absent,
      notMarked,
      marked,
      total,
      pct: total > 0 ? Math.round((present / total) * 1000) / 10 : 0,
      markedPct: marked > 0 ? Math.round((present / marked) * 1000) / 10 : null,
    }
  }, [stats])

  const todayClassBreakdown = useMemo(() => {
    const raw = classAttendanceQuery.data || []
    const rows = raw.map(({ displayName, days }) => {
      const todayEntry = days.length > 0 ? days[days.length - 1] : null
      const pct = todayEntry?.attendance_pct ?? null
      const color = pct == null ? '#94a3b8'
        : pct >= 90 ? '#10b981'
        : pct >= 75 ? '#3b82f6'
        : pct >= 60 ? '#f59e0b'
        : '#ef4444'
      return { name: displayName, pct, color }
    })
    const pending = rows.filter(r => r.pct == null)
    const marked = rows.filter(r => r.pct != null).sort((a, b) => a.pct - b.pct)
    return { total: rows.length, pending, marked }
  }, [classAttendanceQuery.data])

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
      to: "/yearend?tab=calendar",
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
      <div className="premium-kpi-grid admin-kpi-grid">

        {/* KPI 1: Students Attendance (clickable for detailed summary popup) */}
        <div
          className="premium-kpi-card kpi-card-full-mobile"
          role="button"
          tabIndex={0}
          onClick={() => setShowAttModal(true)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault()
              setShowAttModal(true)
            }
          }}
          style={{ justifyContent: 'space-between', cursor: 'pointer' }}
          aria-label="View detailed attendance summary"
        >
          <div className="premium-kpi-card-header">
            <div className="premium-kpi-icon-wrapper" style={{ background: '#f0fdf4', color: '#10b981' }}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M22 10v6M2 10l10-5 10 5-10 5z"/>
                <path d="M6 12v5c0 2 2 3 6 3s6-1 6-3v-5"/>
              </svg>
            </div>
            {loading ? null : (
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <span className={`premium-trend-badge ${schoolAttendanceSummary.pct >= 85 ? 'up' : 'down'}`}>
                  {schoolAttendanceSummary.pct}%
                </span>
                <span style={{ fontSize: 11.5, fontWeight: 700, color: 'var(--brand-600)' }}>Details →</span>
              </div>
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
            <span className="premium-kpi-label">Active Teachers</span>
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

      {/* Attendance Summary Detail Popup */}
      {showAttModal && (
        <div
          onClick={() => setShowAttModal(false)}
          style={{
            position: 'fixed', inset: 0, zIndex: 200,
            background: 'rgba(15,23,42,0.55)', backdropFilter: 'blur(4px)',
            display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16,
          }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{
              width: '100%', maxWidth: 520, maxHeight: '88vh',
              background: 'var(--surface-0)', borderRadius: 16,
              border: '1px solid var(--border-default)',
              boxShadow: '0 20px 50px rgba(15,23,42,0.25)',
              display: 'flex', flexDirection: 'column', overflow: 'hidden',
            }}
          >
            <div style={{
              padding: '16px 20px', borderBottom: '1px solid var(--border-subtle)',
              display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12,
            }}>
              <div>
                <h3 style={{ margin: 0, fontSize: 17, fontWeight: 800, color: 'var(--text-primary)' }}>
                  Today&apos;s Attendance Summary
                </h3>
                <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginTop: 2 }}>
                  {today} · {schoolAttendanceSummary.total} active students
                </div>
              </div>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setShowAttModal(false)}
                aria-label="Close"
              >
                ✕
              </button>
            </div>

            <div style={{ padding: '16px 20px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 10 }}>
                <div style={{ padding: '12px 14px', borderRadius: 12, background: '#f0fdf4', border: '1px solid #bbf7d0' }}>
                  <div style={{ fontSize: 11, fontWeight: 800, textTransform: 'uppercase', color: '#15803d', letterSpacing: '0.05em' }}>Present</div>
                  <div style={{ fontSize: 22, fontWeight: 800, color: '#166534', marginTop: 2 }}>{schoolAttendanceSummary.present}</div>
                  <div style={{ fontSize: 11.5, color: '#15803d' }}>students marked present</div>
                </div>
                <div style={{ padding: '12px 14px', borderRadius: 12, background: '#fef2f2', border: '1px solid #fecaca' }}>
                  <div style={{ fontSize: 11, fontWeight: 800, textTransform: 'uppercase', color: '#b91c1c', letterSpacing: '0.05em' }}>Absent</div>
                  <div style={{ fontSize: 22, fontWeight: 800, color: '#991b1b', marginTop: 2 }}>{schoolAttendanceSummary.absent}</div>
                  <div style={{ fontSize: 11.5, color: '#b91c1c' }}>students marked absent</div>
                </div>
                <div style={{ padding: '12px 14px', borderRadius: 12, background: '#fffbeb', border: '1px solid #fde68a' }}>
                  <div style={{ fontSize: 11, fontWeight: 800, textTransform: 'uppercase', color: '#b45309', letterSpacing: '0.05em' }}>Not Marked</div>
                  <div style={{ fontSize: 22, fontWeight: 800, color: '#92400e', marginTop: 2 }}>{schoolAttendanceSummary.notMarked}</div>
                  <div style={{ fontSize: 11.5, color: '#b45309' }}>students pending entry</div>
                </div>
                <div style={{ padding: '12px 14px', borderRadius: 12, background: '#eff6ff', border: '1px solid #bfdbfe' }}>
                  <div style={{ fontSize: 11, fontWeight: 800, textTransform: 'uppercase', color: '#1d4ed8', letterSpacing: '0.05em' }}>Classes Marked</div>
                  <div style={{ fontSize: 22, fontWeight: 800, color: '#1e40af', marginTop: 2 }}>
                    {todayClassBreakdown.marked.length} / {todayClassBreakdown.total}
                  </div>
                  <div style={{ fontSize: 11.5, color: '#1d4ed8' }}>
                    {schoolAttendanceSummary.markedPct != null ? `${schoolAttendanceSummary.markedPct}% of marked` : 'No entries yet'}
                  </div>
                </div>
              </div>

              {schoolAttendanceSummary.notMarked > 0 && (
                <div style={{
                  padding: '10px 14px', borderRadius: 10,
                  background: '#fffbeb', border: '1px solid #fde68a',
                  fontSize: 12.5, color: '#92400e', lineHeight: 1.5,
                }}>
                  <strong>Note:</strong> School-wide rate shows <strong>{schoolAttendanceSummary.pct}%</strong> because{' '}
                  <strong>{todayClassBreakdown.pending.length} class{todayClassBreakdown.pending.length === 1 ? '' : 'es'}</strong>{' '}
                  ({schoolAttendanceSummary.notMarked} students) haven&apos;t submitted attendance yet.
                  {schoolAttendanceSummary.markedPct != null && (
                    <> Among marked students, attendance is <strong>{schoolAttendanceSummary.markedPct}%</strong>.</>
                  )}
                </div>
              )}

              {todayClassBreakdown.pending.length > 0 && (
                <div>
                  <div style={{ fontSize: 11.5, fontWeight: 800, textTransform: 'uppercase', color: 'var(--text-tertiary)', letterSpacing: '0.05em', marginBottom: 8 }}>
                    Not Marked Yet ({todayClassBreakdown.pending.length})
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {todayClassBreakdown.pending.map(c => (
                      <span
                        key={c.name}
                        style={{
                          padding: '5px 10px', borderRadius: 999,
                          fontSize: 12, fontWeight: 700,
                          background: '#fffbeb', color: '#b45309',
                          border: '1px solid #fde68a',
                        }}
                      >
                        {c.name}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              <div>
                <div style={{ fontSize: 11.5, fontWeight: 800, textTransform: 'uppercase', color: 'var(--text-tertiary)', letterSpacing: '0.05em', marginBottom: 8 }}>
                  Marked Today ({todayClassBreakdown.marked.length})
                </div>
                {todayClassBreakdown.marked.length === 0 ? (
                  <div style={{ fontSize: 13, color: 'var(--text-tertiary)' }}>No classes have submitted attendance yet today.</div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {todayClassBreakdown.marked.map(c => (
                      <div key={c.name} style={{ display: 'grid', gridTemplateColumns: '88px 1fr 48px', alignItems: 'center', gap: 10 }}>
                        <span style={{ fontSize: 12.5, fontWeight: 700, color: 'var(--text-primary)' }}>{c.name}</span>
                        <div style={{ height: 8, borderRadius: 999, background: 'var(--gray-100)', overflow: 'hidden' }}>
                          <div style={{ height: '100%', width: `${c.pct}%`, borderRadius: 999, background: c.color }} />
                        </div>
                        <span style={{ fontSize: 12.5, fontWeight: 800, color: c.color, textAlign: 'right' }}>{c.pct}%</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div style={{
              padding: '12px 20px', borderTop: '1px solid var(--border-subtle)',
              background: 'var(--surface-1)', display: 'flex', justifyContent: 'flex-end', gap: 8,
            }}>
              <button type="button" className="btn btn-secondary" onClick={() => setShowAttModal(false)}>
                Close
              </button>
              <Link to="/attendance" className="btn btn-primary" style={{ textDecoration: 'none' }}>
                Open Attendance →
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { extractError, setupAPI, studentAPI } from '../../services/api'
import { getRole } from '../../services/auth'
import { CardSkeleton, PageHeader, ScreenState, StatusBadge } from '../../components/UI'

function DetailItem({ label, value, mono = false }) {
  return (
    <div>
      <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--text-tertiary)', marginBottom: '3px' }}>
        {label}
      </div>
      <div className={mono ? 'mono' : ''} style={{ fontSize: '13.5px', fontWeight: 600, color: 'var(--text-primary)', wordBreak: 'break-word' }}>
        {value || '—'}
      </div>
    </div>
  )
}

export default function StudentDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const isAdmin = getRole() === 'admin'

  const studentQuery = useQuery({
    queryKey: ['student-detail', id],
    queryFn: async () => (await studentAPI.get(id)).data,
  })

  const classesQuery = useQuery({
    queryKey: ['classes', 'all-detail'],
    queryFn: async () => (await setupAPI.getClasses()).data || [],
  })

  if (studentQuery.isLoading) {
    return (
      <div className="page-shell">
        <CardSkeleton lines={6} />
      </div>
    )
  }

  if (studentQuery.isError || !studentQuery.data) {
    return (
      <div className="page-shell">
        <ScreenState
          variant={studentQuery.error?.response?.status === 403 ? 'forbidden' : 'error'}
          title="Unable to view student profile"
          message={extractError(studentQuery.error) || 'You do not have access to this student record.'}
          actionLabel="Back to Students"
          onAction={() => navigate('/students')}
        />
      </div>
    )
  }

  const student = studentQuery.data
  const classes = classesQuery.data || []
  const cls = classes.find((c) => c.id === student.class_id)
  const classLabel = cls ? `Class ${cls.name} — ${cls.division}` : `Class #${student.class_id}`

  return (
    <div className="page-shell">
      <PageHeader
        title={student.name_en}
        subtitle={`${student.student_id} · ${classLabel}`}
        actions={
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => navigate('/students')}>
              Back to Students
            </button>
            {isAdmin && (
              <Link to={`/students/${student.id}/edit`} className="btn btn-primary btn-sm" style={{ textDecoration: 'none' }}>
                Edit Student
              </Link>
            )}
          </div>
        }
      />

      <div className="card" style={{ padding: '20px', marginBottom: '16px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px', flexWrap: 'wrap', gap: '8px' }}>
          <div>
            <div style={{ fontSize: '15px', fontWeight: 800, color: 'var(--text-primary)' }}>Student Overview</div>
            {student.name_gu && <div style={{ fontSize: '12.5px', color: 'var(--text-tertiary)' }}>{student.name_gu}</div>}
          </div>
          <StatusBadge status={student.status} />
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '16px' }}>
          <DetailItem label="Student ID" value={student.student_id} mono />
          <DetailItem label="GR Number" value={student.gr_number} mono />
          <DetailItem label="Class" value={classLabel} />
          <DetailItem label="Roll Number" value={student.roll_number ? String(student.roll_number) : '—'} />
          <DetailItem label="Gender" value={student.gender} />
          <DetailItem label="Date of Birth" value={student.dob} />
          <DetailItem label="Admission Date" value={student.admission_date} />
          <DetailItem label="Category" value={student.category} />
          <DetailItem label="Father Name" value={student.father_name} />
          <DetailItem label="Mother Name" value={student.mother_name} />
          <DetailItem label="Primary Contact" value={student.contact} mono />
          <DetailItem label="Guardian Email" value={student.guardian_email} />
          <DetailItem label="Address" value={student.address} />
        </div>
      </div>

      {Array.isArray(student.enrollment_history) && student.enrollment_history.length > 0 && (
        <div className="card" style={{ padding: '20px' }}>
          <div style={{ fontSize: '15px', fontWeight: 800, color: 'var(--text-primary)', marginBottom: '12px' }}>
            Enrollment History
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Academic Year</th>
                  <th>Class</th>
                  <th>Roll #</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {student.enrollment_history.map((enr) => (
                  <tr key={enr.id || `${enr.academic_year_id}-${enr.class_id}`}>
                    <td>{enr.academic_year_label || enr.academic_year_id}</td>
                    <td>{enr.class_name ? `${enr.class_name}${enr.division ? ` — ${enr.division}` : ''}` : `Class #${enr.class_id}`}</td>
                    <td>{enr.roll_number || '—'}</td>
                    <td><StatusBadge status={enr.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}

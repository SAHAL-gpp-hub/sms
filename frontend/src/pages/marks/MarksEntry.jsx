// frontend/src/pages/marks/MarksEntry.jsx
// Modern, modular Marks Entry workspace — Desktop spreadsheet + Mobile subject-first cards
import { memo, useState, useEffect, useCallback, useMemo, useRef } from 'react'
import { Link } from 'react-router-dom'
import toast from 'react-hot-toast'
import { marksAPI, setupAPI, extractError, openSignedPdf, openSignedPdfWithPoll } from '../../services/api'
import {
  PageHeader, EmptyState, TableSkeleton, InlineBanner, ReadonlyBanner, ScreenState,
} from '../../components/UI'
import OnboardingEmptyState from '../../components/OnboardingEmptyState'
import { useAcademicYear } from '../../contexts/academicYearContext'
import { useRoleContext } from '../../hooks/useRoleContext'
import { CreateExamModal, ExamSettingsModal } from './ExamModals'
import SubjectManagerPanel from './SubjectManagerPanel'
import './marks.css'

const MARKS_ROW_HEIGHT = 54
const MARKS_ROW_OVERSCAN = 6

const GRADE_COLORS = {
  A1: { bg: '#dcfce7', color: '#15803d' },
  A2: { bg: '#d1fae5', color: '#065f46' },
  B1: { bg: '#dbeafe', color: '#1d4ed8' },
  B2: { bg: '#e0e7ff', color: '#4338ca' },
  C1: { bg: '#fef3c7', color: '#d97706' },
  C2: { bg: '#ffedd5', color: '#c2410c' },
  D:  { bg: '#fee2e2', color: '#b91c1c' },
  E:  { bg: '#fecdd3', color: '#9f1239' },
  AB: { bg: '#f1f5f9', color: '#64748b' },
}

function GradeBadge({ grade }) {
  const c = GRADE_COLORS[grade] || { bg: '#f1f5f9', color: '#475569' }
  return (
    <span style={{
      display: 'inline-block',
      padding: '3px 9px',
      borderRadius: '999px',
      fontSize: '11.5px',
      fontWeight: 800,
      background: c.bg,
      color: c.color,
    }}>
      {grade || '—'}
    </span>
  )
}

function isMarkInvalid(value, max) {
  if (value === '' || value === undefined || value === null) return false
  if (Number(max) <= 0) return false
  const n = Number(value)
  return Number.isNaN(n) || n < 0 || n > Number(max)
}

function useIsCompactLayout() {
  const [compact, setCompact] = useState(() => (
    typeof window !== 'undefined' ? window.innerWidth < 768 : false
  ))
  useEffect(() => {
    if (typeof window === 'undefined') return undefined
    const onResize = () => setCompact(window.innerWidth < 768)
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])
  return compact
}

// ── Read-only mark cell ──────────────────────────────────────────────────────
function MarkReadCell({ mark, subject }) {
  if (mark?.is_absent) return <span className="mx-score-read absent">AB</span>
  const hasT = mark?.theory !== '' && mark?.theory !== undefined && mark?.theory !== null
  const hasP = mark?.practical !== '' && mark?.practical !== undefined && mark?.practical !== null
  if (!hasT && !hasP) return <span className="mx-score-read muted">—</span>
  const invalid = isMarkInvalid(mark.theory, subject.max_theory) || isMarkInvalid(mark.practical, subject.max_practical)
  return (
    <span className={`mx-score-read ${invalid ? 'invalid' : ''}`}>
      <span>{hasT ? mark.theory : '—'}</span>
      {subject.max_practical > 0 && (
        <span style={{ fontSize: 11, color: 'var(--text-tertiary)', fontWeight: 600 }}>
          +{hasP ? mark.practical : '—'}
        </span>
      )}
      {mark?.is_locked && (
        <span title="Locked" style={{ fontSize: 10 }}>🔒</span>
      )}
    </span>
  )
}

// ── Desktop Grid Row ─────────────────────────────────────────────────────────
const MarksGridRow = memo(function MarksGridRow({
  student,
  subjects,
  marks,
  rowIndex,
  onChange,
  canEditSubject,
  editMode,
  onKeyNav,
}) {
  return (
    <tr>
      <td className="mx-sticky-student">
        <div className="mx-student-cell-name">{student.student_name}</div>
        <div className="mx-student-cell-roll">Roll {student.roll_number || '—'}</div>
      </td>
      {subjects.map((sub) => {
        const m = marks[sub.id] || {}
        const locked = Boolean(m.is_locked) || !canEditSubject(sub.id)
        const editing = editMode && !locked
        const tInvalid = !m.is_absent && isMarkInvalid(m.theory, sub.max_theory)
        const pInvalid = !m.is_absent && isMarkInvalid(m.practical, sub.max_practical)

        return (
          <td key={sub.id} style={{ textAlign: 'center' }}>
            {!editing ? (
              <MarkReadCell mark={m} subject={sub} />
            ) : (
              <div className="mx-cell-editor">
                <input
                  type="number"
                  inputMode="decimal"
                  step="any"
                  min="0"
                  max={sub.max_theory}
                  disabled={Boolean(m.is_absent)}
                  className={`mx-score-input ${tInvalid ? 'invalid' : ''}`}
                  value={m.is_absent ? '' : (m.theory ?? '')}
                  placeholder={m.is_absent ? 'AB' : `/${sub.max_theory}`}
                  data-row={rowIndex}
                  data-sub={sub.id}
                  data-field="theory"
                  aria-label={`${student.student_name} ${sub.name} theory`}
                  onChange={(e) => onChange(student.student_id, sub.id, 'theory', e.target.value)}
                  onKeyDown={(e) => onKeyNav(e, rowIndex, sub.id, 'theory')}
                />
                {sub.max_practical > 0 && (
                  <input
                    type="number"
                    inputMode="decimal"
                    step="any"
                    min="0"
                    max={sub.max_practical}
                    disabled={Boolean(m.is_absent)}
                    className={`mx-score-input ${pInvalid ? 'invalid' : ''}`}
                    style={{ width: 52 }}
                    value={m.is_absent ? '' : (m.practical ?? '')}
                    placeholder={`P/${sub.max_practical}`}
                    data-row={rowIndex}
                    data-sub={sub.id}
                    data-field="practical"
                    aria-label={`${student.student_name} ${sub.name} practical`}
                    onChange={(e) => onChange(student.student_id, sub.id, 'practical', e.target.value)}
                    onKeyDown={(e) => onKeyNav(e, rowIndex, sub.id, 'practical')}
                  />
                )}
                <button
                  type="button"
                  className={`mx-abs-btn ${m.is_absent ? 'active' : ''}`}
                  onClick={() => onChange(student.student_id, sub.id, 'is_absent', !m.is_absent)}
                  title={m.is_absent ? 'Mark present' : 'Mark absent'}
                >
                  AB
                </button>
              </div>
            )}
          </td>
        )
      })}
    </tr>
  )
})

// ── Mobile Student Card (single-row speed mode when 1 subject selected!) ─────
const MobileStudentMarks = memo(function MobileStudentMarks({
  student,
  subjects,
  marks,
  onChange,
  canEditSubject,
  editMode,
}) {
  if (subjects.length === 1) {
    const sub = subjects[0]
    const m = marks[sub.id] || {}
    const locked = Boolean(m.is_locked) || !canEditSubject(sub.id)
    const editing = editMode && !locked
    const tInvalid = !m.is_absent && isMarkInvalid(m.theory, sub.max_theory)
    const pInvalid = !m.is_absent && isMarkInvalid(m.practical, sub.max_practical)

    return (
      <div className={`mx-mobile-compact-row ${tInvalid || pInvalid ? 'invalid' : ''}`}>
        <div className="mx-mobile-student-info">
          <div className="mx-mobile-student-name">{student.student_name}</div>
          <div className="mx-mobile-student-meta">
            Roll {student.roll_number || '—'} · Max {sub.max_theory}{sub.max_practical > 0 ? `+${sub.max_practical}` : ''}
          </div>
        </div>
        <div className="mx-mobile-controls">
          {!editing ? (
            <MarkReadCell mark={m} subject={sub} />
          ) : (
            <>
              <input
                type="number"
                inputMode="decimal"
                step="any"
                min="0"
                max={sub.max_theory}
                disabled={Boolean(m.is_absent)}
                className={`mx-score-input ${tInvalid ? 'invalid' : ''}`}
                value={m.is_absent ? '' : (m.theory ?? '')}
                placeholder={m.is_absent ? 'AB' : `/${sub.max_theory}`}
                aria-label={`${student.student_name} ${sub.name} theory`}
                onChange={(e) => onChange(student.student_id, sub.id, 'theory', e.target.value)}
              />
              {sub.max_practical > 0 && (
                <input
                  type="number"
                  inputMode="decimal"
                  step="any"
                  min="0"
                  max={sub.max_practical}
                  disabled={Boolean(m.is_absent)}
                  className={`mx-score-input ${pInvalid ? 'invalid' : ''}`}
                  style={{ width: 52 }}
                  value={m.is_absent ? '' : (m.practical ?? '')}
                  placeholder={`P/${sub.max_practical}`}
                  aria-label={`${student.student_name} ${sub.name} practical`}
                  onChange={(e) => onChange(student.student_id, sub.id, 'practical', e.target.value)}
                />
              )}
              <button
                type="button"
                className={`mx-abs-btn ${m.is_absent ? 'active' : ''}`}
                onClick={() => onChange(student.student_id, sub.id, 'is_absent', !m.is_absent)}
              >
                AB
              </button>
            </>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="mx-mobile-card">
      <div className="mx-mobile-card-head">
        <div className="mx-mobile-student-info">
          <div className="mx-mobile-student-name">{student.student_name}</div>
          <div className="mx-mobile-student-meta">Roll {student.roll_number || '—'}</div>
        </div>
        <span className="mx-chip">{subjects.length} subjects</span>
      </div>
      {subjects.map((sub) => {
        const m = marks[sub.id] || {}
        const locked = Boolean(m.is_locked) || !canEditSubject(sub.id)
        const editing = editMode && !locked
        const tInvalid = !m.is_absent && isMarkInvalid(m.theory, sub.max_theory)
        const pInvalid = !m.is_absent && isMarkInvalid(m.practical, sub.max_practical)

        return (
          <div key={sub.id} className="mx-mobile-subject-row">
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--text-primary)' }}>{sub.name}</div>
              <div style={{ fontSize: 11, color: 'var(--text-tertiary)' }}>
                T/{sub.max_theory}{sub.max_practical > 0 ? ` · P/${sub.max_practical}` : ''}
              </div>
            </div>
            <div className="mx-mobile-controls">
              {!editing ? (
                <MarkReadCell mark={m} subject={sub} />
              ) : (
                <>
                  <input
                    type="number"
                    inputMode="decimal"
                    step="any"
                    min="0"
                    max={sub.max_theory}
                    disabled={Boolean(m.is_absent)}
                    className={`mx-score-input ${tInvalid ? 'invalid' : ''}`}
                    value={m.is_absent ? '' : (m.theory ?? '')}
                    placeholder={m.is_absent ? 'AB' : `/${sub.max_theory}`}
                    onChange={(e) => onChange(student.student_id, sub.id, 'theory', e.target.value)}
                  />
                  {sub.max_practical > 0 && (
                    <input
                      type="number"
                      inputMode="decimal"
                      step="any"
                      min="0"
                      max={sub.max_practical}
                      disabled={Boolean(m.is_absent)}
                      className={`mx-score-input ${pInvalid ? 'invalid' : ''}`}
                      style={{ width: 50 }}
                      value={m.is_absent ? '' : (m.practical ?? '')}
                      placeholder={`P/${sub.max_practical}`}
                      onChange={(e) => onChange(student.student_id, sub.id, 'practical', e.target.value)}
                    />
                  )}
                  <button
                    type="button"
                    className={`mx-abs-btn ${m.is_absent ? 'active' : ''}`}
                    onClick={() => onChange(student.student_id, sub.id, 'is_absent', !m.is_absent)}
                  >
                    AB
                  </button>
                </>
              )}
            </div>
          </div>
        )
      })}
    </div>
  )
})

// ── Main Page ────────────────────────────────────────────────────────────────
export default function MarksEntry() {
  const {
    selectedYearId: selectedYear,
    selectedYear: selectedYearMeta,
    isClosedYear,
  } = useAcademicYear()
  const {
    user: authUser,
    isTeacher,
    subjectAssignments,
    classTeacherClassIds,
    subjectClassIds: marksClassIds,
  } = useRoleContext()

  const isCompact = useIsCompactLayout()

  const [classes, setClasses] = useState([])
  const [exams, setExams] = useState([])
  const [selectedClass, setSelectedClass] = useState('')
  const [selectedExam, setSelectedExam] = useState('')

  const [gridData, setGridData] = useState(null)
  const [localMarks, setLocalMarks] = useState({})
  const [savedMarks, setSavedMarks] = useState({})
  const [editMode, setEditMode] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [draftSavedAt, setDraftSavedAt] = useState(null)
  const [subjectFilter, setSubjectFilter] = useState('all')
  const [saving, setSaving] = useState(false)
  const [loadingGrid, setLoadingGrid] = useState(false)

  const [results, setResults] = useState([])
  const [loadingResults, setLoadingResults] = useState(false)

  const [view, setView] = useState('entry') // 'entry' | 'results' | 'subjects'
  const [showCreateExam, setShowCreateExam] = useState(false)
  const [showExamSettings, setShowExamSettings] = useState(false)

  const [gridScrollTop, setGridScrollTop] = useState(0)
  const [gridViewportHeight, setGridViewportHeight] = useState(620)
  const marksGridRef = useRef(null)

  const draftKey = selectedExam && selectedClass ? `marks-draft:${selectedClass}:${selectedExam}` : null

  // Role/subject permissions
  const teacherSubjectIds = useMemo(() => (
    subjectAssignments
      .filter((a) => Number(a.class_id) === Number(selectedClass))
      .map((a) => Number(a.subject_id))
  ), [selectedClass, subjectAssignments])

  const isClassTeacherForSelectedClass = useMemo(() => (
    classTeacherClassIds.map(Number).includes(Number(selectedClass))
  ), [classTeacherClassIds, selectedClass])

  const hasSpecificSubjectsForClass = teacherSubjectIds.length > 0

  const canEditSubject = useCallback((subjectId) => (
    !isClosedYear && (
      !isTeacher ||
      (!hasSpecificSubjectsForClass && isClassTeacherForSelectedClass) ||
      teacherSubjectIds.includes(Number(subjectId))
    )
  ), [hasSpecificSubjectsForClass, isClassTeacherForSelectedClass, isClosedYear, isTeacher, teacherSubjectIds])

  const loadExams = useCallback(async (classId) => {
    if (!classId || !selectedYear) {
      setExams([])
      return []
    }
    try {
      const r = await marksAPI.getExams({ class_id: classId, academic_year_id: selectedYear })
      const list = r.data || []
      setExams(list)
      return list
    } catch (err) {
      toast.error(extractError(err))
      return []
    }
  }, [selectedYear])

  const loadGrid = useCallback(async () => {
    if (!selectedExam || !selectedClass) return
    setLoadingGrid(true)
    try {
      const r = await marksAPI.getMarksEntry(selectedExam, selectedClass)
      setGridData(r.data)
      const map = {}
      ;(r.data?.students || []).forEach((s) => {
        map[s.student_id] = {}
        Object.entries(s.marks || {}).forEach(([subId, m]) => {
          map[s.student_id][subId] = {
            theory: m.theory ?? '',
            practical: m.practical ?? '',
            is_absent: Boolean(m.is_absent),
            is_locked: Boolean(m.is_locked),
          }
        })
      })
      if (draftKey) {
        const raw = localStorage.getItem(draftKey)
        if (raw) {
          try {
            const draft = JSON.parse(raw)
            if (draft?.marks && window.confirm('Restore your unsaved marks draft for this class and exam?')) {
              setLocalMarks(draft.marks)
              setSavedMarks(map)
              setDraftSavedAt(draft.savedAt || null)
              setDirty(true)
              setEditMode(true)
              return
            }
          } catch {
            localStorage.removeItem(draftKey)
          }
        }
      }
      setLocalMarks(map)
      setSavedMarks(map)
      setEditMode(false)
      setDirty(false)
      setDraftSavedAt(null)
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setLoadingGrid(false)
    }
  }, [selectedExam, selectedClass, draftKey])

  // Fetch classes when academic year changes
  useEffect(() => {
    if (!selectedYear) {
      setClasses([])
      setSelectedClass('')
      return
    }
    setupAPI.getClasses(selectedYear)
      .then((r) => {
        const all = r.data || []
        const scoped = isTeacher ? all.filter((c) => marksClassIds.includes(c.id)) : all
        setClasses(scoped)
        // Auto-select first class for teachers if none chosen yet
        setSelectedClass((prev) => {
          if (prev && scoped.some((c) => String(c.id) === String(prev))) return prev
          return scoped.length === 1 ? String(scoped[0].id) : ''
        })
      })
      .catch(() => setClasses([]))
  }, [isTeacher, marksClassIds, selectedYear])

  useEffect(() => {
    loadExams(selectedClass)
  }, [selectedClass, loadExams])

  useEffect(() => {
    if (selectedExam && selectedClass && view === 'entry') {
      loadGrid()
    }
  }, [selectedExam, selectedClass, view, loadGrid])

  // Smart default subject focus: on mobile default to first subject (if >1) so teachers get fast 1-line cards
  useEffect(() => {
    if (!gridData || !selectedClass) return
    const filterKey = `marks-subject-filter:${selectedClass}:${authUser?.id || 'user'}`
    const saved = localStorage.getItem(filterKey)
    if (saved && (saved === 'all' || gridData.subjects.some((s) => String(s.id) === saved))) {
      if (isCompact && saved === 'all' && gridData.subjects.length > 2) {
        setSubjectFilter(String(gridData.subjects[0].id))
      } else {
        setSubjectFilter(saved)
      }
      return
    }
    if (isTeacher && teacherSubjectIds.length === 1) {
      setSubjectFilter(String(teacherSubjectIds[0]))
      return
    }
    if (isCompact && gridData.subjects.length > 1) {
      setSubjectFilter(String(gridData.subjects[0].id))
    } else {
      setSubjectFilter('all')
    }
  }, [authUser?.id, gridData, isCompact, isTeacher, selectedClass, teacherSubjectIds])

  // Persist manual subject filter
  const handleSelectSubjectFilter = useCallback((val) => {
    setSubjectFilter(val)
    if (selectedClass) {
      localStorage.setItem(`marks-subject-filter:${selectedClass}:${authUser?.id || 'user'}`, val)
    }
  }, [authUser?.id, selectedClass])

  // Autosave draft
  useEffect(() => {
    if (!draftKey || !dirty) return undefined
    const timer = window.setTimeout(() => {
      const savedAt = new Date().toISOString()
      localStorage.setItem(draftKey, JSON.stringify({ marks: localMarks, savedAt }))
      setDraftSavedAt(savedAt)
    }, 600)
    return () => window.clearTimeout(timer)
  }, [dirty, draftKey, localMarks])

  // Unload warning
  useEffect(() => {
    if (!dirty) return undefined
    const handler = (e) => {
      e.preventDefault()
      e.returnValue = ''
    }
    window.addEventListener('beforeunload', handler)
    return () => window.removeEventListener('beforeunload', handler)
  }, [dirty])

  const handleMarkChange = useCallback((studentId, subjectId, field, value) => {
    if (!editMode || isClosedYear || !canEditSubject(subjectId)) return
    setDirty(true)
    setLocalMarks((prev) => {
      if (prev[studentId]?.[subjectId]?.is_locked) return prev
      return {
        ...prev,
        [studentId]: {
          ...prev[studentId],
          [subjectId]: { ...prev[studentId]?.[subjectId], [field]: value },
        },
      }
    })
  }, [canEditSubject, editMode, isClosedYear])

  // Enter / ArrowDown / ArrowUp cell traversal on desktop spreadsheet
  const handleKeyNav = useCallback((e, rowIndex, subjectId, field) => {
    let targetRow = null
    if (e.key === 'Enter' || e.key === 'ArrowDown') {
      targetRow = rowIndex + 1
    } else if (e.key === 'ArrowUp') {
      targetRow = rowIndex - 1
    } else {
      return
    }
    e.preventDefault()
    const next = document.querySelector(
      `input.mx-score-input[data-row="${targetRow}"][data-sub="${subjectId}"][data-field="${field}"]:not(:disabled)`
    )
    if (next) {
      next.focus()
      next.select?.()
    }
  }, [])

  const validateMarks = () => {
    if (!gridData) return true
    const issues = []
    gridData.students.forEach((student) => {
      gridData.subjects.forEach((sub) => {
        const m = localMarks[student.student_id]?.[sub.id] || {}
        if (!canEditSubject(sub.id) || m.is_locked || m.is_absent) return
        if (isMarkInvalid(m.theory, sub.max_theory)) {
          issues.push(`${student.student_name} (${sub.name} theory 0–${sub.max_theory})`)
        }
        if (isMarkInvalid(m.practical, sub.max_practical)) {
          issues.push(`${student.student_name} (${sub.name} practical 0–${sub.max_practical})`)
        }
      })
    })
    if (issues.length) {
      toast.error(`Fix marks first: ${issues.slice(0, 2).join(', ')}${issues.length > 2 ? ` +${issues.length - 2} more` : ''}`)
      return false
    }
    return true
  }

  const handleSave = async () => {
    if (isClosedYear || !gridData || !validateMarks()) return
    setSaving(true)
    try {
      const entries = []
      gridData.students.forEach((s) => {
        gridData.subjects.forEach((sub) => {
          if (!canEditSubject(sub.id)) return
          const m = localMarks[s.student_id]?.[sub.id]
          if (m?.is_locked) return
          entries.push({
            enrollment_id: s.enrollment_id,
            student_id: s.student_id,
            subject_id: sub.id,
            exam_id: parseInt(selectedExam, 10),
            theory_marks: m?.theory !== '' && m?.theory !== undefined ? parseFloat(m.theory) : null,
            practical_marks: m?.practical !== '' && m?.practical !== undefined ? parseFloat(m.practical) : null,
            is_absent: Boolean(m?.is_absent),
          })
        })
      })
      if (entries.length === 0) {
        toast.error('No editable marks found')
        return
      }
      await marksAPI.bulkSaveMarks(entries)
      if (draftKey) localStorage.removeItem(draftKey)
      setSavedMarks(localMarks)
      setDirty(false)
      setEditMode(false)
      setDraftSavedAt(null)
      toast.success('Marks saved successfully')
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setSaving(false)
    }
  }

  const handleDiscard = () => {
    setLocalMarks(savedMarks)
    setDirty(false)
    setEditMode(false)
    if (draftKey) localStorage.removeItem(draftKey)
  }

  const loadResults = useCallback(async () => {
    if (!selectedExam || !selectedClass) {
      setResults([])
      return
    }
    setLoadingResults(true)
    try {
      const r = await marksAPI.getResults(selectedExam, selectedClass)
      setResults(r.data || [])
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setLoadingResults(false)
    }
  }, [selectedExam, selectedClass])

  const confirmLeaveDirty = () => (
    !dirty || window.confirm('You have unsaved marks. Leave this view and keep the autosaved draft?')
  )

  const handleTabChange = (next) => {
    if (next !== 'entry' && !confirmLeaveDirty()) return
    setView(next)
    if (next === 'results') loadResults()
  }

  const selectedClassMeta = classes.find((c) => String(c.id) === String(selectedClass))
  const selectedClassLabel = selectedClassMeta ? `Class ${selectedClassMeta.name} — ${selectedClassMeta.division}` : ''
  const selectedExamObj = exams.find((e) => String(e.id) === String(selectedExam)) || null

  const visibleSubjects = useMemo(() => {
    if (!gridData?.subjects) return []
    if (subjectFilter === 'all') return gridData.subjects
    return gridData.subjects.filter((s) => String(s.id) === String(subjectFilter))
  }, [gridData, subjectFilter])

  const hasSubjects = (gridData?.subjects?.length || 0) > 0
  const hasStudents = (gridData?.students?.length || 0) > 0
  const hasCustomConfig = Boolean(gridData?.subjects?.some((s) => s.has_custom_config))

  const entryStats = useMemo(() => {
    if (!gridData) return { filled: 0, editable: 0, absent: 0, locked: 0, invalid: 0, completion: 0 }
    let filled = 0
    let editable = 0
    let absent = 0
    let locked = 0
    let invalid = 0
    gridData.students.forEach((student) => {
      visibleSubjects.forEach((sub) => {
        const m = localMarks[student.student_id]?.[sub.id] || {}
        if (m.is_locked || !canEditSubject(sub.id)) {
          locked += 1
          return
        }
        editable += 1
        if (m.is_absent) {
          absent += 1
          filled += 1
          return
        }
        const hasT = m.theory !== '' && m.theory !== undefined && m.theory !== null
        const needsP = Number(sub.max_practical) > 0
        const hasP = m.practical !== '' && m.practical !== undefined && m.practical !== null
        if (hasT && (!needsP || hasP)) filled += 1
        if (isMarkInvalid(m.theory, sub.max_theory) || isMarkInvalid(m.practical, sub.max_practical)) {
          invalid += 1
        }
      })
    })
    return {
      filled,
      editable,
      absent,
      locked,
      invalid,
      completion: editable ? Math.round((filled / editable) * 100) : 0,
    }
  }, [canEditSubject, gridData, localMarks, visibleSubjects])

  const resultStats = useMemo(() => {
    if (!results.length) return { passPct: 0, highest: 0, avg: 0, failed: 0 }
    const passed = results.filter((r) => r.result === 'PASS').length
    const pcts = results.map((r) => Number(r.percentage) || 0)
    return {
      passPct: Math.round((passed / results.length) * 100),
      highest: Math.max(...pcts),
      avg: Math.round((pcts.reduce((a, b) => a + b, 0) / pcts.length) * 10) / 10,
      failed: results.length - passed,
    }
  }, [results])

  const virtualRows = useMemo(() => {
    const students = gridData?.students || []
    if (isCompact || students.length <= 28) {
      return { topPadding: 0, bottomPadding: 0, rows: students.map((student, index) => ({ student, index })) }
    }
    const visibleCount = Math.ceil(gridViewportHeight / MARKS_ROW_HEIGHT) + MARKS_ROW_OVERSCAN * 2
    const start = Math.max(0, Math.floor(gridScrollTop / MARKS_ROW_HEIGHT) - MARKS_ROW_OVERSCAN)
    const end = Math.min(students.length, start + visibleCount)
    return {
      topPadding: start * MARKS_ROW_HEIGHT,
      bottomPadding: Math.max(0, (students.length - end) * MARKS_ROW_HEIGHT),
      rows: students.slice(start, end).map((student, offset) => ({ student, index: start + offset })),
    }
  }, [gridData, gridScrollTop, gridViewportHeight, isCompact])

  const showStickySave = view === 'entry' && editMode && !isClosedYear && hasStudents

  return (
    <div className={`mx-root ${showStickySave ? 'has-sticky-bar' : ''}`}>
      <PageHeader
        title="Marks Entry"
        subtitle={
          isTeacher
            ? 'Select your class, exam, and subject to enter marks.'
            : 'Manage exams, configure max marks, and enter class scores.'
        }
      />

      {isClosedYear && (
        <ReadonlyBanner
          yearLabel={selectedYearMeta?.label}
          reason="This academic year is closed. Marks are read-only."
        />
      )}

      {/* 1. Workspace Control Bar (no duplicate Academic Year selector) */}
      <div className="mx-workspace-card">
        <div className="mx-controls-grid">
          <div className="mx-field">
            <label className="mx-field-label" htmlFor="mx-class-select">Class</label>
            <select
              id="mx-class-select"
              className="input"
              value={selectedClass}
              onChange={(e) => {
                if (!confirmLeaveDirty()) return
                setSelectedClass(e.target.value)
                setSelectedExam('')
                setGridData(null)
                setResults([])
                setDirty(false)
                setEditMode(false)
                setView('entry')
              }}
            >
              <option value="">Select class…</option>
              {classes.map((c) => (
                <option key={c.id} value={c.id}>Class {c.name} — {c.division}</option>
              ))}
            </select>
          </div>

          <div className="mx-field">
            <label className="mx-field-label" htmlFor="mx-exam-select">Exam</label>
            <select
              id="mx-exam-select"
              className="input"
              disabled={!selectedClass}
              value={selectedExam}
              onChange={(e) => {
                if (!confirmLeaveDirty()) return
                setSelectedExam(e.target.value)
                setGridData(null)
                setResults([])
                setDirty(false)
                setEditMode(false)
                if (view === 'subjects') setView('entry')
              }}
            >
              <option value="">
                {!selectedClass ? 'Select a class first…' : exams.length === 0 ? 'No exams yet' : 'Select exam…'}
              </option>
              {exams.map((ex) => (
                <option key={ex.id} value={ex.id}>{ex.name}</option>
              ))}
            </select>
          </div>

          {!isTeacher && (
            <div className="mx-exam-actions">
              <button
                type="button"
                className="mx-icon-btn primary-tint"
                disabled={!selectedClass || isClosedYear}
                onClick={() => setShowCreateExam(true)}
              >
                + New Exam
              </button>
              <button
                type="button"
                className="mx-icon-btn"
                disabled={!selectedExam}
                onClick={() => setShowExamSettings(true)}
                title="Max marks overrides & delete exam"
              >
                <svg width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" viewBox="0 0 24 24" aria-hidden="true">
                  <circle cx="12" cy="12" r="3" />
                  <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.604.852.997 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
                </svg>
                Settings
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Empty States when no class selected */}
      {!selectedClass && (
        <div className="card">
          {!selectedYear ? (
            <ScreenState type="no-year" />
          ) : isTeacher && classes.length === 0 ? (
            <EmptyState
              title="No classes assigned"
              description="Ask your admin to assign you to a class or subject before entering marks."
            />
          ) : classes.length === 0 ? (
            <OnboardingEmptyState type="noClasses" />
          ) : (
            <EmptyState
              title="Choose a class to start"
              description="Pick a class and exam above to enter marks, view results, or configure max marks."
            />
          )}
        </div>
      )}

      {/* Main Workspace */}
      {selectedClass && (
        <>
          {/* 2. Compact 2×2 Mobile / 4-up Desktop Progress Strip */}
          {selectedExam && gridData && view === 'entry' && (
            <div className="mx-stats-grid">
              <div className="mx-stat">
                <span className="mx-stat-label">Progress</span>
                <span className="mx-stat-value">{entryStats.completion}%</span>
                <div className="mx-progress-track">
                  <div
                    className={`mx-progress-fill ${entryStats.completion === 100 ? 'done' : ''}`}
                    style={{ width: `${entryStats.completion}%` }}
                  />
                </div>
              </div>
              <div className="mx-stat">
                <span className="mx-stat-label">Filled</span>
                <span className="mx-stat-value">{entryStats.filled}/{entryStats.editable}</span>
                <span className="mx-stat-note">{visibleSubjects.length === 1 ? visibleSubjects[0].name : `${visibleSubjects.length} subjects`}</span>
              </div>
              <div className="mx-stat">
                <span className="mx-stat-label">Absent</span>
                <span className="mx-stat-value" style={{ color: entryStats.absent > 0 ? '#dc2626' : undefined }}>
                  {entryStats.absent}
                </span>
                <span className="mx-stat-note">{entryStats.locked} locked</span>
              </div>
              <div className="mx-stat">
                <span className="mx-stat-label">Errors</span>
                <span className="mx-stat-value" style={{ color: entryStats.invalid > 0 ? '#dc2626' : 'var(--success-600)' }}>
                  {entryStats.invalid}
                </span>
                <span className="mx-stat-note">{entryStats.invalid > 0 ? 'Out of range' : 'All valid'}</span>
              </div>
            </div>
          )}

          {/* 3. Segmented View Switcher + Contextual Action */}
          <div className="mx-tabs-row">
            <div className="mx-segmented" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={view === 'entry'}
                className={`mx-seg-btn ${view === 'entry' ? 'active' : ''}`}
                onClick={() => handleTabChange('entry')}
              >
                Marks
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={view === 'results'}
                className={`mx-seg-btn ${view === 'results' ? 'active' : ''}`}
                onClick={() => handleTabChange('results')}
              >
                Results
              </button>
              {!isTeacher && (
                <button
                  type="button"
                  role="tab"
                  aria-selected={view === 'subjects'}
                  className={`mx-seg-btn ${view === 'subjects' ? 'active' : ''}`}
                  onClick={() => handleTabChange('subjects')}
                >
                  Subjects
                </button>
              )}
            </div>

            {view === 'entry' && selectedExam && hasStudents && !isClosedYear && (
              <div className="mx-toolbar-actions">
                {!editMode ? (
                  <button type="button" className="btn btn-primary" onClick={() => setEditMode(true)}>
                    Edit Marks
                  </button>
                ) : (
                  <>
                    <button type="button" className="btn btn-secondary" onClick={handleDiscard}>
                      Cancel
                    </button>
                    <button type="button" className="btn btn-primary" onClick={handleSave} disabled={saving || !dirty}>
                      {saving ? 'Saving…' : 'Save Marks'}
                    </button>
                  </>
                )}
              </div>
            )}

            {view === 'results' && selectedExam && results.length > 0 && (
              <div className="mx-toolbar-actions">
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => openSignedPdf('/pdf/token/report/results', '/pdf/report/results', { exam_id: selectedExam, class_id: selectedClass })
                    .catch(() => toast.error('Could not prepare result report PDF'))}
                >
                  Result Sheet PDF
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => openSignedPdfWithPoll(`/pdf/token/marksheet/class/${selectedClass}`, `/pdf/marksheet/class/${selectedClass}`, { exam_id: selectedExam })
                    .catch((err) => toast.error(err?.message || 'Could not prepare marksheets PDF'))}
                >
                  All Marksheets PDF
                </button>
              </div>
            )}
          </div>

          {/* ── TAB: MARKS ENTRY ── */}
          {view === 'entry' && (
            <>
              {!selectedExam ? (
                <div className="card">
                  <EmptyState
                    title={exams.length === 0 ? 'No exams created yet' : 'Select an exam'}
                    description={
                      exams.length === 0
                        ? (isTeacher ? 'Ask an admin to create an exam for this class.' : 'Click "+ New Exam" above to create your first exam.')
                        : 'Pick an exam from the dropdown above to enter or review marks.'
                    }
                    action={!isTeacher && !isClosedYear && exams.length === 0 && (
                      <button type="button" className="btn btn-primary" onClick={() => setShowCreateExam(true)}>
                        + Create First Exam
                      </button>
                    )}
                  />
                </div>
              ) : (
                <div className="card" style={{ overflow: 'hidden' }}>
                  {loadingGrid ? (
                    <table className="data-table"><TableSkeleton rows={8} cols={5} /></table>
                  ) : !hasSubjects ? (
                    <div style={{ padding: 20 }}>
                      <InlineBanner
                        type="warning"
                        title="No subjects found for this class"
                        message={isTeacher
                          ? 'Ask your admin to add subjects in the Subjects tab.'
                          : 'Switch to the Subjects tab to add subjects or load GSEB defaults.'}
                      />
                    </div>
                  ) : !hasStudents ? (
                    <EmptyState
                      title={`No students enrolled in ${selectedClassMeta?.name || 'this class'}`}
                      description={isTeacher
                        ? 'Contact your admin to assign students to this class.'
                        : 'Add students first, then come back to enter marks.'}
                      action={!isTeacher && <Link to="/students/new" className="btn btn-primary btn-sm">Add Students</Link>}
                    />
                  ) : (
                    <>
                      {/* Subject Pill Bar (one-tap subject switching on mobile & desktop!) */}
                      <div className="mx-subject-pills" role="tablist" aria-label="Filter by subject">
                        <button
                          type="button"
                          className={`mx-pill ${subjectFilter === 'all' ? 'active' : ''}`}
                          onClick={() => handleSelectSubjectFilter('all')}
                        >
                          All ({gridData.subjects.length})
                        </button>
                        {gridData.subjects.map((sub) => (
                          <button
                            key={sub.id}
                            type="button"
                            className={`mx-pill ${String(subjectFilter) === String(sub.id) ? 'active' : ''}`}
                            onClick={() => handleSelectSubjectFilter(String(sub.id))}
                          >
                            {sub.name}
                            <span className="mx-pill-max">/{sub.max_theory}{sub.max_practical > 0 ? `+${sub.max_practical}` : ''}</span>
                          </button>
                        ))}
                      </div>

                      {/* Subtle Status Strip */}
                      <div className="mx-status-strip">
                        <div className="mx-chips">
                          <span className={`mx-chip ${editMode ? 'editing' : 'viewing'}`}>
                            {editMode ? 'Editing' : 'Read-only'}
                          </span>
                          {hasCustomConfig && (
                            <span className="mx-chip brand">Custom max marks</span>
                          )}
                          {dirty && (
                            <span className="mx-chip warning">
                              Draft saved{draftSavedAt ? ` · ${new Date(draftSavedAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : ''}
                            </span>
                          )}
                          {entryStats.invalid > 0 && (
                            <span className="mx-chip danger">{entryStats.invalid} out of range</span>
                          )}
                        </div>
                        <span style={{ color: 'var(--text-tertiary)', fontWeight: 600 }}>
                          {isCompact
                            ? (visibleSubjects.length === 1 ? 'Single-subject speed view' : 'Showing all subjects')
                            : (editMode ? 'Press Enter or ↓ to jump down' : `${gridData.students.length} students`)}
                        </span>
                      </div>

                      {/* Mobile View */}
                      {isCompact ? (
                        <div className="mx-mobile-list">
                          {gridData.students.map((student) => (
                            <MobileStudentMarks
                              key={student.student_id}
                              student={student}
                              subjects={visibleSubjects}
                              marks={localMarks[student.student_id] || {}}
                              onChange={handleMarkChange}
                              canEditSubject={canEditSubject}
                              editMode={editMode}
                            />
                          ))}
                        </div>
                      ) : (
                        /* Desktop Spreadsheet Grid */
                        <div
                          className="mx-grid-scroll"
                          ref={marksGridRef}
                          onScroll={(e) => {
                            setGridScrollTop(e.currentTarget.scrollTop)
                            setGridViewportHeight(e.currentTarget.clientHeight || 620)
                          }}
                        >
                          <table className="mx-table">
                            <thead>
                              <tr>
                                <th className="mx-sticky-student">Student</th>
                                {visibleSubjects.map((sub) => (
                                  <th key={sub.id} style={{ minWidth: sub.max_practical > 0 ? 180 : 126 }}>
                                    <div className="mx-sub-head-name">{sub.name}</div>
                                    <div className="mx-sub-head-max">
                                      T/{sub.max_theory}{sub.max_practical > 0 ? ` · P/${sub.max_practical}` : ''}
                                      {sub.has_custom_config ? ' (custom)' : ''}
                                    </div>
                                  </th>
                                ))}
                              </tr>
                            </thead>
                            <tbody>
                              {virtualRows.topPadding > 0 && (
                                <tr aria-hidden="true">
                                  <td colSpan={visibleSubjects.length + 1} style={{ height: virtualRows.topPadding, padding: 0, border: 0 }} />
                                </tr>
                              )}
                              {virtualRows.rows.map(({ student, index }) => (
                                <MarksGridRow
                                  key={student.student_id}
                                  student={student}
                                  subjects={visibleSubjects}
                                  marks={localMarks[student.student_id] || {}}
                                  rowIndex={index}
                                  onChange={handleMarkChange}
                                  canEditSubject={canEditSubject}
                                  editMode={editMode}
                                  onKeyNav={handleKeyNav}
                                />
                              ))}
                              {virtualRows.bottomPadding > 0 && (
                                <tr aria-hidden="true">
                                  <td colSpan={visibleSubjects.length + 1} style={{ height: virtualRows.bottomPadding, padding: 0, border: 0 }} />
                                </tr>
                              )}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}
            </>
          )}

          {/* ── TAB: RESULTS ── */}
          {view === 'results' && (
            <>
              {!selectedExam ? (
                <div className="card">
                  <EmptyState
                    title="Select an exam"
                    description="Choose an exam above to view calculated ranks, percentages, and marksheets."
                  />
                </div>
              ) : loadingResults ? (
                <div className="card"><table className="data-table"><TableSkeleton rows={6} cols={7} /></table></div>
              ) : results.length === 0 ? (
                <div className="card">
                  <EmptyState
                    title="No results yet"
                    description="Save marks in the Marks tab first to generate results."
                  />
                </div>
              ) : (
                <>
                  <div className="mx-results-summary">
                    <div className="mx-stat">
                      <span className="mx-stat-label">Pass rate</span>
                      <span className="mx-stat-value" style={{ color: 'var(--success-600)' }}>{resultStats.passPct}%</span>
                      <span className="mx-stat-note">{results.length} students</span>
                    </div>
                    <div className="mx-stat">
                      <span className="mx-stat-label">Average</span>
                      <span className="mx-stat-value">{resultStats.avg}%</span>
                      <span className="mx-stat-note">Class mean</span>
                    </div>
                    <div className="mx-stat">
                      <span className="mx-stat-label">Highest</span>
                      <span className="mx-stat-value" style={{ color: 'var(--brand-600)' }}>{resultStats.highest.toFixed(1)}%</span>
                      <span className="mx-stat-note">Top score</span>
                    </div>
                    <div className="mx-stat">
                      <span className="mx-stat-label">Failed</span>
                      <span className="mx-stat-value" style={{ color: resultStats.failed > 0 ? '#dc2626' : 'var(--text-primary)' }}>
                        {resultStats.failed}
                      </span>
                      <span className="mx-stat-note">Need attention</span>
                    </div>
                  </div>

                  <div className="card" style={{ overflow: isCompact ? 'hidden' : 'auto' }}>
                    {isCompact ? (
                      <div>
                        {results.map((r) => (
                          <div key={r.student_id} className="mx-result-card">
                            <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
                              <span style={{
                                minWidth: 32, height: 28, borderRadius: 8,
                                display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                                fontSize: 12, fontWeight: 800,
                                background: r.class_rank === 1 ? '#fef3c7' : 'var(--gray-100)',
                                color: r.class_rank === 1 ? '#b45309' : 'var(--text-secondary)',
                              }}>
                                #{r.class_rank}
                              </span>
                              <div style={{ minWidth: 0 }}>
                                <div className="mx-mobile-student-name">{r.student_name}</div>
                                <div className="mx-mobile-student-meta">
                                  Roll {r.roll_number || '—'} · {Math.round(r.total_marks)}/{Math.round(r.max_marks)} ({Number(r.percentage).toFixed(1)}%)
                                </div>
                              </div>
                            </div>
                            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 5, flexShrink: 0 }}>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                                <GradeBadge grade={r.grade} />
                                <span style={{
                                  fontSize: 10.5, fontWeight: 800, padding: '2px 7px', borderRadius: 999,
                                  background: r.result === 'PASS' ? 'var(--success-100)' : 'var(--danger-100)',
                                  color: r.result === 'PASS' ? 'var(--success-700)' : 'var(--danger-700)',
                                }}>
                                  {r.result}
                                </span>
                              </div>
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                style={{ padding: '2px 6px', fontSize: 11.5, color: 'var(--brand-700)' }}
                                onClick={() => openSignedPdf(
                                  `/pdf/token/marksheet/student/${r.student_id}`,
                                  `/pdf/marksheet/student/${r.student_id}`,
                                  { exam_id: selectedExam, class_id: selectedClass },
                                ).catch(() => toast.error('Could not prepare marksheet PDF'))}
                              >
                                Marksheet PDF
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <table className="data-table" style={{ minWidth: 720 }}>
                        <thead>
                          <tr>
                            <th>Rank</th>
                            <th>Student</th>
                            <th>Roll</th>
                            <th>Total</th>
                            <th style={{ textAlign: 'center' }}>%</th>
                            <th style={{ textAlign: 'center' }}>CGPA</th>
                            <th style={{ textAlign: 'center' }}>Grade</th>
                            <th style={{ textAlign: 'center' }}>Result</th>
                            <th style={{ textAlign: 'center' }}>PDF</th>
                          </tr>
                        </thead>
                        <tbody>
                          {results.map((r) => (
                            <tr key={r.student_id}>
                              <td>
                                <span style={{
                                  display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                                  width: 28, height: 22, borderRadius: 6, fontSize: 11.5, fontWeight: 800,
                                  background: r.class_rank === 1 ? '#fef3c7' : r.class_rank <= 3 ? 'var(--gray-100)' : 'transparent',
                                  color: r.class_rank === 1 ? '#b45309' : 'var(--text-secondary)',
                                }}>
                                  #{r.class_rank}
                                </span>
                              </td>
                              <td style={{ fontWeight: 600 }}>{r.student_name}</td>
                              <td className="mono" style={{ color: 'var(--text-tertiary)', fontSize: 12 }}>{r.roll_number || '—'}</td>
                              <td className="mono" style={{ fontWeight: 600 }}>{Math.round(r.total_marks)}/{Math.round(r.max_marks)}</td>
                              <td style={{ textAlign: 'center', fontWeight: 700, color: 'var(--brand-600)' }}>{Number(r.percentage).toFixed(1)}%</td>
                              <td style={{ textAlign: 'center', fontWeight: 700 }}>{r.cgpa}</td>
                              <td style={{ textAlign: 'center' }}><GradeBadge grade={r.grade} /></td>
                              <td style={{ textAlign: 'center' }}>
                                <span style={{
                                  fontSize: 11.5, fontWeight: 800, padding: '3px 9px', borderRadius: 999,
                                  background: r.result === 'PASS' ? 'var(--success-100)' : 'var(--danger-100)',
                                  color: r.result === 'PASS' ? 'var(--success-700)' : 'var(--danger-700)',
                                }}>
                                  {r.result}
                                </span>
                              </td>
                              <td style={{ textAlign: 'center' }}>
                                <button
                                  type="button"
                                  className="btn btn-ghost btn-sm"
                                  style={{ color: 'var(--brand-700)', fontWeight: 700 }}
                                  onClick={() => openSignedPdf(
                                    `/pdf/token/marksheet/student/${r.student_id}`,
                                    `/pdf/marksheet/student/${r.student_id}`,
                                    { exam_id: selectedExam, class_id: selectedClass },
                                  ).catch(() => toast.error('Could not prepare marksheet PDF'))}
                                >
                                  PDF
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                </>
              )}
            </>
          )}

          {/* ── TAB: SUBJECTS ── */}
          {view === 'subjects' && !isTeacher && (
            <SubjectManagerPanel
              classId={selectedClass}
              isClosedYear={isClosedYear}
              onSubjectsChanged={() => {
                if (selectedExam) loadGrid()
              }}
            />
          )}
        </>
      )}

      {/* Sticky Save Bar while editing */}
      {showStickySave && (
        <div className="mx-sticky-save">
          <div className="mx-sticky-save-info">
            <span>{dirty ? 'Unsaved mark changes' : 'Edit mode active'}</span>
            <span className="mx-sticky-save-sub">
              {entryStats.invalid > 0
                ? `${entryStats.invalid} value${entryStats.invalid !== 1 ? 's' : ''} out of range`
                : `${entryStats.filled}/${entryStats.editable} filled`}
            </span>
          </div>
          <div className="mx-sticky-save-btns">
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleDiscard}>
              Cancel
            </button>
            <button type="button" className="btn btn-primary btn-sm" disabled={saving || !dirty} onClick={handleSave}>
              {saving ? 'Saving…' : 'Save All'}
            </button>
          </div>
        </div>
      )}

      {/* Modals */}
      <CreateExamModal
        open={showCreateExam}
        classId={selectedClass}
        classLabel={selectedClassLabel}
        academicYearId={selectedYear}
        onClose={() => setShowCreateExam(false)}
        onCreated={async (created) => {
          const list = await loadExams(selectedClass)
          const createdId = created?.id || list[list.length - 1]?.id
          if (createdId) {
            setSelectedExam(String(createdId))
            setView('entry')
          }
        }}
      />

      <ExamSettingsModal
        open={showExamSettings}
        exam={selectedExamObj}
        classId={selectedClass}
        classLabel={selectedClassLabel}
        isClosedYear={isClosedYear}
        onClose={() => setShowExamSettings(false)}
        onConfigSaved={() => loadGrid()}
        onExamDeleted={async () => {
          setSelectedExam('')
          setGridData(null)
          setResults([])
          await loadExams(selectedClass)
        }}
      />
    </div>
  )
}

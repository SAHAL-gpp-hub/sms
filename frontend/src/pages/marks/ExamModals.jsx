import { useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import { extractError, marksAPI } from '../../services/api'
import { ConfirmModal, InlineBanner } from '../../components/UI'

const EXAM_PRESETS = [
  'Unit Test 1',
  'Unit Test 2',
  'Unit Test 3',
  'Mid-Term',
  'Half-Yearly',
  'Preliminary',
  'Annual',
  'Practical',
]

export function CreateExamModal({
  open,
  classId,
  classLabel,
  academicYearId,
  onClose,
  onCreated,
}) {
  const [name, setName] = useState('')
  const [examDate, setExamDate] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (open) {
      setName('')
      setExamDate('')
    }
  }, [open])

  if (!open) return null

  const handleSubmit = async (e) => {
    e.preventDefault()
    const trimmed = name.trim()
    if (!trimmed) {
      toast.error('Enter an exam name')
      return
    }
    setSaving(true)
    try {
      const res = await marksAPI.createExam({
        name: trimmed,
        class_id: parseInt(classId, 10),
        academic_year_id: parseInt(academicYearId, 10),
        exam_date: examDate || null,
      })
      toast.success(`Exam "${trimmed}" created`)
      onCreated?.(res.data)
      onClose()
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="mx-modal-backdrop" onClick={onClose}>
      <form className="mx-modal" onClick={(e) => e.stopPropagation()} onSubmit={handleSubmit}>
        <div className="mx-modal-head">
          <div>
            <h3 className="mx-modal-title">Create New Exam</h3>
            <div className="mx-modal-sub">{classLabel}</div>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close">
            ✕
          </button>
        </div>

        <div className="mx-modal-body">
          <div className="mx-field">
            <span className="mx-field-label">Quick pick</span>
            <div className="mx-chip-picker">
              {EXAM_PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  className={`mx-type-chip ${name === preset ? 'active' : ''}`}
                  onClick={() => setName(preset)}
                >
                  {preset}
                </button>
              ))}
            </div>
          </div>

          <div className="mx-field">
            <label className="mx-field-label" htmlFor="mx-new-exam-name">Exam name *</label>
            <input
              id="mx-new-exam-name"
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Unit Test 1, Final Exam"
              autoFocus
            />
          </div>

          <div className="mx-field">
            <label className="mx-field-label" htmlFor="mx-new-exam-date">Exam date (optional)</label>
            <input
              id="mx-new-exam-date"
              type="date"
              className="input"
              value={examDate}
              onChange={(e) => setExamDate(e.target.value)}
            />
          </div>

          <div style={{ fontSize: 12, color: 'var(--text-secondary)', lineHeight: 1.5 }}>
            Tip: After creating the exam, open <strong>Exam Settings</strong> if you want custom max marks (e.g., 25 for Unit Test instead of 100).
          </div>
        </div>

        <div className="mx-modal-foot">
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn btn-primary" disabled={saving || !name.trim()}>
            {saving ? 'Creating…' : 'Create & Open Exam'}
          </button>
        </div>
      </form>
    </div>
  )
}

export function ExamSettingsModal({
  open,
  exam,
  classId,
  classLabel,
  isClosedYear,
  onClose,
  onConfigSaved,
  onExamDeleted,
}) {
  const [subjects, setSubjects] = useState([])
  const [configs, setConfigs] = useState({})
  const [useCustom, setUseCustom] = useState({})
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [deleting, setDeleting] = useState(false)

  useEffect(() => {
    if (!open || !exam?.id || !classId) return
    setLoading(true)
    Promise.all([
      marksAPI.getSubjects(classId),
      marksAPI.getExamConfigs(exam.id),
    ])
      .then(([subRes, cfgRes]) => {
        const subs = subRes.data || []
        setSubjects(subs)
        const cfgMap = {}
        const useMap = {}
        ;(cfgRes.data || []).forEach((c) => {
          cfgMap[c.subject_id] = { max_theory: c.max_theory, max_practical: c.max_practical }
          useMap[c.subject_id] = true
        })
        subs.forEach((s) => {
          if (!cfgMap[s.id]) {
            cfgMap[s.id] = { max_theory: s.max_theory, max_practical: s.max_practical }
            useMap[s.id] = false
          }
        })
        setConfigs(cfgMap)
        setUseCustom(useMap)
      })
      .catch(() => toast.error('Failed to load exam settings'))
      .finally(() => setLoading(false))
  }, [open, exam?.id, classId])

  if (!open || !exam) return null

  const handleApplyAll = (val) => {
    const newCfg = { ...configs }
    const newUse = { ...useCustom }
    subjects.forEach((s) => {
      newCfg[s.id] = {
        max_theory: val,
        max_practical: configs[s.id]?.max_practical ?? s.max_practical ?? 0,
      }
      newUse[s.id] = true
    })
    setConfigs(newCfg)
    setUseCustom(newUse)
  }

  const handleSave = async () => {
    setSaving(true)
    try {
      const payload = subjects
        .filter((s) => useCustom[s.id])
        .map((s) => ({
          subject_id: s.id,
          max_theory: parseInt(configs[s.id]?.max_theory, 10) || s.max_theory,
          max_practical: parseInt(configs[s.id]?.max_practical, 10) || 0,
        }))
      await marksAPI.setExamConfigs(exam.id, payload)
      toast.success(
        payload.length === 0
          ? 'Using default subject max marks'
          : `Saved custom max marks for ${payload.length} subject${payload.length !== 1 ? 's' : ''}`
      )
      onConfigSaved?.()
      onClose()
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setSaving(false)
    }
  }

  const handleReset = async () => {
    setSaving(true)
    try {
      await marksAPI.clearExamConfigs(exam.id)
      const newCfg = {}
      const newUse = {}
      subjects.forEach((s) => {
        newCfg[s.id] = { max_theory: s.max_theory, max_practical: s.max_practical }
        newUse[s.id] = false
      })
      setConfigs(newCfg)
      setUseCustom(newUse)
      toast.success('Reset to default subject max marks')
      onConfigSaved?.()
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setSaving(false)
    }
  }

  const handleDeleteExam = async () => {
    setDeleting(true)
    try {
      await marksAPI.deleteExam(exam.id)
      toast.success(`Deleted exam "${exam.name}"`)
      setConfirmDelete(false)
      onExamDeleted?.(exam.id)
      onClose()
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setDeleting(false)
    }
  }

  const hasCustom = subjects.some((s) => useCustom[s.id])

  return (
    <>
      <div className="mx-modal-backdrop" onClick={onClose}>
        <div className="mx-modal" onClick={(e) => e.stopPropagation()}>
          <div className="mx-modal-head">
            <div>
              <h3 className="mx-modal-title">Exam Settings — {exam.name}</h3>
              <div className="mx-modal-sub">
                {classLabel}
                {exam.exam_date ? ` · ${new Date(exam.exam_date).toLocaleDateString('en-IN')}` : ''}
              </div>
            </div>
            <button type="button" className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close">
              ✕
            </button>
          </div>

          <div className="mx-modal-body">
            {loading ? (
              <div style={{ padding: 20, textAlign: 'center', color: 'var(--text-tertiary)' }}>
                Loading exam configuration…
              </div>
            ) : subjects.length === 0 ? (
              <InlineBanner
                type="warning"
                title="No subjects defined"
                message="Go to the Subjects tab first to add subjects for this class."
              />
            ) : (
              <>
                <div className="mx-field">
                  <span className="mx-field-label">Quick-set all theory marks</span>
                  <div className="mx-chip-picker">
                    {[20, 25, 40, 50, 80, 100].map((val) => (
                      <button
                        key={val}
                        type="button"
                        className="mx-type-chip"
                        disabled={isClosedYear}
                        onClick={() => handleApplyAll(val)}
                      >
                        {val} marks
                      </button>
                    ))}
                  </div>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: '1fr 72px 72px', gap: 8, padding: '0 12px', fontSize: 11, fontWeight: 800, color: 'var(--text-tertiary)', textTransform: 'uppercase' }}>
                  <span>Subject</span>
                  <span style={{ textAlign: 'center' }}>Theory</span>
                  <span style={{ textAlign: 'center' }}>Pract.</span>
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {subjects.map((sub) => {
                    const isCustom = Boolean(useCustom[sub.id])
                    const cfg = configs[sub.id] || { max_theory: sub.max_theory, max_practical: sub.max_practical }
                    return (
                      <div key={sub.id} className={`mx-config-row ${isCustom ? 'custom' : ''}`}>
                        <label style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0, cursor: 'pointer' }}>
                          <input
                            type="checkbox"
                            checked={isCustom}
                            disabled={isClosedYear}
                            onChange={(e) => setUseCustom((prev) => ({ ...prev, [sub.id]: e.target.checked }))}
                            style={{ accentColor: 'var(--brand-600)' }}
                          />
                          <div style={{ minWidth: 0 }}>
                            <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                              {sub.name}
                            </div>
                            <div style={{ fontSize: 11, color: 'var(--text-tertiary)' }}>
                              Default: {sub.max_theory}{sub.max_practical > 0 ? ` + ${sub.max_practical}` : ''}
                            </div>
                          </div>
                        </label>
                        <input
                          type="number"
                          inputMode="numeric"
                          min="1"
                          className="mx-score-input"
                          style={{ width: '100%' }}
                          disabled={!isCustom || isClosedYear}
                          value={cfg.max_theory}
                          onChange={(e) => setConfigs((prev) => ({
                            ...prev,
                            [sub.id]: { ...prev[sub.id], max_theory: e.target.value },
                          }))}
                        />
                        <input
                          type="number"
                          inputMode="numeric"
                          min="0"
                          className="mx-score-input"
                          style={{ width: '100%' }}
                          disabled={!isCustom || isClosedYear}
                          value={cfg.max_practical}
                          onChange={(e) => setConfigs((prev) => ({
                            ...prev,
                            [sub.id]: { ...prev[sub.id], max_practical: e.target.value },
                          }))}
                        />
                      </div>
                    )
                  })}
                </div>
              </>
            )}

            {!isClosedYear && (
              <div className="mx-danger-zone">
                <div>
                  <div style={{ fontSize: 13, fontWeight: 800, color: '#991b1b' }}>Delete this exam</div>
                  <div style={{ fontSize: '11.5px', color: '#b91c1c' }}>Removes "{exam.name}" from this class.</div>
                </div>
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  onClick={() => setConfirmDelete(true)}
                >
                  Delete Exam
                </button>
              </div>
            )}
          </div>

          <div className="mx-modal-foot">
            {hasCustom && !isClosedYear && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                style={{ marginRight: 'auto' }}
                disabled={saving}
                onClick={handleReset}
              >
                Reset to Defaults
              </button>
            )}
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Cancel
            </button>
            {subjects.length > 0 && !isClosedYear && (
              <button type="button" className="btn btn-primary" disabled={saving} onClick={handleSave}>
                {saving ? 'Saving…' : 'Save Settings'}
              </button>
            )}
          </div>
        </div>
      </div>

      <ConfirmModal
        open={confirmDelete}
        title="Delete Exam"
        message={`Delete "${exam.name}"? If marks were already entered for this exam, the backend will reject deletion or archive safely.`}
        confirmLabel="Delete Exam"
        confirmVariant="danger"
        loading={deleting}
        onConfirm={handleDeleteExam}
        onCancel={() => setConfirmDelete(false)}
      />
    </>
  )
}

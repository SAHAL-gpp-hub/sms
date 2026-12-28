import { useCallback, useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import { extractError, marksAPI } from '../../services/api'
import { ConfirmModal, EmptyState } from '../../components/UI'

const SUBJECT_TYPES = ['Theory', 'Practical', 'Theory+Practical']

export default function SubjectManagerPanel({ classId, isClosedYear, onSubjectsChanged }) {
  const [subjects, setSubjects] = useState([])
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [editTarget, setEditTarget] = useState(null)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const [showInactive, setShowInactive] = useState(false)
  const [seeding, setSeeding] = useState(false)
  const [adding, setAdding] = useState(false)
  const [newForm, setNewForm] = useState({
    name: '',
    max_theory: '100',
    max_practical: '0',
    subject_type: 'Theory',
  })

  const fetchSubjects = useCallback(async () => {
    if (!classId) return
    setLoading(true)
    try {
      const r = await marksAPI.getSubjects(classId, showInactive)
      setSubjects(r.data || [])
    } catch {
      toast.error('Failed to load subjects')
    } finally {
      setLoading(false)
    }
  }, [classId, showInactive])

  useEffect(() => {
    fetchSubjects()
  }, [fetchSubjects])

  const handleSeed = async () => {
    setSeeding(true)
    try {
      const r = await marksAPI.seedSubjects(classId)
      toast.success(r.data?.message || 'GSEB subjects loaded')
      fetchSubjects()
      onSubjectsChanged?.()
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setSeeding(false)
    }
  }

  const handleAdd = async (e) => {
    e.preventDefault()
    if (!newForm.name.trim()) {
      toast.error('Subject name is required')
      return
    }
    const maxT = parseInt(newForm.max_theory, 10)
    const maxP = parseInt(newForm.max_practical || '0', 10)
    if (!maxT || maxT <= 0) {
      toast.error('Max theory marks must be greater than 0')
      return
    }
    if (maxP < 0) {
      toast.error('Max practical marks cannot be negative')
      return
    }

    setAdding(true)
    try {
      await marksAPI.createSubject({
        name: newForm.name.trim(),
        class_id: parseInt(classId, 10),
        max_theory: maxT,
        max_practical: maxP,
        subject_type: newForm.subject_type,
      })
      toast.success(`Added "${newForm.name.trim()}"`)
      setNewForm({ name: '', max_theory: '100', max_practical: '0', subject_type: 'Theory' })
      fetchSubjects()
      onSubjectsChanged?.()
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setAdding(false)
    }
  }

  const handleSaveEdit = async () => {
    if (!editTarget?.name?.trim()) {
      toast.error('Subject name is required')
      return
    }
    const maxT = parseInt(editTarget.max_theory, 10)
    const maxP = parseInt(editTarget.max_practical || '0', 10)
    if (!maxT || maxT <= 0) {
      toast.error('Max theory marks must be greater than 0')
      return
    }
    setSaving(true)
    try {
      await marksAPI.updateSubject(editTarget.id, {
        name: editTarget.name.trim(),
        max_theory: maxT,
        max_practical: maxP,
        subject_type: editTarget.subject_type,
      })
      toast.success('Subject updated')
      setEditTarget(null)
      fetchSubjects()
      onSubjectsChanged?.()
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setSaving(false)
    }
  }

  const handleToggleActive = async (sub) => {
    try {
      await marksAPI.updateSubject(sub.id, { is_active: !sub.is_active })
      toast.success(sub.is_active ? 'Subject hidden' : 'Subject restored')
      fetchSubjects()
      onSubjectsChanged?.()
    } catch (err) {
      toast.error(extractError(err))
    }
  }

  const handleDeleteConfirm = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      const r = await marksAPI.deleteSubject(deleteTarget.id)
      if (r.data?.soft) {
        toast('Subject has mark history — hidden instead of deleted')
      } else {
        toast.success(`"${deleteTarget.name}" deleted`)
      }
      setDeleteTarget(null)
      fetchSubjects()
      onSubjectsChanged?.()
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setDeleting(false)
    }
  }

  const activeCount = subjects.filter((s) => s.is_active).length

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {/* Header + Add Subject */}
      <div className="card" style={{ padding: 16 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 14 }}>
          <div>
            <div style={{ fontSize: 15, fontWeight: 800, color: 'var(--text-primary)' }}>
              Class Subjects ({activeCount})
            </div>
            <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginTop: 2 }}>
              Default max marks per subject. You can override these for any exam in Exam Settings.
            </div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12.5, fontWeight: 600, color: 'var(--text-secondary)', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={showInactive}
                onChange={(e) => setShowInactive(e.target.checked)}
              />
              Show hidden
            </label>
            {!isClosedYear && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={handleSeed} disabled={seeding}>
                {seeding ? 'Loading…' : 'Load GSEB Defaults'}
              </button>
            )}
          </div>
        </div>

        {!isClosedYear && (
          <form className="mx-subj-form-grid" onSubmit={handleAdd}>
            <div className="mx-field mx-subj-name">
              <label className="mx-field-label">Subject name</label>
              <input
                className="input"
                value={newForm.name}
                onChange={(e) => setNewForm((f) => ({ ...f, name: e.target.value }))}
                placeholder="e.g. Mathematics"
              />
            </div>
            <div className="mx-field">
              <label className="mx-field-label">Max theory</label>
              <input
                type="number"
                inputMode="numeric"
                className="input"
                min="1"
                value={newForm.max_theory}
                onChange={(e) => setNewForm((f) => ({ ...f, max_theory: e.target.value }))}
              />
            </div>
            <div className="mx-field">
              <label className="mx-field-label">Max pract.</label>
              <input
                type="number"
                inputMode="numeric"
                className="input"
                min="0"
                value={newForm.max_practical}
                onChange={(e) => setNewForm((f) => ({ ...f, max_practical: e.target.value }))}
              />
            </div>
            <div className="mx-field">
              <label className="mx-field-label">Type</label>
              <select
                className="input"
                value={newForm.subject_type}
                onChange={(e) => setNewForm((f) => ({ ...f, subject_type: e.target.value }))}
              >
                {SUBJECT_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
            </div>
            <button type="submit" className="btn btn-primary mx-subj-submit" disabled={adding} style={{ height: 40 }}>
              {adding ? 'Adding…' : '+ Add'}
            </button>
          </form>
        )}
      </div>

      {/* Subject List */}
      <div className="card" style={{ overflow: 'hidden' }}>
        {loading ? (
          <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-tertiary)' }}>Loading subjects…</div>
        ) : subjects.length === 0 ? (
          <EmptyState
            title="No subjects yet"
            description="Add a subject above or click Load GSEB Defaults."
          />
        ) : (
          <div>
            {subjects.map((sub) => {
              const isEditing = editTarget?.id === sub.id
              return (
                <div
                  key={sub.id}
                  style={{
                    padding: '12px 16px',
                    borderBottom: '1px solid var(--border-subtle)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 12,
                    flexWrap: 'wrap',
                    opacity: sub.is_active ? 1 : 0.6,
                  }}
                >
                  {isEditing ? (
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', width: '100%', alignItems: 'center' }}>
                      <input
                        className="input"
                        style={{ flex: '1 1 160px' }}
                        value={editTarget.name}
                        onChange={(e) => setEditTarget((t) => ({ ...t, name: e.target.value }))}
                      />
                      <input
                        type="number"
                        className="mx-score-input"
                        value={editTarget.max_theory}
                        onChange={(e) => setEditTarget((t) => ({ ...t, max_theory: e.target.value }))}
                      />
                      <input
                        type="number"
                        className="mx-score-input"
                        value={editTarget.max_practical}
                        onChange={(e) => setEditTarget((t) => ({ ...t, max_practical: e.target.value }))}
                      />
                      <select
                        className="input"
                        style={{ width: 'auto' }}
                        value={editTarget.subject_type}
                        onChange={(e) => setEditTarget((t) => ({ ...t, subject_type: e.target.value }))}
                      >
                        {SUBJECT_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
                      </select>
                      <button type="button" className="btn btn-primary btn-sm" disabled={saving} onClick={handleSaveEdit}>
                        {saving ? 'Saving…' : 'Save'}
                      </button>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => setEditTarget(null)}>
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <>
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontSize: 14, fontWeight: 700, color: 'var(--text-primary)' }}>
                          {sub.name}
                          {!sub.is_active && (
                            <span style={{ marginLeft: 8, fontSize: 10.5, fontWeight: 700, color: 'var(--text-tertiary)', background: 'var(--gray-100)', padding: '2px 7px', borderRadius: 999 }}>
                              Hidden
                            </span>
                          )}
                        </div>
                        <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 2 }}>
                          Theory /{sub.max_theory}
                          {sub.max_practical > 0 ? ` · Practical /${sub.max_practical}` : ''}
                          {' · '}{sub.subject_type || 'Theory'}
                        </div>
                      </div>
                      {!isClosedYear && (
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => setEditTarget({ ...sub })}
                          >
                            Edit
                          </button>
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => handleToggleActive(sub)}
                          >
                            {sub.is_active ? 'Hide' : 'Restore'}
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            onClick={() => setDeleteTarget(sub)}
                          >
                            Delete
                          </button>
                        </div>
                      )}
                    </>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="Delete Subject"
        message={`Delete "${deleteTarget?.name}"? If marks exist for this subject, it will be hidden safely instead of removed.`}
        confirmLabel="Delete"
        confirmVariant="danger"
        loading={deleting}
        onConfirm={handleDeleteConfirm}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  )
}

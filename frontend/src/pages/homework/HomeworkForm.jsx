import React, { useState, useEffect } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import toast from 'react-hot-toast'

import { extractError, homeworkAPI, setupAPI, marksAPI } from '../../services/api'
import { getAuthUser, getRole } from '../../services/auth'
import { useAcademicYear } from '../../contexts/academicYearContext'
import { PageHeader, SectionPanel, Select, Field } from '../../components/UI'

export default function HomeworkForm() {
  const { id } = useParams()
  const isEdit = Boolean(id)
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { selectedYearId } = useAcademicYear()

  const [classId, setClassId] = useState('')
  const [subjectId, setSubjectId] = useState('')
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [instructions, setInstructions] = useState('')
  const [dueDate, setDueDate] = useState('')
  const [priority, setPriority] = useState('normal')
  const [estimatedMinutes, setEstimatedMinutes] = useState('30')
  const [status, setStatus] = useState('published')
  const [selectedFile, setSelectedFile] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  // 1. Fetch classes — scoped to teacher's assigned classes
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

  // 2. Fetch subjects for class — pass classId directly (positional arg)
  const subjectsQuery = useQuery({
    queryKey: ['subjects-list', classId],
    enabled: Boolean(classId),
    queryFn: async () => {
      const r = await marksAPI.getSubjects(classId)
      return Array.isArray(r.data) ? r.data : (r.data?.subjects || r.data?.items || [])
    },
  })

  // 3. If edit mode, load existing homework details
  const existingQuery = useQuery({
    queryKey: ['homework-detail', id],
    enabled: isEdit,
    queryFn: async () => {
      const r = await homeworkAPI.getById(id)
      return r.data
    },
  })

  useEffect(() => {
    if (existingQuery.data) {
      const d = existingQuery.data
      setClassId(String(d.class_id))
      setSubjectId(String(d.subject_id))
      setTitle(d.title)
      setDescription(d.description || '')
      setInstructions(d.instructions || '')
      setDueDate(d.due_date)
      setPriority(d.priority)
      setEstimatedMinutes(d.estimated_minutes ? String(d.estimated_minutes) : '30')
      setStatus(d.status)
    }
  }, [existingQuery.data])

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!classId || !subjectId || !title || !dueDate) {
      toast.error('Please fill in all required fields.')
      return
    }

    setSubmitting(true)
    try {
      const payload = {
        class_id: parseInt(classId),
        subject_id: parseInt(subjectId),
        academic_year_id: selectedYearId,
        title,
        description,
        instructions,
        due_date: dueDate,
        priority,
        estimated_minutes: estimatedMinutes ? parseInt(estimatedMinutes) : null,
        status,
      }

      let hwId = id
      if (isEdit) {
        await homeworkAPI.update(id, payload)
        toast.success('Homework updated successfully!')
      } else {
        const res = await homeworkAPI.create(payload)
        hwId = res.data.id
        toast.success('Homework created successfully!')
      }

      // If attachment selected, upload it (separate try so user knows homework was saved)
      if (selectedFile && hwId) {
        if (selectedFile.size > 20 * 1024 * 1024) {
          toast.error('Homework saved, but attachment exceeds the 20MB limit.')
        } else {
          try {
            const formData = new FormData()
            formData.append('file', selectedFile)
            await homeworkAPI.uploadAttachment(hwId, formData)
            toast.success('Attachment uploaded!')
          } catch (uploadErr) {
            toast.error(`Homework saved, but attachment failed: ${extractError(uploadErr)}`)
          }
        }
      }

      queryClient.invalidateQueries({ queryKey: ['homework-list'] })
      navigate('/homework')
    } catch (err) {
      toast.error(extractError(err) || 'Error saving homework.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="page-shell">
      <PageHeader
        title={isEdit ? 'Edit Homework' : 'Create New Homework'}
        subtitle="Fill in the assignment details and attach reference material"
      />

      <form onSubmit={handleSubmit}>
        <SectionPanel title="Assignment Information">
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 16 }}>
            <Field label="Class" required>
              <Select value={classId} onChange={(e) => { setClassId(e.target.value); setSubjectId(''); }} required disabled={isEdit}>
                <option value="">Select Class</option>
                {(classesQuery.data || []).map((c) => (
                  <option key={c.id} value={c.id}>
                    Class {c.name}-{c.division}
                  </option>
                ))}
              </Select>
            </Field>

            <Field label="Subject" required>
              <Select value={subjectId} onChange={(e) => setSubjectId(e.target.value)} required disabled={!classId || isEdit}>
                <option value="">Select Subject</option>
                {(subjectsQuery.data || []).map((s) => (
                  <option key={s.id} value={s.id}>{s.name}</option>
                ))}
              </Select>
            </Field>

            <Field label="Due Date" required>
              <input
                type="date"
                className="input"
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
                required
              />
            </Field>

            <Field label="Priority">
              <Select value={priority} onChange={(e) => setPriority(e.target.value)}>
                <option value="low">Low</option>
                <option value="normal">Normal</option>
                <option value="high">High</option>
                <option value="urgent">Urgent</option>
              </Select>
            </Field>

            <Field label="Estimated Time (minutes)">
              <input
                type="number"
                className="input"
                min="5"
                max="480"
                value={estimatedMinutes}
                onChange={(e) => setEstimatedMinutes(e.target.value)}
              />
            </Field>

            <Field label="Status">
              <Select value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="published">Published</option>
                <option value="draft">Draft</option>
                <option value="archived">Archived</option>
              </Select>
            </Field>
          </div>

          <div style={{ marginTop: 16 }}>
            <Field label="Title" required>
              <input
                type="text"
                className="input"
                placeholder="e.g. Chapter 4 Multiplication Exercises"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                required
              />
            </Field>
          </div>

          <div style={{ marginTop: 16 }}>
            <Field label="Description">
              <textarea
                className="input"
                rows="3"
                placeholder="Overview of what students are expected to complete..."
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </Field>
          </div>

          <div style={{ marginTop: 16 }}>
            <Field label="Specific Instructions">
              <textarea
                className="input"
                rows="2"
                placeholder="e.g. Write answers in notebook and bring to class tomorrow."
                value={instructions}
                onChange={(e) => setInstructions(e.target.value)}
              />
            </Field>
          </div>

          <div style={{ marginTop: 20 }}>
            <Field label="Attachment File (PDF, Image, Word, Max 20MB)">
              <input
                type="file"
                className="input"
                onChange={(e) => setSelectedFile(e.target.files[0] || null)}
              />
            </Field>
          </div>
        </SectionPanel>

        <div className="homework-form-actions" style={{ marginTop: 20, display: 'flex', gap: 12, justifyContent: 'flex-end' }}>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => navigate('/homework')}
          >
            Cancel
          </button>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={submitting}
          >
            {submitting ? 'Saving...' : isEdit ? 'Update Homework' : 'Publish Homework'}
          </button>
        </div>
        <style>{`
          @media (max-width: 640px) {
            .homework-form-actions { flex-direction: column-reverse; }
            .homework-form-actions .btn { width: 100%; }
          }
        `}</style>
      </form>
    </div>
  )
}
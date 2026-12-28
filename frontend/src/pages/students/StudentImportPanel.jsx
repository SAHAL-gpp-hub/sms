import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'

import { ConfirmModal, SectionPanel } from '../../components/UI'
import { extractError, studentImportAPI } from '../../services/api'

const statusColor = {
  ready: 'var(--success-700)',
  invalid: 'var(--danger-600)',
}

const statusBg = {
  ready: 'var(--success-50)',
  invalid: 'var(--danger-50)',
}

// ── Small inline icon set (replaces emoji, matches existing stroke style) ──
const Icon = {
  layers: (props) => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <polygon points="12 2 2 7 12 12 22 7 12 2" />
      <polyline points="2 17 12 22 22 17" />
      <polyline points="2 12 12 17 22 12" />
    </svg>
  ),
  fileCheck: (props) => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <polyline points="14 2 14 8 20 8" />
      <path d="M9 15l2 2 4-4" />
    </svg>
  ),
  alertTriangle: (props) => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
      <line x1="12" y1="9" x2="12" y2="13" />
      <line x1="12" y1="17" x2="12.01" y2="17" />
    </svg>
  ),
  rotateCcw: (props) => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <polyline points="1 4 1 10 7 10" />
      <path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10" />
    </svg>
  ),
  fileText: (props) => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <polyline points="14 2 14 8 20 8" />
      <line x1="16" y1="13" x2="8" y2="13" />
      <line x1="16" y1="17" x2="8" y2="17" />
    </svg>
  ),
  checkCircle: (props) => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" />
      <polyline points="22 4 12 14.01 9 11.01" />
    </svg>
  ),
  copy: (props) => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
      <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
    </svg>
  ),
  xCircle: (props) => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <circle cx="12" cy="12" r="10" />
      <line x1="15" y1="9" x2="9" y2="15" />
      <line x1="9" y1="9" x2="15" y2="15" />
    </svg>
  ),
  download: (props) => (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="7 10 12 15 17 10" />
      <line x1="12" y1="15" x2="12" y2="3" />
    </svg>
  ),
  info: (props) => (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <circle cx="12" cy="12" r="10" />
      <line x1="12" y1="16" x2="12" y2="12" />
      <line x1="12" y1="8" x2="12.01" y2="8" />
    </svg>
  ),
  check: (props) => (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <polyline points="20 6 9 17 4 12" />
    </svg>
  ),
  checkCircleFilled: (props) => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M9 12l2 2 4-4m6 2a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" />
    </svg>
  ),
  upload: (props) => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M7 16a4 4 0 0 1-.88-7.903A5 5 0 1 1 15.9 6L16 6a5 5 0 0 1 1 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
    </svg>
  ),
}

// ── KPI card: icon badge + optional pill + big number + label ──
// Sizes scale up on desktop now that the grid stretches to fill the row;
// mobile keeps its original compact sizing untouched.
function KpiCard({ icon, iconColor, iconBg, value, label, pillText, pillColor, pillBg, isMobile }) {
  return (
    <div
      style={{
        background: 'var(--surface-0)',
        border: '1px solid var(--border-default)',
        borderRadius: isMobile ? 12 : 14,
        padding: isMobile ? '14px 16px' : '18px 20px',
        display: 'flex',
        flexDirection: 'column',
        gap: isMobile ? 12 : 16,
        minWidth: 0,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <div
          style={{
            width: isMobile ? 34 : 42,
            height: isMobile ? 34 : 42,
            borderRadius: '50%',
            background: iconBg,
            color: iconColor,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
          }}
        >
          {icon}
        </div>
        {pillText && (
          <span
            style={{
              fontSize: isMobile ? 11 : 12,
              fontWeight: 700,
              color: pillColor,
              background: pillBg,
              padding: isMobile ? '3px 8px' : '4px 10px',
              borderRadius: 20,
              whiteSpace: 'nowrap',
            }}
          >
            {pillText}
          </span>
        )}
      </div>
      <div>
        <div style={{ fontSize: isMobile ? 22 : 28, fontWeight: 800, color: 'var(--text-primary)', lineHeight: 1.2 }}>{value}</div>
        <div style={{ fontSize: isMobile ? 12.5 : 13.5, color: 'var(--text-secondary)', marginTop: 2 }}>{label}</div>
      </div>
    </div>
  )
}

// Shared KPI grid. Cards no longer cap out at a fixed max width — on desktop
// they stretch (1fr) to fill the full row instead of leaving empty space
// when there are fewer cards than would fill a fixed-width grid.
const kpiGridStyle = (isMobile) => ({
  display: 'grid',
  gap: isMobile ? '10px' : '12px',
  gridTemplateColumns: isMobile
    ? 'repeat(2, 1fr)'
    : 'repeat(auto-fit, minmax(160px, 1fr))',
})

function useIsMobile() {
  const [isMobile, setIsMobile] = useState(() => (
    typeof window !== 'undefined' ? window.innerWidth < 640 : false
  ))
  useEffect(() => {
    if (typeof window === 'undefined') return undefined
    const handleResize = () => setIsMobile(window.innerWidth < 640)
    window.addEventListener('resize', handleResize)
    return () => window.removeEventListener('resize', handleResize)
  }, [])
  return isMobile
}

export default function StudentImportPanel() {
  const queryClient = useQueryClient()
  const [file, setFile] = useState(null)
  const [createMissingClasses, setCreateMissingClasses] = useState(false)
  const [preview, setPreview] = useState(null)
  const [previewing, setPreviewing] = useState(false)
  const [importing, setImporting] = useState(false)
  const [rollbackTarget, setRollbackTarget] = useState(null)
  const [rollingBack, setRollingBack] = useState(false)

  useEffect(() => {
    setPreview(null)
  }, [file, createMissingClasses])

  const batchesQuery = useQuery({
    queryKey: ['student-import-batches'],
    queryFn: async () => {
      const res = await studentImportAPI.listBatches()
      return res.data || { summary: {}, items: [] }
    },
  })

  const importSummary = batchesQuery.data?.summary || {}
  const recentBatches = batchesQuery.data?.items || []
  const readyRows = preview?.summary?.ready_rows || 0
  const previewRows = useMemo(() => preview?.rows || [], [preview])
  const issueRows = useMemo(
    () => (preview?.rows || []).filter(row => row.status !== 'ready' || row.issues?.length || row.warnings?.length),
    [preview]
  )

  const handleDownload = async (type) => {
    try {
      if (type === 'template') await studentImportAPI.downloadTemplate()
      else await studentImportAPI.downloadSample()
    } catch (err) {
      toast.error(extractError(err))
    }
  }

  const handlePreview = async () => {
    if (!file) {
      toast.error('Choose a CSV or XLSX file first')
      return
    }
    setPreviewing(true)
    try {
      const res = await studentImportAPI.preview(file, { createMissingClasses })
      setPreview(res.data)
      toast.success('Import preview generated')
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setPreviewing(false)
    }
  }

  const handleDownloadIssueReport = () => {
    if (!issueRows.length) {
      toast('No validation issues to download', { icon: <Icon.info style={{ color: 'var(--text-tertiary)' }} /> })
      return
    }
    const escape = value => `"${String(value ?? '').replace(/"/g, '""')}"`
    const csv = [
      ['row', 'student', 'external_id', 'class', 'status', 'action', 'issues', 'warnings'].map(escape).join(','),
      ...issueRows.map(row => [
        row.row_number,
        row.name_en || '',
        row.student_id || row.gr_number || '',
        `${row.class_name || ''}${row.division ? `-${row.division}` : ''}`,
        row.status || '',
        row.action || '',
        (row.issues || []).join('; '),
        (row.warnings || []).join('; '),
      ].map(escape).join(',')),
    ].join('\n')
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `student-import-issues-${new Date().toISOString().slice(0, 10)}.csv`
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  }

  const handleImport = async () => {
    if (!file) {
      toast.error('Choose a CSV or XLSX file first')
      return
    }
    if (!preview) {
      toast.error('Generate a preview before importing')
      return
    }
    setImporting(true)
    try {
      const res = await studentImportAPI.commit(file, { createMissingClasses })
      toast.success(`Imported ${res.data?.batch?.imported_rows || 0} student record(s)`)
      setPreview(null)
      setFile(null)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['students'] }),
        queryClient.invalidateQueries({ queryKey: ['student-import-batches'] }),
      ])
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setImporting(false)
    }
  }

  const handleRollback = async () => {
    if (!rollbackTarget) return
    setRollingBack(true)
    try {
      const res = await studentImportAPI.rollbackBatch(rollbackTarget.id)
      toast.success(`Rollback finished for batch #${res.data?.batch_id}`)
      setRollbackTarget(null)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['students'] }),
        queryClient.invalidateQueries({ queryKey: ['student-import-batches'] }),
      ])
    } catch (err) {
      toast.error(extractError(err))
    } finally {
      setRollingBack(false)
    }
  }

  const [searchParams] = useSearchParams()
  const isMobile = useIsMobile()
  const [showImportPanel, setShowImportPanel] = useState(() => searchParams.get('import') === '1')
  const [showBatches, setShowBatches] = useState(false)

  const skipRate = importSummary.total_rows
    ? Math.round(((importSummary.skipped_rows || 0) / importSummary.total_rows) * 100)
    : 0

  return (
    <div style={{ display: 'grid', gap: '12px', marginBottom: '16px' }}>
      {/* ── Upload Section (collapsible so Students list stays above the fold) ── */}
      <section className="section-panel">
        <button
          type="button"
          onClick={() => setShowImportPanel(v => !v)}
          aria-expanded={showImportPanel}
          style={{
            width: '100%',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
            padding: '11px 16px',
            border: 'none',
            borderBottom: showImportPanel ? '1px solid var(--border-subtle)' : 'none',
            background: 'transparent',
            cursor: 'pointer',
            textAlign: 'left',
            fontFamily: 'inherit',
            color: 'var(--text-primary)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', minWidth: 0, flexWrap: 'wrap' }}>
            <span className="section-title" style={{ margin: 0 }}>Import old school data</span>
            <span style={{ fontSize: '12px', color: 'var(--text-tertiary)', fontWeight: 500 }}>CSV / XLSX</span>
          </div>
          <span style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '5px',
            fontSize: '12.5px',
            fontWeight: 700,
            color: 'var(--brand-700)',
            whiteSpace: 'nowrap',
            flexShrink: 0,
          }}>
            {showImportPanel ? 'Hide' : 'Import'}
            <svg
              width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
              strokeLinecap="round" strokeLinejoin="round"
              style={{ transform: showImportPanel ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.18s ease' }}
            >
              <polyline points="6 9 12 15 18 9" />
            </svg>
          </span>
        </button>
        {showImportPanel && (
        <div className="section-panel-body">
          {!isMobile && (
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', marginBottom: '12px' }}>
              <button className="btn btn-secondary btn-sm" onClick={() => handleDownload('template')}>Template</button>
              <button className="btn btn-secondary btn-sm" onClick={() => handleDownload('sample')}>Sample</button>
            </div>
          )}
        <div style={{ display: 'grid', gap: '14px' }}>
          {/* Mobile: stacked layout */}
          {isMobile ? (
            <>
              <div>
                <label className="label">Import file</label>
                <div
                  style={{
                    border: file ? '2px solid var(--success-300)' : '2px dashed var(--border-default)',
                    borderRadius: 12,
                    padding: '16px',
                    textAlign: 'center',
                    cursor: 'pointer',
                    background: file ? 'var(--success-50)' : 'var(--surface-1)',
                    transition: 'all 0.15s',
                  }}
                  onClick={() => document.getElementById('import-file-input')?.click()}
                >
                  <input
                    id="import-file-input"
                    type="file"
                    accept=".csv,.xlsx"
                    onChange={e => setFile(e.target.files?.[0] || null)}
                    style={{ display: 'none' }}
                  />
                  {file ? (
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
                      <Icon.checkCircleFilled style={{ color: 'var(--success-600)' }} />
                      <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--success-700)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 200 }}>{file.name}</span>
                    </div>
                  ) : (
                    <>
                      <Icon.upload style={{ color: 'var(--text-tertiary)' }} />
                      <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-secondary)', marginTop: 6 }}>Tap to upload CSV or XLSX</div>
                    </>
                  )}
                </div>
              </div>

              <label style={{ display: 'flex', alignItems: 'center', gap: '10px', fontSize: '14px', color: 'var(--text-secondary)', cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={createMissingClasses}
                  onChange={e => setCreateMissingClasses(e.target.checked)}
                  style={{ width: 20, height: 20 }}
                />
                Create missing classes
              </label>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
                <button className="btn btn-secondary" style={{ width: '100%' }} onClick={handlePreview} disabled={previewing || importing}>
                  {previewing ? 'Previewing…' : 'Preview'}
                </button>
                <button className="btn btn-primary" style={{ width: '100%' }} onClick={handleImport} disabled={importing || previewing || !preview || readyRows === 0}>
                  {importing ? 'Importing…' : 'Import'}
                </button>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <button className="btn btn-ghost btn-sm" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6 }} onClick={() => handleDownload('template')}>
                  <Icon.download /> Template
                </button>
                <button className="btn btn-ghost btn-sm" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6 }} onClick={() => handleDownload('sample')}>
                  <Icon.download /> Sample
                </button>
              </div>

              <div style={{ fontSize: '12px', color: 'var(--text-tertiary)', lineHeight: 1.5, padding: '10px 12px', background: 'var(--surface-1)', borderRadius: 10 }}>
                <strong>Required:</strong> name, DOB, gender, class, father name, admission date. Contact is optional. Numeric GR numbers are auto-prefixed (PP- / PR- / SEC-).
              </div>
            </>
          ) : (
            /* Desktop: dropzone-style layout matching the mobile pattern,
               laid out horizontally so it reads as one clear action row. */
            <div
              className="card"
              style={{
                display: 'flex',
                alignItems: 'stretch',
                gap: 16,
                padding: '16px 18px',
                background: 'var(--surface-1)',
                border: '1px solid var(--border-default)',
                borderRadius: 14,
                flexWrap: 'wrap',
              }}
            >
              <div
                style={{
                  flex: '1 1 320px',
                  minWidth: 280,
                  border: file ? '2px solid var(--success-300)' : '2px dashed var(--border-default)',
                  borderRadius: 12,
                  padding: '14px 16px',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 12,
                  cursor: 'pointer',
                  background: file ? 'var(--success-50)' : 'var(--surface-0)',
                  transition: 'all 0.15s',
                }}
                onClick={() => document.getElementById('import-file-input-desktop')?.click()}
              >
                <input
                  id="import-file-input-desktop"
                  type="file"
                  accept=".csv,.xlsx"
                  onChange={e => setFile(e.target.files?.[0] || null)}
                  style={{ display: 'none' }}
                />
                {file ? (
                  <Icon.checkCircleFilled style={{ color: 'var(--success-600)', flexShrink: 0 }} />
                ) : (
                  <Icon.upload style={{ color: 'var(--text-tertiary)', flexShrink: 0 }} />
                )}
                <div style={{ minWidth: 0 }}>
                  <div style={{
                    fontSize: 13.5,
                    fontWeight: 700,
                    color: file ? 'var(--success-700)' : 'var(--text-secondary)',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}>
                    {file ? file.name : 'Choose a CSV or XLSX file'}
                  </div>
                  <div style={{ fontSize: 11.5, color: 'var(--text-tertiary)', marginTop: 2 }}>
                    {file ? 'Ready to preview' : 'Click to browse'}
                  </div>
                </div>
              </div>

              <label style={{
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                fontSize: '13px',
                color: 'var(--text-secondary)',
                cursor: 'pointer',
                padding: '0 4px',
                flex: '0 0 auto',
                whiteSpace: 'nowrap',
              }}>
                <input
                  type="checkbox"
                  checked={createMissingClasses}
                  onChange={e => setCreateMissingClasses(e.target.checked)}
                />
                Create missing classes
              </label>

              <div style={{ display: 'flex', gap: '8px', flex: '0 0 auto', alignItems: 'center' }}>
                <button className="btn btn-secondary" onClick={handlePreview} disabled={previewing || importing}>
                  {previewing ? 'Previewing…' : 'Preview'}
                </button>
                <button className="btn btn-primary" onClick={handleImport} disabled={importing || previewing || !preview || readyRows === 0}>
                  {importing ? 'Importing…' : 'Import'}
                </button>
              </div>
            </div>
          )}

          {!isMobile && (
            <div style={{ fontSize: '12px', color: 'var(--text-tertiary)' }}>
              Required fields: name, DOB, gender, class, father name, admission date. Contact is optional. Numeric GR numbers are auto-prefixed (PP- / PR- / SEC-).
            </div>
          )}

          {preview && (
            <div style={{ display: 'grid', gap: '14px' }}>
              <div style={kpiGridStyle(isMobile)}>
                <KpiCard
                  icon={<Icon.fileText style={!isMobile ? { width: 20, height: 20 } : undefined} />}
                  iconColor="var(--text-secondary)"
                  iconBg="var(--surface-1)"
                  value={preview.summary.total_rows || 0}
                  label="Rows"
                  isMobile={isMobile}
                />
                <KpiCard
                  icon={<Icon.checkCircle style={!isMobile ? { width: 20, height: 20 } : undefined} />}
                  iconColor="var(--success-700)"
                  iconBg="var(--success-50)"
                  value={preview.summary.ready_rows || 0}
                  label="Ready"
                  pillText={preview.summary.total_rows ? `${Math.round((preview.summary.ready_rows / preview.summary.total_rows) * 100)}%` : null}
                  pillColor="var(--success-700)"
                  pillBg="var(--success-50)"
                  isMobile={isMobile}
                />
                <KpiCard
                  icon={<Icon.copy style={!isMobile ? { width: 20, height: 20 } : undefined} />}
                  iconColor="var(--warning-600)"
                  iconBg="var(--warning-50)"
                  value={preview.summary.duplicate_rows || 0}
                  label="Duplicates"
                  isMobile={isMobile}
                />
                <KpiCard
                  icon={<Icon.xCircle style={!isMobile ? { width: 20, height: 20 } : undefined} />}
                  iconColor="var(--danger-600)"
                  iconBg="var(--danger-50)"
                  value={preview.summary.invalid_rows || 0}
                  label="Invalid"
                  isMobile={isMobile}
                />
              </div>

              <div className="card" style={{ padding: isMobile ? '12px 14px' : '12px 14px', display: 'flex', gap: '12px', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap' }}>
                <div>
                  <div style={{ fontWeight: 800, color: 'var(--text-primary)', fontSize: isMobile ? 14 : undefined }}>Full validation preview</div>
                  <div style={{ fontSize: '12.5px', color: 'var(--text-secondary)', marginTop: '2px' }}>
                    Showing all {previewRows.length} row{previewRows.length !== 1 ? 's' : ''}. {issueRows.length} row{issueRows.length !== 1 ? 's need' : ' needs'} attention.
                  </div>
                </div>
                <button className="btn btn-secondary btn-sm" style={{ display: 'flex', alignItems: 'center', gap: 6 }} onClick={handleDownloadIssueReport} disabled={issueRows.length === 0}>
                  <Icon.download /> Download issue CSV
                </button>
              </div>

              {preview.summary.classes_to_create?.length > 0 && (
                <div className="card" style={{ padding: '12px 14px', background: 'var(--warning-50)', border: '1px solid #fde68a' }}>
                  <div style={{ fontWeight: 700, color: 'var(--warning-700)', marginBottom: '6px' }}>Classes to create</div>
                  <div style={{ fontSize: '13px', color: 'var(--text-secondary)' }}>
                    {preview.summary.classes_to_create.map(cls => `${cls.class_name}-${cls.division} (${cls.academic_year_label})`).join(', ')}
                  </div>
                </div>
              )}

              {/* Mobile: card-based preview list */}
              {isMobile ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {previewRows.map(row => (
                    <div key={row.row_number} style={{
                      background: 'var(--surface-0)',
                      border: '1px solid var(--border-default)',
                      borderRadius: 10,
                      padding: '12px 14px',
                      display: 'flex',
                      gap: 12,
                      alignItems: 'flex-start',
                    }}>
                      <div style={{
                        width: 32, height: 32, borderRadius: 8,
                        background: statusBg[row.status] || 'var(--surface-1)',
                        display: 'flex', alignItems: 'center', justifyContent: 'center',
                        flexShrink: 0,
                        fontSize: 11, fontWeight: 800, color: statusColor[row.status] || 'var(--text-secondary)',
                      }}>
                        {row.row_number}
                      </div>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ fontWeight: 700, fontSize: 13, color: 'var(--text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {row.name_en || '—'}
                        </div>
                        <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', marginTop: 2 }}>
                          {row.class_name || '—'}{row.division ? ` — ${row.division}` : ''}
                          {row.student_id ? ` · ${row.student_id}` : ''}
                        </div>
                        {(row.issues?.length || row.warnings?.length) ? (
                          <div style={{ fontSize: 11.5, color: 'var(--danger-600)', marginTop: 4, lineHeight: 1.4 }}>
                            {(row.issues || row.warnings).join(', ')}
                          </div>
                        ) : (
                          <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 11.5, color: 'var(--success-600)', marginTop: 4, fontWeight: 600 }}>
                            <Icon.check /> Ready
                          </div>
                        )}
                      </div>
                      <span style={{
                        fontSize: 10, fontWeight: 700, textTransform: 'uppercase',
                        color: statusColor[row.status] || 'var(--text-secondary)',
                        background: statusBg[row.status] || 'var(--surface-1)',
                        padding: '3px 8px', borderRadius: 6,
                        whiteSpace: 'nowrap', flexShrink: 0,
                      }}>
                        {row.status}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                /* Desktop: table */
                <div className="card" style={{ overflowX: 'auto' }}>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Row</th>
                        <th>Student</th>
                        <th>Class</th>
                        <th>Status</th>
                        <th>Issues</th>
                      </tr>
                    </thead>
                    <tbody>
                      {previewRows.map(row => (
                        <tr key={row.row_number}>
                          <td>{row.row_number}</td>
                          <td>
                            <div style={{ fontWeight: 600 }}>{row.name_en || '—'}</div>
                            <div className="mono" style={{ fontSize: '11.5px', color: 'var(--text-tertiary)' }}>{row.student_id || row.gr_number || 'No external ID'}</div>
                          </td>
                          <td>{row.class_name || '—'} {row.division ? `— ${row.division}` : ''}</td>
                          <td>
                            <span style={{ fontSize: '12px', fontWeight: 700, color: statusColor[row.status] || 'var(--text-secondary)' }}>
                              {row.status}
                            </span>
                            <div style={{ fontSize: '11.5px', color: 'var(--text-tertiary)' }}>{row.action}</div>
                          </td>
                          <td style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                            {row.issues?.length ? row.issues.join(', ') : (row.warnings?.join(', ') || 'Ready to import')}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
        </div>
        )}
      </section>

      {/* ── Recent Batches (collapsible to keep Students table visible) ── */}
      <section className="section-panel">
        <button
          type="button"
          onClick={() => setShowBatches(v => !v)}
          aria-expanded={showBatches}
          style={{
            width: '100%',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
            padding: '12px 18px',
            border: 'none',
            borderBottom: showBatches ? '1px solid var(--border-subtle)' : 'none',
            background: 'transparent',
            cursor: 'pointer',
            textAlign: 'left',
            fontFamily: 'inherit',
            color: 'var(--text-primary)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0, flexWrap: 'wrap' }}>
            <span className="section-title" style={{ margin: 0 }}>Recent import verification</span>
            <span style={{
              fontSize: '12px',
              fontWeight: 600,
              color: 'var(--text-secondary)',
              background: 'var(--surface-1)',
              border: '1px solid var(--border-default)',
              borderRadius: '999px',
              padding: '2px 10px',
              whiteSpace: 'nowrap',
            }}>
              {importSummary.total_batches || 0} batches · {importSummary.imported_rows || 0} imported
            </span>
          </div>
          <span style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '5px',
            fontSize: '12.5px',
            fontWeight: 700,
            color: 'var(--brand-700)',
            whiteSpace: 'nowrap',
            flexShrink: 0,
          }}>
            {showBatches ? 'Hide' : 'Show'}
            <svg
              width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
              strokeLinecap="round" strokeLinejoin="round"
              style={{ transform: showBatches ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.18s ease' }}
            >
              <polyline points="6 9 12 15 18 9" />
            </svg>
          </span>
        </button>
        {showBatches && (
        <div className="section-panel-body">
        <div style={{ display: 'grid', gap: '14px' }}>
          <div style={kpiGridStyle(isMobile)}>
            <KpiCard
              icon={<Icon.layers style={!isMobile ? { width: 20, height: 20 } : undefined} />}
              iconColor="var(--text-secondary)"
              iconBg="var(--surface-1)"
              value={importSummary.total_batches || 0}
              label="Batches"
              pillText={importSummary.total_batches ? null : 'No imports'}
              pillColor="var(--text-tertiary)"
              pillBg="var(--surface-1)"
              isMobile={isMobile}
            />
            <KpiCard
              icon={<Icon.fileCheck style={!isMobile ? { width: 20, height: 20 } : undefined} />}
              iconColor="var(--success-700)"
              iconBg="var(--success-50)"
              value={importSummary.imported_rows || 0}
              label="Imported rows"
              isMobile={isMobile}
            />
            <KpiCard
              icon={<Icon.alertTriangle style={!isMobile ? { width: 20, height: 20 } : undefined} />}
              iconColor="var(--warning-600)"
              iconBg="var(--warning-50)"
              value={importSummary.skipped_rows || 0}
              label="Skipped rows"
              pillText={`${skipRate}%`}
              pillColor="var(--warning-600)"
              pillBg="var(--warning-50)"
              isMobile={isMobile}
            />
            <KpiCard
              icon={<Icon.rotateCcw style={!isMobile ? { width: 20, height: 20 } : undefined} />}
              iconColor="var(--danger-600)"
              iconBg="var(--danger-50)"
              value={importSummary.rolled_back_batches || 0}
              label="Rolled back"
              isMobile={isMobile}
            />
          </div>

          {isMobile ? (
            /* Mobile: card-based batch list */
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {batchesQuery.isLoading ? (
                <div style={{ textAlign: 'center', padding: '24px', color: 'var(--text-tertiary)', fontSize: 13 }}>Loading import history…</div>
              ) : recentBatches.length === 0 ? (
                <div style={{ textAlign: 'center', padding: '24px', color: 'var(--text-tertiary)', fontSize: 13 }}>No imports yet.</div>
              ) : (
                recentBatches.map(batch => (
                  <div key={batch.id} style={{
                    background: 'var(--surface-0)',
                    border: '1px solid var(--border-default)',
                    borderRadius: 12,
                    padding: '14px 16px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 10,
                  }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                      <div>
                        <div style={{ fontWeight: 800, fontSize: 14, color: 'var(--text-primary)' }}>
                          #{batch.id} — {batch.file_name}
                        </div>
                        <div style={{ fontSize: 11.5, color: 'var(--text-tertiary)', marginTop: 2 }}>
                          {batch.created_at ? new Date(batch.created_at).toLocaleString() : '—'}
                        </div>
                      </div>
                      <span style={{
                        fontSize: 10, fontWeight: 700, textTransform: 'uppercase',
                        color: batch.status === 'rolled_back' ? 'var(--danger-600)' : 'var(--success-700)',
                        background: batch.status === 'rolled_back' ? 'var(--danger-50)' : 'var(--success-50)',
                        padding: '3px 8px', borderRadius: 6,
                      }}>
                        {batch.status}
                      </span>
                    </div>
                    <div style={{ display: 'flex', gap: 16, fontSize: 12 }}>
                      <div>
                        <span style={{ color: 'var(--text-tertiary)', fontWeight: 600 }}>Imported: </span>
                        <span style={{ fontWeight: 700, color: 'var(--success-700)' }}>{batch.imported_rows}</span>
                      </div>
                      <div>
                        <span style={{ color: 'var(--text-tertiary)', fontWeight: 600 }}>Skipped: </span>
                        <span style={{ fontWeight: 700, color: 'var(--warning-600)' }}>{batch.skipped_rows + batch.error_rows}</span>
                      </div>
                    </div>
                    {batch.status !== 'rolled_back' && (
                      <button className="btn btn-danger btn-sm" style={{ width: '100%' }} onClick={() => setRollbackTarget(batch)}>
                        Roll back this batch
                      </button>
                    )}
                  </div>
                ))
              )}
            </div>
          ) : (
            /* Desktop: table */
            <div className="card" style={{ overflowX: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Batch</th>
                    <th>File</th>
                    <th>Imported</th>
                    <th>Skipped</th>
                    <th>Status</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {batchesQuery.isLoading ? (
                    <tr><td colSpan={6} style={{ padding: '16px' }}>Loading import history…</td></tr>
                  ) : recentBatches.length === 0 ? (
                    <tr><td colSpan={6} style={{ padding: '16px' }}>No imports yet.</td></tr>
                  ) : recentBatches.map(batch => (
                    <tr key={batch.id}>
                      <td>#{batch.id}</td>
                      <td>
                        <div style={{ fontWeight: 600 }}>{batch.file_name}</div>
                        <div style={{ fontSize: '11.5px', color: 'var(--text-tertiary)' }}>{batch.created_at ? new Date(batch.created_at).toLocaleString() : '—'}</div>
                      </td>
                      <td>{batch.imported_rows}</td>
                      <td>{batch.skipped_rows + batch.error_rows}</td>
                      <td style={{ fontWeight: 700, color: batch.status === 'rolled_back' ? 'var(--danger-600)' : 'var(--success-700)' }}>{batch.status}</td>
                      <td>
                        {batch.status === 'rolled_back' ? 'Completed' : (
                          <button className="btn btn-danger btn-sm" onClick={() => setRollbackTarget(batch)}>
                            Roll back
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
        </div>
        )}
      </section>

      <ConfirmModal
        open={!!rollbackTarget}
        title="Mark imported students as Left"
        message={`Batch #${rollbackTarget?.id} rollback will not delete records. It will mark the ${rollbackTarget?.imported_rows || 0} imported student(s) as Left, keep the batch audit trail, and leave skipped/error rows untouched. Continue?`}
        confirmLabel="Withdraw Student"
        confirmVariant="danger"
        onConfirm={handleRollback}
        onCancel={() => setRollbackTarget(null)}
        loading={rollingBack}
      />
    </div>
  )
}
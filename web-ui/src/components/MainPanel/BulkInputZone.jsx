import { useCallback, useRef, useState } from 'react'
import { fetchOpenReviewList } from '../../utils/api'
import Button from '../common/Button'

/**
 * Bulk input — URLs or files. Editorial pill toggle on top, mono textarea
 * for URL list, dashed cream drop zone for files.
 */
export default function BulkInputZone({
  bulkMode,
  setBulkMode,
  bulkUrls,
  setBulkUrls,
  bulkFiles,
  setBulkFiles,
  disabled,
}) {
  const fileInputRef = useRef(null)

  const handleFileChange = useCallback((e) => {
    const files = Array.from(e.target.files || [])
    const validFiles = files.filter(f => {
      const ext = f.name.toLowerCase()
      return ext.endsWith('.pdf') || ext.endsWith('.txt') ||
             ext.endsWith('.tex') || ext.endsWith('.bib') ||
             ext.endsWith('.bbl') || ext.endsWith('.zip')
    })
    setBulkFiles(prev => [...prev, ...validFiles].slice(0, 50))
  }, [setBulkFiles])

  const [isDragging, setIsDragging] = useState(false)

  const handleDrop = useCallback((e) => {
    e.preventDefault()
    e.stopPropagation()
    setIsDragging(false)
    if (disabled) return

    const files = Array.from(e.dataTransfer?.files || [])
    const validFiles = files.filter(f => {
      const ext = f.name.toLowerCase()
      return ext.endsWith('.pdf') || ext.endsWith('.txt') ||
             ext.endsWith('.tex') || ext.endsWith('.bib') ||
             ext.endsWith('.bbl') || ext.endsWith('.zip')
    })
    setBulkFiles(prev => [...prev, ...validFiles].slice(0, 50))
  }, [disabled, setBulkFiles])

  const handleDragOver = useCallback((e) => {
    e.preventDefault()
    e.stopPropagation()
    if (!disabled) setIsDragging(true)
  }, [disabled])

  const handleDragLeave = useCallback((e) => {
    e.preventDefault()
    e.stopPropagation()
    setIsDragging(false)
  }, [])

  const removeFile = useCallback((index) => {
    setBulkFiles(prev => prev.filter((_, i) => i !== index))
  }, [setBulkFiles])

  const clearAllFiles = useCallback(() => {
    setBulkFiles([])
  }, [setBulkFiles])

  const urlCount = bulkUrls.split('\n').filter(u => u.trim()).length

  // OpenReview venue scanner — wraps the CLI's --openreview flow.
  const [orVenue, setOrVenue] = useState('')
  const [orStatus, setOrStatus] = useState('accepted')
  const [orFetching, setOrFetching] = useState(false)
  const [orError, setOrError] = useState(null)
  const [orResult, setOrResult] = useState(null)
  const handleOpenReviewFetch = useCallback(async () => {
    setOrError(null); setOrResult(null)
    const venue = orVenue.trim()
    if (!venue) { setOrError('Enter a venue (e.g. iclr2024)'); return }
    setOrFetching(true)
    try {
      const res = await fetchOpenReviewList(venue, orStatus)
      const data = res.data
      const all = data.papers || []
      const limited = all.slice(0, 50)
      setBulkUrls(limited.join('\n'))
      setOrResult({
        count: all.length,
        used: limited.length,
        display_name: data.display_name,
      })
    } catch (e) {
      setOrError(e.response?.data?.detail || e.message || 'Failed to fetch')
    } finally {
      setOrFetching(false)
    }
  }, [orVenue, orStatus, setBulkUrls])

  // Pill toggle button factory — selected = ink-on-cream pill, idle = ghost.
  const renderModeToggle = (mode, label) => {
    const selected = bulkMode === mode
    return (
      <button
        key={mode}
        onClick={() => setBulkMode(mode)}
        disabled={disabled}
        className="editorial-caption-upper"
        style={{
          padding: '6px 14px',
          borderRadius: 'var(--radius-pill)',
          backgroundColor: selected ? 'var(--color-ink)' : 'var(--color-surface-card)',
          color: selected ? 'var(--color-canvas)' : 'var(--color-body)',
          border: `1px solid ${selected ? 'var(--color-ink)' : 'var(--color-hairline)'}`,
          cursor: disabled ? 'not-allowed' : 'pointer',
          transition: 'background-color 0.15s ease, color 0.15s ease',
        }}
      >
        {label}
      </button>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-base)' }}>
      {/* Sub-mode toggle */}
      <div className="flex" style={{ gap: 'var(--space-xs)' }}>
        {renderModeToggle('urls', 'URLs')}
        {renderModeToggle('files', 'Files / ZIP')}
      </div>

      {/* URLs input */}
      {bulkMode === 'urls' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-base)' }}>
          {/* OpenReview venue scanner */}
          <div
            style={{
              padding: 'var(--space-base)',
              borderRadius: 'var(--radius-md)',
              border: '1px solid var(--color-hairline)',
              backgroundColor: 'var(--color-canvas-soft)',
            }}
          >
            <div
              className="editorial-caption-upper"
              style={{
                color: 'var(--color-muted)',
                marginBottom: 'var(--space-xs)',
              }}
            >
              Scan an OpenReview venue
            </div>
            <div className="flex flex-wrap items-center" style={{ gap: 'var(--space-xs)' }}>
              <input
                type="text"
                value={orVenue}
                onChange={(e) => setOrVenue(e.target.value)}
                placeholder="iclr2024, icml2025, aistats2025…"
                disabled={disabled || orFetching}
                className="mono"
                style={{
                  flex: 1,
                  minWidth: '180px',
                  padding: '8px 12px',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--color-hairline)',
                  backgroundColor: 'var(--color-surface-card)',
                  color: 'var(--color-ink)',
                  fontSize: 'var(--type-caption)',
                  outline: 'none',
                }}
              />
              <select
                value={orStatus}
                onChange={(e) => setOrStatus(e.target.value)}
                disabled={disabled || orFetching}
                style={{
                  padding: '8px 10px',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--color-hairline)',
                  backgroundColor: 'var(--color-surface-card)',
                  color: 'var(--color-ink)',
                  fontSize: 'var(--type-caption)',
                  cursor: 'pointer',
                }}
              >
                <option value="accepted">accepted</option>
                <option value="submitted">submitted</option>
              </select>
              <Button
                onClick={handleOpenReviewFetch}
                disabled={disabled || orFetching}
                variant="secondary"
                size="sm"
              >
                {orFetching ? 'Fetching…' : 'Fetch papers'}
              </Button>
            </div>
            {orError && (
              <p
                style={{
                  color: 'var(--color-status-error)',
                  fontSize: 'var(--type-caption)',
                  marginTop: 'var(--space-xs)',
                  marginBottom: 0,
                }}
              >
                {orError}
              </p>
            )}
            {orResult && (
              <p
                style={{
                  color: 'var(--color-body)',
                  fontSize: 'var(--type-caption)',
                  marginTop: 'var(--space-xs)',
                  marginBottom: 0,
                }}
              >
                {orResult.display_name}: fetched{' '}
                <span className="mono" style={{ color: 'var(--color-ink)' }}>{orResult.count}</span> papers,
                loaded <span className="mono" style={{ color: 'var(--color-ink)' }}>{orResult.used}</span> into the list
                {orResult.count > orResult.used && (
                  <> — capped at 50 per batch</>
                )}.
              </p>
            )}
          </div>

          <textarea
            value={bulkUrls}
            onChange={(e) => setBulkUrls(e.target.value)}
            placeholder={`Enter one URL or ArXiv ID per line:\n\n2401.12345\nhttps://arxiv.org/abs/2312.00001\n2309.12345v2\n…`}
            disabled={disabled}
            rows={8}
            className="mono"
            style={{
              width: '100%',
              padding: 'var(--space-sm) var(--space-base)',
              borderRadius: 'var(--radius-md)',
              border: '1px solid var(--color-hairline)',
              backgroundColor: 'var(--color-surface-card)',
              color: 'var(--color-ink)',
              fontSize: 'var(--type-body-sm)',
              resize: 'vertical',
              outline: 'none',
            }}
            onFocus={(e) => { e.currentTarget.style.borderColor = 'var(--color-primary)' }}
            onBlur={(e) => { e.currentTarget.style.borderColor = 'var(--color-hairline)' }}
          />
          {urlCount > 0 && (
            <p
              style={{
                color: 'var(--color-muted)',
                fontSize: 'var(--type-caption)',
                margin: 0,
              }}
            >
              <span className="mono" style={{ color: 'var(--color-ink)', fontWeight: 500 }}>{urlCount}</span> paper{urlCount !== 1 ? 's' : ''} to check
              {urlCount > 50 && (
                <span style={{ color: 'var(--color-status-warning)' }}> · max 50, will be truncated</span>
              )}
            </p>
          )}
        </div>
      )}

      {/* Files input */}
      {bulkMode === 'files' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-sm)' }}>
          <div
            onDrop={handleDrop}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onClick={() => !disabled && fileInputRef.current?.click()}
            className="text-center transition-colors"
            style={{
              border: `1.5px dashed ${isDragging ? 'var(--color-primary)' : 'var(--color-hairline-strong)'}`,
              borderRadius: 'var(--radius-lg)',
              backgroundColor: isDragging ? 'rgba(245, 78, 0, 0.06)' : 'var(--color-canvas-soft)',
              padding: 'var(--space-xl)',
              cursor: disabled ? 'not-allowed' : 'pointer',
              opacity: disabled ? 0.5 : 1,
            }}
          >
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".pdf,.txt,.tex,.bib,.bbl,.zip"
              onChange={handleFileChange}
              className="hidden"
              disabled={disabled}
            />
            <svg
              width="28"
              height="28"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.25"
              className="mx-auto"
              style={{
                color: isDragging ? 'var(--color-primary)' : 'var(--color-muted)',
                marginBottom: 'var(--space-xs)',
              }}
            >
              <path strokeLinecap="round" strokeLinejoin="round" d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V7z" />
            </svg>
            <p
              style={{
                color: 'var(--color-ink)',
                fontSize: 'var(--type-body)',
                margin: 0,
                marginBottom: 'var(--space-xxs)',
              }}
            >
              {isDragging ? 'Drop to upload' : 'Drop files or click to select'}
            </p>
            <p
              className="mono"
              style={{
                color: 'var(--color-muted)',
                fontSize: 'var(--type-caption)',
                margin: 0,
              }}
            >
              .pdf · .txt · .tex · .bib · .bbl · .zip · max 50
            </p>
          </div>

          {/* File list */}
          {bulkFiles.length > 0 && (
            <div>
              <div
                className="flex justify-between items-center"
                style={{ marginBottom: 'var(--space-xs)' }}
              >
                <span
                  className="editorial-caption-upper"
                  style={{ color: 'var(--color-muted)' }}
                >
                  <span className="mono" style={{ color: 'var(--color-ink)' }}>{bulkFiles.length}</span> file{bulkFiles.length !== 1 ? 's' : ''} selected
                </span>
                <button
                  onClick={clearAllFiles}
                  className="editorial-caption-upper"
                  style={{
                    color: 'var(--color-status-error)',
                    background: 'transparent',
                    border: 'none',
                    cursor: 'pointer',
                    padding: '4px 8px',
                  }}
                >
                  Clear all
                </button>
              </div>
              <div
                style={{
                  maxHeight: '160px',
                  overflowY: 'auto',
                  borderRadius: 'var(--radius-md)',
                  border: '1px solid var(--color-hairline)',
                  backgroundColor: 'var(--color-surface-card)',
                }}
              >
                {bulkFiles.map((file, index) => (
                  <div
                    key={`${file.name}-${index}`}
                    className="flex justify-between items-center"
                    style={{
                      padding: '8px 12px',
                      borderBottom: index < bulkFiles.length - 1 ? '1px solid var(--color-hairline-soft)' : 'none',
                    }}
                  >
                    <span
                      className="mono"
                      style={{
                        color: 'var(--color-body)',
                        fontSize: 'var(--type-caption)',
                        flex: 1,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {file.name}
                    </span>
                    <button
                      onClick={() => removeFile(index)}
                      style={{
                        marginLeft: 'var(--space-xs)',
                        padding: '4px',
                        border: 'none',
                        background: 'transparent',
                        color: 'var(--color-muted)',
                        cursor: 'pointer',
                        borderRadius: 'var(--radius-xs)',
                        transition: 'color 0.15s ease',
                      }}
                      onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-status-error)' }}
                      onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-muted)' }}
                      title="Remove file"
                    >
                      <svg width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.75">
                        <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                      </svg>
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

import { useRef } from 'react'
import { formatFileSize } from '../../utils/formatters'

/**
 * File drop zone — editorial dashed cream surface with single orange voltage
 * on dragover. White interior when a file is selected.
 */
export default function FileDropZone({
  file,
  isDragging,
  error,
  onDragEnter,
  onDragLeave,
  onDragOver,
  onDrop,
  onFileSelect,
  onClear,
  disabled,
}) {
  const inputRef = useRef(null)

  const handleClick = () => {
    if (!disabled && inputRef.current) {
      inputRef.current.click()
    }
  }

  // Border + fill resolve from state. Orange wins on drag, error red on reject,
  // hairline-strong otherwise. Interior stays cream so the dashed line reads.
  const borderColor = error
    ? 'var(--color-status-error)'
    : isDragging
      ? 'var(--color-primary)'
      : 'var(--color-hairline-strong)'

  const backgroundColor = error
    ? 'var(--color-status-error-bg)'
    : isDragging
      ? 'rgba(245, 78, 0, 0.06)'
      : file
        ? 'var(--color-surface-card)'
        : 'var(--color-canvas-soft)'

  return (
    <div>
      <div
        onClick={handleClick}
        onDragEnter={onDragEnter}
        onDragLeave={onDragLeave}
        onDragOver={onDragOver}
        onDrop={onDrop}
        className="relative text-center transition-colors"
        style={{
          borderRadius: 'var(--radius-lg)',
          border: `1.5px dashed ${borderColor}`,
          backgroundColor,
          padding: 'var(--space-xxl) var(--space-xl)',
          opacity: disabled ? 0.6 : 1,
          cursor: disabled ? 'not-allowed' : 'pointer',
        }}
      >
        <input
          ref={inputRef}
          type="file"
          onChange={onFileSelect}
          accept=".pdf,.txt,.tex,.latex,.bib"
          className="hidden"
          disabled={disabled}
        />

        {file ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-xs)' }}>
            <div className="flex items-center justify-center" style={{ gap: 'var(--space-xs)' }}>
              <svg
                width="22"
                height="22"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.5"
                style={{ color: 'var(--color-status-verified)' }}
              >
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
              <span
                className="mono"
                style={{
                  color: 'var(--color-ink)',
                  fontSize: 'var(--type-body-sm)',
                  fontWeight: 500,
                  wordBreak: 'break-all',
                }}
              >
                {file.name}
              </span>
            </div>
            <p
              className="mono"
              style={{
                color: 'var(--color-muted)',
                fontSize: 'var(--type-caption)',
                margin: 0,
              }}
            >
              {formatFileSize(file.size)}
            </p>
            {!disabled && (
              <button
                onClick={(e) => {
                  e.stopPropagation()
                  onClear()
                }}
                className="editorial-caption-upper"
                style={{
                  color: 'var(--color-primary)',
                  background: 'none',
                  border: 'none',
                  cursor: 'pointer',
                  marginTop: 'var(--space-xxs)',
                  padding: 0,
                }}
              >
                Choose another file
              </button>
            )}
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-sm)' }}>
            <svg
              width="32"
              height="32"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.25"
              className="mx-auto"
              style={{ color: isDragging ? 'var(--color-primary)' : 'var(--color-muted)' }}
            >
              <path strokeLinecap="round" strokeLinejoin="round" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
            </svg>
            <p
              style={{
                color: 'var(--color-ink)',
                fontSize: 'var(--type-body)',
                fontWeight: 500,
                margin: 0,
              }}
            >
              {isDragging ? 'Drop to upload' : 'Drop a bibliography file'}
            </p>
            <p
              className="mono"
              style={{
                color: 'var(--color-muted)',
                fontSize: 'var(--type-caption)',
                margin: 0,
              }}
            >
              .pdf · .bib · .tex · .txt · or click to browse
            </p>
          </div>
        )}
      </div>

      {/* Error message */}
      {error && (
        <p
          style={{
            color: 'var(--color-status-error)',
            fontSize: 'var(--type-caption)',
            marginTop: 'var(--space-xs)',
          }}
        >
          {error}
        </p>
      )}
    </div>
  )
}

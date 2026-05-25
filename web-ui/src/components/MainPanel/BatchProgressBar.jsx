import { useMemo } from 'react'

/**
 * Batch progress summary — editorial card with hairline-thin orange voltage bar.
 * No emoji, no gradients; status reads through the status-badge utility.
 */
export default function BatchProgressBar({ batchChecks, batchLabel }) {
  const stats = useMemo(() => {
    if (!batchChecks || batchChecks.length === 0) return null

    const total = batchChecks.length
    const completed = batchChecks.filter(c => c.status === 'completed').length
    const inProgress = batchChecks.filter(c => c.status === 'in_progress').length
    const errors = batchChecks.filter(c => c.status === 'error').length
    const cancelled = batchChecks.filter(c => c.status === 'cancelled').length

    // Aggregate reference stats from completed checks
    const totalRefs = batchChecks.reduce((sum, c) => sum + (c.total_refs || 0), 0)
    const totalErrors = batchChecks.reduce((sum, c) => sum + (c.errors_count || 0), 0)
    const totalWarnings = batchChecks.reduce((sum, c) => sum + (c.warnings_count || 0), 0)

    const progress = total > 0 ? Math.round((completed / total) * 100) : 0
    const isComplete = completed + errors + cancelled === total

    return {
      total,
      completed,
      inProgress,
      errors,
      cancelled,
      totalRefs,
      totalErrors,
      totalWarnings,
      progress,
      isComplete,
    }
  }, [batchChecks])

  if (!stats) return null

  const statusBadgeClass = stats.isComplete
    ? (stats.errors > 0 ? 'status-badge status-badge--warning' : 'status-badge status-badge--verified')
    : 'status-badge status-badge--unknown'

  return (
    <div
      style={{
        backgroundColor: 'var(--color-surface-card)',
        border: '1px solid var(--color-hairline)',
        borderRadius: 'var(--radius-lg)',
        padding: 'var(--space-base)',
        marginBottom: 'var(--space-base)',
      }}
    >
      {/* Header */}
      <div className="flex items-center justify-between" style={{ marginBottom: 'var(--space-sm)' }}>
        <div className="flex items-center" style={{ gap: 'var(--space-xs)', minWidth: 0 }}>
          <span
            className="editorial-caption-upper"
            style={{ color: 'var(--color-muted)' }}
          >
            Batch
          </span>
          <h3
            style={{
              color: 'var(--color-ink)',
              fontSize: 'var(--type-body-sm)',
              fontWeight: 500,
              margin: 0,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {batchLabel || 'Batch processing'}
          </h3>
        </div>
        <span className={statusBadgeClass}>
          {stats.isComplete ? 'Complete' : `${stats.progress}%`}
        </span>
      </div>

      {/* Progress bar — 4px hairline track, single orange voltage fill */}
      <div
        style={{
          height: '4px',
          backgroundColor: 'var(--color-hairline-soft)',
          borderRadius: 'var(--radius-pill)',
          overflow: 'hidden',
          marginBottom: 'var(--space-sm)',
        }}
      >
        <div
          className="progress-bar"
          style={{
            height: '100%',
            width: `${stats.progress}%`,
            transition: 'width 0.3s ease',
            borderRadius: 'var(--radius-pill)',
          }}
        />
      </div>

      {/* Stats row */}
      <div className="flex flex-wrap items-center" style={{ gap: 'var(--space-base)' }}>
        <div className="flex items-center" style={{ gap: 'var(--space-xxs)' }}>
          <span
            className="editorial-caption-upper"
            style={{ color: 'var(--color-muted)' }}
          >
            Papers
          </span>
          <span
            className="mono"
            style={{
              color: 'var(--color-ink)',
              fontSize: 'var(--type-body-sm)',
              fontWeight: 500,
            }}
          >
            {stats.completed}/{stats.total}
          </span>
        </div>

        {stats.inProgress > 0 && (
          <div className="flex items-center" style={{ gap: 'var(--space-xxs)' }}>
            <span
              className="mono"
              style={{
                color: 'var(--color-status-unknown)',
                fontSize: 'var(--type-body-sm)',
                fontWeight: 500,
              }}
            >
              {stats.inProgress}
            </span>
            <span
              style={{
                color: 'var(--color-body)',
                fontSize: 'var(--type-caption)',
              }}
            >
              in progress
            </span>
          </div>
        )}

        {stats.errors > 0 && (
          <div className="flex items-center" style={{ gap: 'var(--space-xxs)' }}>
            <span
              className="mono"
              style={{
                color: 'var(--color-status-error)',
                fontSize: 'var(--type-body-sm)',
                fontWeight: 500,
              }}
            >
              {stats.errors}
            </span>
            <span
              style={{
                color: 'var(--color-body)',
                fontSize: 'var(--type-caption)',
              }}
            >
              failed
            </span>
          </div>
        )}

        {stats.isComplete && stats.totalRefs > 0 && (
          <>
            <div className="flex items-center" style={{ gap: 'var(--space-xxs)' }}>
              <span
                className="editorial-caption-upper"
                style={{ color: 'var(--color-muted)' }}
              >
                Refs
              </span>
              <span
                className="mono"
                style={{
                  color: 'var(--color-ink)',
                  fontSize: 'var(--type-body-sm)',
                  fontWeight: 500,
                }}
              >
                {stats.totalRefs}
              </span>
            </div>

            {stats.totalErrors > 0 && (
              <div className="flex items-center" style={{ gap: 'var(--space-xxs)' }}>
                <span
                  className="mono"
                  style={{
                    color: 'var(--color-status-error)',
                    fontSize: 'var(--type-body-sm)',
                    fontWeight: 500,
                  }}
                >
                  {stats.totalErrors}
                </span>
                <span
                  style={{
                    color: 'var(--color-body)',
                    fontSize: 'var(--type-caption)',
                  }}
                >
                  errors
                </span>
              </div>
            )}

            {stats.totalWarnings > 0 && (
              <div className="flex items-center" style={{ gap: 'var(--space-xxs)' }}>
                <span
                  className="mono"
                  style={{
                    color: 'var(--color-status-warning)',
                    fontSize: 'var(--type-body-sm)',
                    fontWeight: 500,
                  }}
                >
                  {stats.totalWarnings}
                </span>
                <span
                  style={{
                    color: 'var(--color-body)',
                    fontSize: 'var(--type-caption)',
                  }}
                >
                  warnings
                </span>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}

import { useState, useMemo, memo } from 'react'
import { useHistoryStore } from '../../stores/useHistoryStore'
import { useCheckStore } from '../../stores/useCheckStore'
import { formatDate } from '../../utils/formatters'
import { logger } from '../../utils/logger'
import { buildReferenceSummary } from '../../utils/referenceStatus'
import * as api from '../../utils/api'

/**
 * Convert arXiv ID to full URL if needed
 */
function expandArxivId(source) {
  if (!source) return source
  if (source.startsWith('http://') || source.startsWith('https://')) {
    return source
  }
  const arxivMatch = source.match(/^(?:arXiv:)?(\d{4}\.\d{4,5}(?:v\d+)?)$/i)
  if (arxivMatch) {
    return `https://arxiv.org/abs/${arxivMatch[1]}`
  }
  return source
}

/**
 * Extract a short first-author label from a paper title or label.
 * Returns null if the input doesn't look like an author/citation string.
 */
function deriveAuthorShort(item) {
  // Backend may already provide an authors field
  const candidate = item.first_author || item.authors
  if (typeof candidate === 'string' && candidate.trim()) {
    const first = candidate.split(/,| and /i)[0].trim()
    if (first) {
      const parts = first.split(/\s+/)
      const last = parts[parts.length - 1] || first
      return last
    }
  }
  return null
}

/**
 * Individual history item in the sidebar — editorial list row, not a card.
 *
 * Layout (three lines):
 *   author-or-source · status-badges     (top)
 *   short title (truncated)              (middle)
 *   N refs · date                        (bottom, .mono)
 *
 * Active item: 4px orange left border + canvas fill. Hover: hairline-soft bg.
 *
 * @param {Object} props
 * @param {Object} props.item - The history item data
 * @param {boolean} props.isSelected - Whether this item is currently selected
 * @param {boolean} [props.compact=false] - Whether to show in compact mode (for batch groups)
 */
const HistoryItem = memo(function HistoryItem({ item, isSelected, compact = false }) {
  const { selectCheck, updateLabel, deleteCheck, updateHistoryProgress } = useHistoryStore()
  const currentSessionId = useCheckStore(state => state.sessionId)
  const storeCancelCheck = useCheckStore(state => state.cancelCheck)
  const [isEditing, setIsEditing] = useState(false)
  const [editValue, setEditValue] = useState('')
  const [isConfirmingDelete, setIsConfirmingDelete] = useState(false)
  const [isCancelling, setIsCancelling] = useState(false)

  const displayLabel = item.custom_label || item.paper_title || '未命名核查'
  const authorShort = deriveAuthorShort(item)

  const isPlaceholder = item.id === -1
  const isInProgress = item.status === 'in_progress'
  const isComplete = ['completed', 'cancelled', 'error'].includes(item.status)

  const isCurrentCheck = useCheckStore(state => state.currentCheckId === item.id)
  const liveReferences = useCheckStore(state => (isCurrentCheck ? state.references : null))
  const liveStats = useCheckStore(state => (isCurrentCheck ? state.stats : null))
  const liveStatus = useCheckStore(state => (isCurrentCheck ? state.status : null))
  const summaryCounts = useMemo(() => {
    const refs = Array.isArray(liveReferences) && liveReferences.length > 0
      ? liveReferences
      : (Array.isArray(item.results) ? item.results : [])
    const stats = isCurrentCheck && liveStats ? liveStats : item
    const summaryIsComplete = isCurrentCheck
      ? ['completed', 'cancelled', 'error'].includes(liveStatus)
      : isComplete
    return buildReferenceSummary({ stats, references: refs, isComplete: summaryIsComplete })
  }, [isCurrentCheck, liveStats, liveStatus, liveReferences, item, isComplete])

  const totalRefs = summaryCounts.totalRefs
  const processedRefs = summaryCounts.processedRefs
  const progressPercent = summaryCounts.progressPercent
  const refsWithErrors = summaryCounts.references.errors
  const refsWithWarningsOnly = summaryCounts.references.warnings
  const refsWithSuggestionsOnly = summaryCounts.references.suggestions
  const unverifiedCount = summaryCounts.references.unverified
  const hallucinationCount = summaryCounts.references.hallucinated

  // Composite verified flag: completed with zero issues
  const isAllVerified =
    item.status === 'completed' &&
    refsWithErrors === 0 &&
    refsWithWarningsOnly === 0 &&
    refsWithSuggestionsOnly === 0 &&
    unverifiedCount === 0 &&
    hallucinationCount === 0

  const handleClick = () => {
    if (!isEditing && !isSelected) {
      logger.info('HistoryItem', `Selecting check ${item.id}`)
      selectCheck(item.id)
    }
  }

  const handleEditStart = (e) => {
    e.stopPropagation()
    setEditValue(displayLabel)
    setIsEditing(true)
  }

  const handleEditSave = async () => {
    if (editValue.trim() && editValue.trim() !== displayLabel) {
      try {
        await updateLabel(item.id, editValue.trim())
        logger.info('HistoryItem', `Label updated for ${item.id}`)
      } catch (error) {
        logger.error('HistoryItem', 'Failed to update label', error)
      }
    }
    setIsEditing(false)
  }

  const handleEditCancel = () => {
    setIsEditing(false)
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter') {
      handleEditSave()
    } else if (e.key === 'Escape') {
      handleEditCancel()
    }
  }

  const handleDelete = (e) => {
    e.stopPropagation()
    setIsConfirmingDelete(true)
  }

  const handleConfirmDelete = async (e) => {
    e.stopPropagation()
    try {
      await deleteCheck(item.id)
      logger.info('HistoryItem', `Deleted check ${item.id}`)
    } catch (error) {
      logger.error('HistoryItem', 'Failed to delete', error)
    }
    setIsConfirmingDelete(false)
  }

  const handleCancelDelete = (e) => {
    e.stopPropagation()
    setIsConfirmingDelete(false)
  }

  const handleCancelCheck = async (e) => {
    e.stopPropagation()
    if (!item.session_id || isCancelling) return

    setIsCancelling(true)
    try {
      logger.info('HistoryItem', `Cancelling check ${item.session_id}`)
      await api.cancelCheck(item.session_id)
      updateHistoryProgress(item.id, { status: 'cancelled' })
      if (item.session_id === currentSessionId) {
        storeCancelCheck()
      }
      logger.info('HistoryItem', `Check ${item.id} cancelled`)
    } catch (error) {
      logger.error('HistoryItem', 'Failed to cancel check', error)
      updateHistoryProgress(item.id, { status: 'cancelled' })
      if (item.session_id === currentSessionId) {
        storeCancelCheck()
      }
    } finally {
      setIsCancelling(false)
    }
  }

  // Top-line badges: verified, warning, error, unknown — sm size.
  // We render up to two compact badges (count + glyph). Order: error > warn > unknown > verified.
  const topBadges = []
  if (item.status === 'error') {
    topBadges.push({ kind: 'error', label: '错误' })
  } else if (item.status === 'cancelled') {
    topBadges.push({ kind: 'warning', label: '已取消' })
  } else if (!isPlaceholder) {
    if (hallucinationCount > 0) topBadges.push({ kind: 'error', label: hallucinationCount, title: `${hallucinationCount} 条疑似编造` })
    if (refsWithErrors > 0) topBadges.push({ kind: 'error', label: refsWithErrors, title: `${refsWithErrors} 条存在错误` })
    if (refsWithWarningsOnly > 0) topBadges.push({ kind: 'warning', label: refsWithWarningsOnly, title: `${refsWithWarningsOnly} 条有警告` })
    if (refsWithSuggestionsOnly > 0) topBadges.push({ kind: 'unknown', label: refsWithSuggestionsOnly, title: `${refsWithSuggestionsOnly} 条有建议` })
    if (unverifiedCount > 0) topBadges.push({ kind: 'unknown', label: unverifiedCount, title: `${unverifiedCount} 条未核实` })
    if (isAllVerified) topBadges.push({ kind: 'verified', label: 'OK' })
  }
  // Limit to two visible
  const visibleBadges = topBadges.slice(0, 2)

  // Bottom-line meta: refs count + date
  const refCountText = isPlaceholder
    ? null
    : (isInProgress
        ? (totalRefs > 0 ? `${processedRefs}/${totalRefs}` : '提取中')
        : `${totalRefs} 条引用`)
  const dateText = !isPlaceholder && item.timestamp ? formatDate(item.timestamp) : null

  // Active vs. hover background
  const rowBg = isSelected ? 'var(--color-canvas)' : 'transparent'

  return (
    <div
      data-history-item
      onClick={handleClick}
      className={`relative cursor-pointer transition-colors ${!isSelected ? 'history-item-hoverable' : ''}`}
      style={{
        padding: compact
          ? 'var(--space-xs) var(--space-base) var(--space-xs) var(--space-md)'
          : 'var(--space-sm) var(--space-base)',
        paddingLeft: compact
          ? 'var(--space-md)'
          : (isSelected ? 'calc(var(--space-base) - 4px)' : 'var(--space-base)'),
        borderLeft: isSelected ? '4px solid var(--color-primary)' : '4px solid transparent',
        backgroundColor: rowBg,
      }}
    >
      {/* Top line: author/source label + status badges */}
      <div className="flex items-start justify-between" style={{ gap: 'var(--space-xs)' }}>
        <div
          className="flex-1 min-w-0"
          style={{
            fontSize: 'var(--type-body-sm)',
            // Mute the placeholder row so it's visually a draft, not an
            // identical twin of the top-of-sidebar "新建核查" CTA. The
            // primary label there is the action ("create a new check");
            // here it's a state indicator ("the empty draft you're in
            // right now"), and conflating them under the same wording
            // confuses users.
            color: isPlaceholder ? 'var(--color-muted)' : 'var(--color-ink)',
            fontWeight: 500,
            fontStyle: isPlaceholder ? 'italic' : 'normal',
            lineHeight: 1.3,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
          title={isPlaceholder ? '尚未提交的当前核查草稿' : (authorShort || displayLabel)}
        >
          {isPlaceholder
            ? '当前草稿'
            : (authorShort || displayLabel)}
        </div>

        {/* Status mini-badges (sm) — top-right */}
        {!isEditing && visibleBadges.length > 0 && (
          <div
            className="flex items-center flex-shrink-0"
            style={{ gap: 'var(--space-xxs)' }}
          >
            {visibleBadges.map((b, i) => (
              <span
                key={i}
                className={`status-badge status-badge--${b.kind}`}
                style={{
                  padding: '2px 6px',
                  fontSize: '10px',
                  letterSpacing: 'var(--tracking-caption-upper)',
                  lineHeight: 1.2,
                }}
                title={b.title || ''}
              >
                {b.label}
              </span>
            ))}
          </div>
        )}
        {/* In-progress spinner when no other badges */}
        {!isEditing && visibleBadges.length === 0 && isInProgress && (
          <svg
            className="animate-spin w-3 h-3 flex-shrink-0"
            fill="none"
            viewBox="0 0 24 24"
            style={{ color: 'var(--color-primary)' }}
            aria-label="进行中"
          >
            <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="3" />
            <path
              className="opacity-75"
              fill="currentColor"
              d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
            />
          </svg>
        )}
      </div>

      {/* Middle line: title (truncated) — only when we have a distinct author label,
          OR when title is editable. Otherwise the title already lives on the top line. */}
      {isEditing ? (
        <input
          type="text"
          value={editValue}
          onChange={(e) => setEditValue(e.target.value)}
          onBlur={handleEditSave}
          onKeyDown={handleKeyDown}
          onClick={(e) => e.stopPropagation()}
          autoFocus
          className="w-full focus:outline-none mono"
          style={{
            marginTop: '2px',
            padding: 'var(--space-xxs) var(--space-xs)',
            fontSize: 'var(--type-body-sm)',
            borderRadius: 'var(--radius-xs)',
            border: '1px solid var(--color-primary)',
            backgroundColor: 'var(--color-surface-card)',
            color: 'var(--color-ink)',
          }}
        />
      ) : (
        authorShort && displayLabel && displayLabel !== authorShort && (
          <div
            style={{
              marginTop: '2px',
              fontSize: 'var(--type-body-sm)',
              color: 'var(--color-body)',
              lineHeight: 1.35,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
            title={displayLabel}
          >
            {displayLabel}
          </div>
        )
      )}

      {/* Paper source URL — small muted line for URL-based checks */}
      {!isPlaceholder &&
        !isEditing &&
        item.paper_source &&
        item.source_type !== 'text' &&
        item.source_type !== 'file' &&
        !authorShort && (
          <div
            className="mono"
            style={{
              marginTop: '2px',
              fontSize: 'var(--type-caption)',
              color: 'var(--color-muted)',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
            title={expandArxivId(item.paper_source)}
          >
            {expandArxivId(item.paper_source)}
          </div>
        )}

      {/* Bottom line: ref count · date (.mono, muted) */}
      {(refCountText || dateText) && !isEditing && (
        <div
          className="flex items-center"
          style={{
            marginTop: '4px',
            gap: 'var(--space-xs)',
            fontSize: 'var(--type-caption)',
            color: 'var(--color-muted)',
          }}
        >
          {refCountText && (
            <span className="mono" style={{ whiteSpace: 'nowrap' }}>
              {refCountText}
            </span>
          )}
          {refCountText && dateText && <span aria-hidden="true">·</span>}
          {dateText && (
            <span className="mono" style={{ whiteSpace: 'nowrap' }}>
              {dateText}
            </span>
          )}

          {/* Cancel button (in-progress only, hover-revealed) */}
          {isInProgress && item.session_id && (
            <button
              onClick={handleCancelCheck}
              disabled={isCancelling}
              className="history-item-cancel ml-auto transition-colors"
              style={{
                fontSize: 'var(--type-caption)',
                padding: '2px 8px',
                borderRadius: 'var(--radius-xs)',
                border: '1px solid var(--color-hairline-strong)',
                backgroundColor: 'var(--color-surface-card)',
                color: 'var(--color-status-error)',
                cursor: isCancelling ? 'wait' : 'pointer',
                lineHeight: 1.2,
              }}
              onMouseEnter={(e) => {
                if (!isCancelling) {
                  e.currentTarget.style.backgroundColor = 'var(--color-status-error-bg)'
                }
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.backgroundColor = 'var(--color-surface-card)'
              }}
              title="取消该核查"
            >
              {isCancelling ? '…' : '取消'}
            </button>
          )}
        </div>
      )}

      {/* Progress bar for in-progress checks — single hairline orange voltage */}
      {isInProgress && totalRefs > 0 && (
        <div style={{ marginTop: 'var(--space-xs)' }}>
          <div
            style={{
              height: '2px',
              borderRadius: 'var(--radius-pill)',
              backgroundColor: 'var(--color-hairline)',
              overflow: 'hidden',
            }}
          >
            <div
              className="progress-bar"
              style={{
                height: '100%',
                width: `${Math.round(progressPercent)}%`,
                borderRadius: 'var(--radius-pill)',
                transition: 'width 0.3s ease',
              }}
            />
          </div>
        </div>
      )}

      {/* Action buttons — absolutely positioned, hover-revealed (preserved behavior) */}
      {isConfirmingDelete ? (
        <div
          className="absolute flex items-center"
          style={{
            top: 'var(--space-xs)',
            right: 'var(--space-xs)',
            gap: 'var(--space-xxs)',
            padding: '2px 4px',
            borderRadius: 'var(--radius-sm)',
            backgroundColor: 'var(--color-status-error-bg)',
            border: '1px solid var(--color-status-error)',
          }}
        >
          <button
            onClick={handleConfirmDelete}
            className="transition-colors"
            style={{
              padding: '2px',
              borderRadius: 'var(--radius-xs)',
              border: 'none',
              backgroundColor: 'transparent',
              color: 'var(--color-status-error)',
              cursor: 'pointer',
              display: 'inline-flex',
            }}
            title="确认删除"
          >
            <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
            </svg>
          </button>
          <button
            onClick={handleCancelDelete}
            className="transition-colors"
            style={{
              padding: '2px',
              borderRadius: 'var(--radius-xs)',
              border: 'none',
              backgroundColor: 'transparent',
              color: 'var(--color-body)',
              cursor: 'pointer',
              display: 'inline-flex',
            }}
            title="取消"
          >
            <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>
      ) : !isEditing && !isPlaceholder && (
        <div
          className="history-item-actions absolute flex items-center"
          style={{
            top: 'var(--space-xs)',
            right: 'var(--space-xs)',
            gap: 'var(--space-xxs)',
            padding: '2px 4px',
            borderRadius: 'var(--radius-sm)',
            backgroundColor: isSelected
              ? 'var(--color-canvas)'
              : 'var(--color-canvas-soft)',
            border: '1px solid var(--color-hairline)',
          }}
        >
          <button
            onClick={handleEditStart}
            className="transition-colors cursor-pointer"
            style={{
              padding: '2px',
              borderRadius: 'var(--radius-xs)',
              border: 'none',
              backgroundColor: 'transparent',
              color: 'var(--color-muted)',
              display: 'inline-flex',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-ink)' }}
            onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-muted)' }}
            title="编辑标签"
          >
            <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z"
              />
            </svg>
          </button>
          <button
            onClick={handleDelete}
            className="transition-colors cursor-pointer"
            style={{
              padding: '2px',
              borderRadius: 'var(--radius-xs)',
              border: 'none',
              backgroundColor: 'transparent',
              color: 'var(--color-muted)',
              display: 'inline-flex',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-status-error)' }}
            onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-muted)' }}
            title="删除"
          >
            <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"
              />
            </svg>
          </button>
        </div>
      )}
    </div>
  )
})

export default HistoryItem

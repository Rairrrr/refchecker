import { useMemo, useState } from 'react'
import HistoryItem from './HistoryItem'
import * as api from '../../utils/api'
import { useHistoryStore } from '../../stores/useHistoryStore'
import { formatDate } from '../../utils/formatters'
import { logger } from '../../utils/logger'

/**
 * Collapsible group of batch checks in the history sidebar.
 *
 * Editorial restyle: header uses .editorial-caption-upper with a line chevron,
 * children indented with 12px left padding (no nested box).
 */
export default function BatchGroup({
  batchId,
  batchLabel,
  items,
  isCollapsed,
  onToggle,
  selectedCheckId,
}) {
  const [isCancelling, setIsCancelling] = useState(false)
  const [isConfirmingDelete, setIsConfirmingDelete] = useState(false)
  const [isEditingLabel, setIsEditingLabel] = useState(false)
  const [editValue, setEditValue] = useState('')
  const { fetchHistory, deleteCheck, selectCheck } = useHistoryStore()

  const fallbackLabel = `Batch · ${items.length} ${items.length === 1 ? 'paper' : 'papers'}`

  const handleEditStart = (e) => {
    e.stopPropagation()
    setEditValue(batchLabel || fallbackLabel)
    setIsEditingLabel(true)
  }

  const handleEditSave = async () => {
    if (editValue.trim() && editValue.trim() !== batchLabel) {
      try {
        await api.updateBatchLabel(batchId, editValue.trim())
        await fetchHistory()
        logger.info('BatchGroup', `Label updated for batch ${batchId}`)
      } catch (error) {
        logger.error('BatchGroup', 'Failed to update label', error)
      }
    }
    setIsEditingLabel(false)
  }

  const handleEditKeyDown = (e) => {
    if (e.key === 'Enter') {
      handleEditSave()
    } else if (e.key === 'Escape') {
      setIsEditingLabel(false)
    }
  }

  // Calculate batch stats
  const stats = useMemo(() => {
    const total = items.length
    const completed = items.filter(i => i.status === 'completed').length
    const inProgress = items.filter(i => i.status === 'in_progress').length
    const errors = items.filter(i => i.status === 'error').length

    const timestamps = items
      .map(i => i.timestamp)
      .filter(Boolean)
      .sort((a, b) => new Date(b) - new Date(a))
    const mostRecentTimestamp = timestamps[0] || null

    return {
      total,
      completed,
      inProgress,
      errors,
      isComplete: completed + errors === total && inProgress === 0,
      mostRecentTimestamp,
    }
  }, [items])

  // Check if any item in batch is selected
  const hasSelectedItem = items.some(i => i.id === selectedCheckId)

  const handleCancelBatch = async (e) => {
    e.stopPropagation()
    if (isCancelling) return

    setIsCancelling(true)
    try {
      logger.info('BatchGroup', `Cancelling batch ${batchId}`)
      await api.cancelBatch(batchId)
      await fetchHistory()
      logger.info('BatchGroup', `Batch ${batchId} cancelled`)
    } catch (error) {
      logger.error('BatchGroup', 'Failed to cancel batch', error)
    } finally {
      setIsCancelling(false)
    }
  }

  const handleDeleteClick = (e) => {
    e.stopPropagation()
    setIsConfirmingDelete(true)
  }

  const handleConfirmDelete = async (e) => {
    e.stopPropagation()
    try {
      for (const item of items) {
        await deleteCheck(item.id)
      }
      logger.info('BatchGroup', `Batch ${batchId} and all children deleted`)
    } catch (error) {
      logger.error('BatchGroup', 'Failed to delete batch', error)
    }
    setIsConfirmingDelete(false)
  }

  const handleCancelDelete = (e) => {
    e.stopPropagation()
    setIsConfirmingDelete(false)
  }

  const handleHeaderClick = () => {
    if (!hasSelectedItem && items.length > 0) {
      selectCheck(items[0].id)
    }
  }

  const handleToggleClick = (e) => {
    e.stopPropagation()
    onToggle()
  }

  return (
    <div>
      {/* Batch header — caption-upper + ghost chevron toggle */}
      <div
        onClick={handleHeaderClick}
        className="cursor-pointer transition-colors history-item-hoverable relative"
        style={{
          padding: 'var(--space-sm) var(--space-base)',
          backgroundColor: hasSelectedItem ? 'var(--color-hairline-soft)' : 'transparent',
        }}
      >
        {/* Top row: chevron + label + actions */}
        <div className="flex items-center" style={{ gap: 'var(--space-xs)' }}>
          {/* Expand/collapse toggle (ghost button) */}
          <button
            onClick={handleToggleClick}
            className="transition-colors flex-shrink-0"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              width: '20px',
              height: '20px',
              padding: 0,
              border: 'none',
              backgroundColor: 'transparent',
              color: 'var(--color-muted)',
              cursor: 'pointer',
              borderRadius: 'var(--radius-xs)',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-ink)' }}
            onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-muted)' }}
            title={isCollapsed ? 'Expand' : 'Collapse'}
            aria-label={isCollapsed ? 'Expand batch' : 'Collapse batch'}
          >
            <svg
              className="w-3.5 h-3.5 transition-transform"
              style={{ transform: isCollapsed ? 'rotate(-90deg)' : 'rotate(0deg)' }}
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={1.5}
            >
              <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
            </svg>
          </button>

          {/* Batch label */}
          <div className="flex-1 min-w-0">
            {isEditingLabel ? (
              <input
                type="text"
                value={editValue}
                onChange={(e) => setEditValue(e.target.value)}
                onBlur={handleEditSave}
                onKeyDown={handleEditKeyDown}
                onClick={(e) => e.stopPropagation()}
                autoFocus
                className="w-full focus:outline-none"
                style={{
                  padding: 'var(--space-xxs) var(--space-xs)',
                  fontSize: 'var(--type-caption-upper)',
                  letterSpacing: 'var(--tracking-caption-upper)',
                  textTransform: 'uppercase',
                  fontWeight: 600,
                  borderRadius: 'var(--radius-xs)',
                  border: '1px solid var(--color-primary)',
                  backgroundColor: 'var(--color-surface-card)',
                  color: 'var(--color-ink)',
                }}
              />
            ) : (
              <div
                className="editorial-caption-upper"
                style={{
                  color: 'var(--color-muted)',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
                title={batchLabel || fallbackLabel}
              >
                {batchLabel || fallbackLabel}
              </div>
            )}
          </div>

          {/* Edit/delete actions (hover-revealed) */}
          <div
            className="history-item-actions flex items-center flex-shrink-0"
            style={{ gap: 'var(--space-xxs)' }}
          >
            {!isEditingLabel && !isConfirmingDelete && (
              <button
                onClick={handleEditStart}
                className="transition-colors"
                style={{
                  padding: '2px',
                  borderRadius: 'var(--radius-xs)',
                  border: 'none',
                  backgroundColor: 'transparent',
                  color: 'var(--color-muted)',
                  cursor: 'pointer',
                  display: 'inline-flex',
                }}
                onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-ink)' }}
                onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-muted)' }}
                title="Edit batch label"
              >
                <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z"
                  />
                </svg>
              </button>
            )}

            {isConfirmingDelete ? (
              <div
                className="flex items-center"
                style={{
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
                  title="Confirm delete"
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
                  title="Cancel"
                >
                  <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>
            ) : (
              !isEditingLabel && (
                <button
                  onClick={handleDeleteClick}
                  className="transition-colors"
                  style={{
                    padding: '2px',
                    borderRadius: 'var(--radius-xs)',
                    border: 'none',
                    backgroundColor: 'transparent',
                    color: 'var(--color-muted)',
                    cursor: 'pointer',
                    display: 'inline-flex',
                  }}
                  onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-status-error)' }}
                  onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-muted)' }}
                  title="Delete batch"
                >
                  <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"
                    />
                  </svg>
                </button>
              )
            )}
          </div>
        </div>

        {/* Meta row: progress + date (.mono, muted) */}
        <div
          className="flex items-center"
          style={{
            marginTop: '4px',
            marginLeft: 'calc(20px + var(--space-xs))',
            gap: 'var(--space-xs)',
            fontSize: 'var(--type-caption)',
            color: 'var(--color-muted)',
          }}
        >
          <span className="mono" style={{ whiteSpace: 'nowrap' }}>
            {stats.completed}/{stats.total} done
          </span>
          {stats.mostRecentTimestamp && (
            <>
              <span aria-hidden="true">·</span>
              <span className="mono" style={{ whiteSpace: 'nowrap' }}>
                {formatDate(stats.mostRecentTimestamp)}
              </span>
            </>
          )}
          {stats.inProgress > 0 && (
            <svg
              className="animate-spin w-3 h-3 flex-shrink-0"
              fill="none"
              viewBox="0 0 24 24"
              style={{ color: 'var(--color-primary)' }}
            >
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="3" />
              <path
                className="opacity-75"
                fill="currentColor"
                d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
              />
            </svg>
          )}

          {/* Cancel batch (hover-revealed for in-progress) */}
          {stats.inProgress > 0 && (
            <button
              onClick={handleCancelBatch}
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
              title="Cancel all in batch"
            >
              {isCancelling ? '…' : 'Cancel'}
            </button>
          )}
        </div>
      </div>

      {/* Child items — indented with 12px left padding, hairline divider above */}
      {!isCollapsed && (
        <div
          style={{
            paddingLeft: 'var(--space-sm)',
            borderTop: '1px solid var(--color-hairline-soft)',
          }}
        >
          {items.map((item, idx) => (
            <div
              key={item.id}
              style={{
                borderTop: idx === 0 ? 'none' : '1px solid var(--color-hairline-soft)',
              }}
            >
              <HistoryItem
                item={item}
                isSelected={item.id === selectedCheckId}
                compact
              />
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

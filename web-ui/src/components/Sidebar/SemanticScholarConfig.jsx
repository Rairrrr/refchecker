import { useState } from 'react'
import * as api from '../../utils/api'
import { logger } from '../../utils/logger'
import { useKeyStore } from '../../stores/useKeyStore'
import Button from '../common/Button'

/**
 * Semantic Scholar API key configuration component.
 *
 * Editorial restyle: section header in caption-upper, mono input field,
 * Button common component for save/delete/cancel actions.
 */
export default function SemanticScholarConfig() {
  const { hasKey, setKey, deleteKey } = useKeyStore()
  const [isEditing, setIsEditing] = useState(false)
  const [apiKey, setApiKey] = useState('')
  const [isSaving, setIsSaving] = useState(false)
  const [isValidating, setIsValidating] = useState(false)
  const [error, setError] = useState(null)

  const handleSave = async () => {
    if (!apiKey.trim()) {
      setError('API key cannot be empty')
      return
    }

    try {
      setIsValidating(true)
      setError(null)

      const validationResponse = await api.validateSemanticScholarKey(apiKey.trim())

      if (!validationResponse.data.valid) {
        setError(validationResponse.data.message || 'Invalid API key')
        setIsValidating(false)
        return
      }

      logger.info('SemanticScholarConfig', 'API key validated successfully')
      setIsValidating(false)

      setIsSaving(true)
      setKey('semantic_scholar', apiKey.trim())
      setIsEditing(false)
      setApiKey('')
      logger.info('SemanticScholarConfig', 'API key saved in memory for this tab')
    } catch (err) {
      logger.error('SemanticScholarConfig', 'Failed to save key', err)
      setError(err.response?.data?.detail || 'Failed to validate API key')
    } finally {
      setIsValidating(false)
      setIsSaving(false)
    }
  }

  const handleDelete = () => {
    try {
      setIsSaving(true)
      setError(null)
      deleteKey('semantic_scholar')
      setIsEditing(false)
      setApiKey('')
      logger.info('SemanticScholarConfig', 'API key cleared from this tab')
    } catch (err) {
      logger.error('SemanticScholarConfig', 'Failed to delete key', err)
      setError(err.response?.data?.detail || 'Failed to delete API key')
    } finally {
      setIsSaving(false)
    }
  }

  const handleCancel = () => {
    setIsEditing(false)
    setApiKey('')
    setError(null)
  }

  const inputStyle = {
    backgroundColor: 'var(--color-surface-card)',
    border: `1px solid ${error ? 'var(--color-status-error)' : 'var(--color-hairline-strong)'}`,
    borderRadius: 'var(--radius-md)',
    color: 'var(--color-ink)',
    fontSize: 'var(--type-body-sm)',
    fontFamily: 'var(--font-mono)',
    padding: '8px 12px',
    width: '100%',
    outline: 'none',
  }

  return (
    <div>
      <h2
        className="editorial-caption-upper"
        style={{
          color: 'var(--color-muted)',
          marginBottom: 'var(--space-xs)',
        }}
      >
        Semantic Scholar
      </h2>

      {/* Status display */}
      {!isEditing ? (
        <div className="flex items-center justify-between" style={{ gap: 'var(--space-xs)' }}>
          <div className="flex items-center" style={{ gap: 'var(--space-xs)' }}>
            <span
              style={{
                fontSize: 'var(--type-body-sm)',
                color: 'var(--color-ink)',
              }}
            >
              API Key
            </span>
            {hasKey('semantic_scholar') ? (
              <span className="status-badge status-badge--verified">
                Set
              </span>
            ) : (
              <span
                style={{
                  fontSize: 'var(--type-caption)',
                  color: 'var(--color-muted)',
                }}
              >
                Not set
              </span>
            )}
          </div>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setIsEditing(true)}
          >
            {hasKey('semantic_scholar') ? 'Edit' : 'Add'}
          </Button>
        </div>
      ) : (
        /* Edit form */
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-xs)' }}>
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            onPaste={(e) => e.stopPropagation()}
            placeholder={hasKey('semantic_scholar') ? 'Enter new key…' : 'Enter API key…'}
            className="mono"
            style={inputStyle}
            disabled={isSaving || isValidating}
            autoFocus
            onKeyDown={(e) => {
              if (e.key === 'Enter') handleSave()
              if (e.key === 'Escape') handleCancel()
            }}
          />

          {error && (
            <div
              style={{
                fontSize: 'var(--type-caption)',
                color: 'var(--color-status-error)',
              }}
            >
              {error}
            </div>
          )}

          <div className="flex" style={{ gap: 'var(--space-xs)' }}>
            <Button
              variant="primary"
              size="sm"
              onClick={handleSave}
              disabled={isSaving || isValidating || !apiKey.trim()}
              loading={isValidating || isSaving}
            >
              {isValidating ? 'Validating…' : isSaving ? 'Saving…' : 'Save'}
            </Button>
            {hasKey('semantic_scholar') && (
              <Button
                variant="danger"
                size="sm"
                onClick={handleDelete}
                disabled={isSaving || isValidating}
              >
                Delete
              </Button>
            )}
            <Button
              variant="secondary"
              size="sm"
              onClick={handleCancel}
              disabled={isSaving || isValidating}
            >
              Cancel
            </Button>
          </div>
        </div>
      )}

      <div
        style={{
          fontSize: 'var(--type-caption)',
          color: 'var(--color-muted)',
          marginTop: 'var(--space-xs)',
        }}
      >
        Optional. Stored in memory for this tab only.
      </div>
    </div>
  )
}

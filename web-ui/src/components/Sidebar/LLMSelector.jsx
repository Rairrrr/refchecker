import { useState, useRef, useEffect } from 'react'
import { createPortal } from 'react-dom'
import { useConfigStore } from '../../stores/useConfigStore'
import { useAuthStore } from '../../stores/useAuthStore'
import { useKeyStore } from '../../stores/useKeyStore'
import LLMConfigModal from './LLMConfigModal'
import { logger } from '../../utils/logger'

/**
 * LLM configuration selector with dropdown.
 *
 * Editorial restyle: trigger is a secondary-style pill (white + hairline),
 * dropdown panel uses surface-card bg, hairline border, subtle shadow.
 * Active model marked with checkmark + primary color text.
 *
 * @param {Object} props
 * @param {string} props.mode - extraction or hallucination
 */
export default function LLMSelector({ mode = 'extraction' }) {
  const {
    configs,
    selectedConfigId,
    selectedExtractionConfigId,
    selectedHallucinationConfigId,
    selectConfig,
    selectExtractionConfig,
    selectHallucinationConfig,
    deleteConfig,
    isLoading,
  } = useConfigStore()
  const multiuser = useAuthStore(state => state.multiuser)
  const hasKeyInBrowser = useKeyStore(state => state.hasKey)
  const hallucinationCapableProviders = ['openai', 'anthropic', 'google', 'azure']
  const isHallucinationMode = mode === 'hallucination'
  const visibleConfigs = isHallucinationMode
    ? configs.filter(config => hallucinationCapableProviders.includes(config.provider))
    : configs
  const activeSelectedId = isHallucinationMode
    ? selectedHallucinationConfigId
    : (selectedExtractionConfigId || selectedConfigId)

  // A config is "valid" (selectable) if it has a key:
  //   single-user: has_key flag from DB
  //   multi-user: the current tab has a key for that provider
  const configHasKey = (config) => {
    if (!config) return false
    if (config.provider === 'vllm') return true
    if (hasKeyInBrowser(`llm:${config.id}`)) return true
    if (hasKeyInBrowser(config.provider)) return true
    if (multiuser) return false
    return !!config.has_key || configs.some(existing => (
      existing.provider === config.provider && existing.has_key
    ))
  }
  const [isOpen, setIsOpen] = useState(false)
  const [showModal, setShowModal] = useState(false)
  const [editConfig, setEditConfig] = useState(null)
  const [confirmingDeleteId, setConfirmingDeleteId] = useState(null)
  const [menuStyle, setMenuStyle] = useState(null)
  const dropdownRef = useRef(null)

  const selectedConfig = visibleConfigs.find(c => c.id === activeSelectedId && configHasKey(c))

  // Format display name as model (the configuration name field has been removed).
  const formatConfigName = (config) => {
    if (!config) return 'No LLM configured'
    return config.model || config.name || `${config.provider} (default)`
  }

  // Find a keyless config for the same provider to use as prefill when creating new configs
  const findPrefillConfig = () => {
    const keylessConfigs = visibleConfigs.filter(c => !configHasKey(c))
    return keylessConfigs.length > 0 ? keylessConfigs[0] : null
  }

  // Close dropdown when clicking outside
  useEffect(() => {
    const handleClickOutside = (e) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target)) {
        setIsOpen(false)
        setConfirmingDeleteId(null)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  useEffect(() => {
    if (!isOpen) return undefined

    const updateMenuPosition = () => {
      const rect = dropdownRef.current?.getBoundingClientRect()
      if (!rect) return

      const viewportPadding = 16
      const availableBelow = window.innerHeight - rect.bottom - viewportPadding
      const availableAbove = rect.top - viewportPadding
      const menuMaxHeight = Math.min(320, Math.max(180, Math.max(availableBelow, availableAbove)))
      const openAbove = availableBelow < 220 && availableAbove > availableBelow

      setMenuStyle({
        position: 'fixed',
        left: `${rect.left}px`,
        top: openAbove ? 'auto' : `${rect.bottom + 4}px`,
        bottom: openAbove ? `${window.innerHeight - rect.top + 4}px` : 'auto',
        width: `${rect.width}px`,
        maxHeight: `${menuMaxHeight}px`,
        zIndex: 1000,
      })
    }

    updateMenuPosition()
    window.addEventListener('resize', updateMenuPosition)
    window.addEventListener('scroll', updateMenuPosition, true)
    return () => {
      window.removeEventListener('resize', updateMenuPosition)
      window.removeEventListener('scroll', updateMenuPosition, true)
    }
  }, [isOpen])

  const handleSelect = (config) => {
    if (!configHasKey(config)) {
      setEditConfig(config)
      setShowModal(true)
      setIsOpen(false)
      return
    }
    logger.info('LLMSelector', `Selected config ${config.id}`)
    if (isHallucinationMode) {
      selectHallucinationConfig(config.id)
    } else if (selectExtractionConfig) {
      selectExtractionConfig(config.id)
    } else {
      selectConfig(config.id)
    }
    setIsOpen(false)
  }

  const handleDeleteClick = (e, id) => {
    e.stopPropagation()
    setConfirmingDeleteId(id)
  }

  const handleConfirmDelete = async (e, id) => {
    e.stopPropagation()
    try {
      await deleteConfig(id)
      logger.info('LLMSelector', `Deleted config ${id}`)
    } catch (error) {
      logger.error('LLMSelector', 'Failed to delete config', error)
    }
    setConfirmingDeleteId(null)
  }

  const handleCancelDelete = (e) => {
    e.stopPropagation()
    setConfirmingDeleteId(null)
  }

  return (
    <div className="relative" ref={dropdownRef}>
      {/* Dropdown trigger — secondary-pill style */}
      <button
        onClick={() => {
          setIsOpen(!isOpen)
          setConfirmingDeleteId(null)
        }}
        className="w-full flex items-center justify-between transition-colors cursor-pointer"
        style={{
          padding: '7px 12px',
          height: '32px',
          backgroundColor: 'var(--color-surface-card)',
          color: 'var(--color-ink)',
          border: '1px solid var(--color-hairline-strong)',
          borderRadius: 'var(--radius-sm)',
          fontSize: 'var(--type-body-sm)',
          fontWeight: 500,
          lineHeight: 1,
          gap: 'var(--space-xs)',
        }}
        onMouseEnter={(e) => {
          if (!isLoading) {
            e.currentTarget.style.backgroundColor = 'var(--color-hairline-soft)'
          }
        }}
        onMouseLeave={(e) => {
          e.currentTarget.style.backgroundColor = 'var(--color-surface-card)'
        }}
        disabled={isLoading}
      >
        <span
          className="truncate"
          style={{
            color: selectedConfig ? 'var(--color-ink)' : 'var(--color-muted)',
          }}
        >
          {selectedConfig
            ? formatConfigName(selectedConfig)
            : (isLoading ? 'Loading…' : 'No LLM configured')}
        </span>
        <svg
          className="w-3.5 h-3.5 flex-shrink-0 transition-transform"
          style={{ transform: isOpen ? 'rotate(180deg)' : 'rotate(0deg)' }}
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={1.5}
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
        </svg>
      </button>

      {/* Dropdown panel */}
      {isOpen && menuStyle && createPortal((
        <div
          className="overflow-hidden"
          onMouseDown={(event) => event.stopPropagation()}
          style={{
            backgroundColor: 'var(--color-surface-card)',
            border: '1px solid var(--color-hairline)',
            borderRadius: 'var(--radius-md)',
            boxShadow: '0 4px 16px rgba(38, 37, 30, 0.06)',
            ...menuStyle,
          }}
        >
          {/* Existing configs */}
          <div
            className="overflow-y-auto"
            style={{ maxHeight: `calc(${menuStyle.maxHeight} - 41px)` }}
          >
            {visibleConfigs.length === 0 ? (
              <div
                style={{
                  padding: 'var(--space-sm)',
                  fontSize: 'var(--type-body-sm)',
                  color: 'var(--color-muted)',
                }}
              >
                {isHallucinationMode
                  ? 'No hallucination-capable configurations'
                  : 'No configurations'}
              </div>
            ) : (
              visibleConfigs.map(config => {
                const selectable = configHasKey(config)
                const isActive = config.id === activeSelectedId
                return (
                  <div
                    key={config.id}
                    className="flex items-center justify-between cursor-pointer transition-colors"
                    style={{
                      padding: 'var(--space-xs) var(--space-sm)',
                      backgroundColor: isActive
                        ? 'var(--color-hairline-soft)'
                        : 'transparent',
                      gap: 'var(--space-xs)',
                    }}
                    onMouseEnter={(e) => {
                      if (!isActive) {
                        e.currentTarget.style.backgroundColor = 'var(--color-hairline-soft)'
                      }
                    }}
                    onMouseLeave={(e) => {
                      if (!isActive) {
                        e.currentTarget.style.backgroundColor = 'transparent'
                      }
                    }}
                  >
                    <div
                      className="flex-1 min-w-0 flex items-center"
                      style={{ gap: 'var(--space-xs)' }}
                      onClick={() => handleSelect(config)}
                    >
                      {/* Active checkmark indicator */}
                      <span
                        className="flex-shrink-0 inline-flex items-center justify-center"
                        style={{ width: '14px', height: '14px' }}
                      >
                        {isActive && (
                          <svg
                            className="w-3.5 h-3.5"
                            fill="none"
                            viewBox="0 0 24 24"
                            stroke="currentColor"
                            strokeWidth={2}
                            style={{ color: 'var(--color-primary)' }}
                          >
                            <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                          </svg>
                        )}
                      </span>
                      <div className="flex-1 min-w-0">
                        <div
                          className="truncate"
                          style={{
                            fontSize: 'var(--type-body-sm)',
                            fontWeight: 500,
                            color: isActive ? 'var(--color-primary)' : 'var(--color-ink)',
                          }}
                        >
                          {formatConfigName(config)}
                        </div>
                        <div
                          className="truncate mono"
                          style={{
                            fontSize: 'var(--type-caption)',
                            color: 'var(--color-muted)',
                          }}
                        >
                          {config.provider}
                          {config.model ? ` / ${config.model}` : ''}
                          {!selectable ? ' / key needed' : ''}
                          {config.provider === 'vllm' ? ' / extraction only' : ''}
                        </div>
                      </div>
                    </div>

                    {/* Edit/delete actions */}
                    <div className="flex items-center" style={{ gap: 'var(--space-xxs)' }}>
                      {confirmingDeleteId === config.id ? (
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
                            onClick={(e) => handleConfirmDelete(e, config.id)}
                            className="transition-colors"
                            style={{
                              padding: '2px',
                              border: 'none',
                              backgroundColor: 'transparent',
                              color: 'var(--color-status-error)',
                              cursor: 'pointer',
                              display: 'inline-flex',
                              borderRadius: 'var(--radius-xs)',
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
                              border: 'none',
                              backgroundColor: 'transparent',
                              color: 'var(--color-body)',
                              cursor: 'pointer',
                              display: 'inline-flex',
                              borderRadius: 'var(--radius-xs)',
                            }}
                            title="Cancel"
                          >
                            <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                              <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                            </svg>
                          </button>
                        </div>
                      ) : (
                        <>
                          <button
                            onClick={(e) => {
                              e.stopPropagation()
                              setEditConfig(config)
                              setShowModal(true)
                              setIsOpen(false)
                            }}
                            className="transition-colors cursor-pointer"
                            style={{
                              padding: '2px',
                              border: 'none',
                              backgroundColor: 'transparent',
                              color: 'var(--color-muted)',
                              display: 'inline-flex',
                              borderRadius: 'var(--radius-xs)',
                            }}
                            onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-ink)' }}
                            onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-muted)' }}
                            title="Edit configuration"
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
                            onClick={(e) => handleDeleteClick(e, config.id)}
                            className="transition-colors cursor-pointer"
                            style={{
                              padding: '2px',
                              border: 'none',
                              backgroundColor: 'transparent',
                              color: 'var(--color-muted)',
                              display: 'inline-flex',
                              borderRadius: 'var(--radius-xs)',
                            }}
                            onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-status-error)' }}
                            onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-muted)' }}
                            title="Delete configuration"
                          >
                            <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                              <path
                                strokeLinecap="round"
                                strokeLinejoin="round"
                                d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"
                              />
                            </svg>
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                )
              })
            )}
          </div>

          {/* Add new config */}
          <div style={{ borderTop: '1px solid var(--color-hairline)' }}>
            <button
              onClick={() => {
                setIsOpen(false)
                setEditConfig(null)
                setShowModal(true)
              }}
              className="w-full flex items-center transition-colors cursor-pointer"
              style={{
                padding: 'var(--space-xs) var(--space-sm)',
                gap: 'var(--space-xs)',
                fontSize: 'var(--type-body-sm)',
                color: 'var(--color-primary)',
                backgroundColor: 'transparent',
                border: 'none',
                fontWeight: 500,
              }}
              onMouseEnter={(e) => {
                e.currentTarget.style.backgroundColor = 'var(--color-hairline-soft)'
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.backgroundColor = 'transparent'
              }}
            >
              <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 5v14m7-7H5" />
              </svg>
              <span>Add LLM Configuration</span>
            </button>
          </div>
        </div>
      ), document.body)}

      {/* Add/Edit Modal */}
      <LLMConfigModal
        isOpen={showModal}
        onClose={() => {
          setShowModal(false)
          setEditConfig(null)
        }}
        editConfig={editConfig}
        prefillConfig={!editConfig ? findPrefillConfig() : null}
        selectionMode={mode}
      />
    </div>
  )
}

import { useState, useEffect, useMemo } from 'react'
import Modal from '../common/Modal'
import Button from '../common/Button'
import { useConfigStore } from '../../stores/useConfigStore'
import { useKeyStore } from '../../stores/useKeyStore'
import { useAuthStore } from '../../stores/useAuthStore'
import { validateLLMConfig, listLLMModels } from '../../utils/api'
import { logger } from '../../utils/logger'

// Keep in sync with src/refchecker/config/settings.py DEFAULT_EXTRACTION_MODELS
const PROVIDERS = [
  { id: 'openai', name: 'OpenAI', defaultModel: 'gpt-4.1', requiresKey: true, hallucinationCapable: true },
  { id: 'anthropic', name: 'Anthropic', defaultModel: 'claude-sonnet-4-6', requiresKey: true, hallucinationCapable: true },
  { id: 'google', name: 'Google', defaultModel: 'gemini-3.1-flash-lite-preview', requiresKey: true, hallucinationCapable: true },
  { id: 'azure', name: 'Azure OpenAI', defaultModel: 'gpt-4.1', requiresKey: true, requiresEndpoint: true, hallucinationCapable: true },
  { id: 'vllm', name: 'vLLM (Local)', defaultModel: 'meta-llama/Llama-3.1-8B-Instruct', requiresKey: false, requiresEndpoint: true, hallucinationCapable: false },
]

/**
 * Modal for adding/editing LLM configurations
 */
export default function LLMConfigModal({ isOpen, onClose, editConfig = null, prefillConfig = null, selectionMode = 'extraction' }) {
  const { addConfig, updateConfig, configs, selectHallucinationConfig, selectConfig } = useConfigStore()
  const multiuser = useAuthStore(state => state.multiuser)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [isValidating, setIsValidating] = useState(false)
  const [error, setError] = useState(null)

  const [formData, setFormData] = useState({
    provider: 'anthropic',
    model: '',
    api_key: '',
    endpoint: '',
  })

  // Live model lookup state
  const [modelOptions, setModelOptions] = useState([]) // string[]
  const [modelSource, setModelSource] = useState(null) // 'live' | 'fallback' | null
  const [modelFetching, setModelFetching] = useState(false)
  const [modelError, setModelError] = useState(null)

  // Test-connection state
  const [testResult, setTestResult] = useState(null) // { ok, message }
  const [testing, setTesting] = useState(false)

  // Reset form when modal opens/closes or editConfig changes
  useEffect(() => {
    if (isOpen) {
      // When creating a new config with a prefillConfig (keyless config for same provider),
      // use its model/provider so the user just needs to add the API key
      const source = editConfig || prefillConfig
      const defaultProvider = source?.provider || 'anthropic'
      setFormData({
        provider: defaultProvider,
        model: source?.model || '',
        api_key: '',
        endpoint: source?.endpoint || '',
      })
      setError(null)
    }
  }, [isOpen, editConfig, prefillConfig])

  const availableProviders = useMemo(
    () => (multiuser ? PROVIDERS.filter(p => p.id !== 'vllm') : PROVIDERS),
    [multiuser],
  )
  const selectedProvider = availableProviders.find(p => p.id === formData.provider)
  const existingProviderConfig = configs.find(config => (
    config.provider === formData.provider &&
    config.id !== editConfig?.id &&
    (config.has_key || useKeyStore.getState().hasKey(config.provider) || useKeyStore.getState().hasKey(`llm:${config.id}`))
  ))
  const reusableProviderKey = (
    useKeyStore.getState().getKey(formData.provider) ||
    (existingProviderConfig ? useKeyStore.getState().getKey(`llm:${existingProviderConfig.id}`) : null)
  )
  const hasReusableProviderKey = !!existingProviderConfig || !!reusableProviderKey

  useEffect(() => {
    if (!multiuser) return
    if (formData.provider === 'vllm') {
      const fallbackProvider = availableProviders[0]
      setFormData(prev => ({
        ...prev,
        provider: fallbackProvider?.id || 'anthropic',
        model: '',
        endpoint: '',
      }))
    }
  }, [availableProviders, formData.provider, multiuser])

  const handleChange = (e) => {
    const { name, value } = e.target
    setFormData(prev => ({ ...prev, [name]: value }))
    setError(null)
  }

  const handleProviderChange = (e) => {
    const provider = e.target.value
    setFormData(prev => ({
      ...prev,
      provider,
      model: '', // Reset model when provider changes
      endpoint: provider === 'vllm' ? 'http://localhost:8000' : prev.endpoint,
    }))
    setError(null)
    setModelOptions([])
    setModelSource(null)
    setModelError(null)
    setTestResult(null)
  }

  // Live model lookup — falls back to the curated static list when the
  // provider's /models endpoint isn't available or returns an error.
  const handleFetchModels = async () => {
    setModelError(null)
    setModelFetching(true)
    try {
      const effectiveKey = formData.api_key.trim() || reusableProviderKey || undefined
      const res = await listLLMModels(
        formData.provider,
        effectiveKey,
        formData.endpoint.trim() || undefined,
      )
      setModelOptions(res.data.models || [])
      setModelSource(res.data.source || 'fallback')
      if (res.data.error) setModelError(res.data.error)
    } catch (err) {
      setModelError(err.response?.data?.detail || err.message || 'Lookup failed')
      setModelOptions([])
      setModelSource(null)
    } finally {
      setModelFetching(false)
    }
  }

  // "Test connection" — runs the same validation the Save flow does, but
  // without persisting. Lets users iterate on model+key before committing.
  const handleTestConnection = async () => {
    setTestResult(null)
    if (selectedProvider?.requiresKey && !formData.api_key.trim() && !reusableProviderKey) {
      setTestResult({ ok: false, message: 'Enter an API key first.' })
      return
    }
    if (selectedProvider?.requiresEndpoint && !formData.endpoint.trim()) {
      setTestResult({ ok: false, message: 'Endpoint URL is required.' })
      return
    }
    setTesting(true)
    try {
      const payload = {
        provider: formData.provider,
        model: formData.model.trim() || selectedProvider?.defaultModel || null,
        api_key: formData.api_key.trim() || reusableProviderKey || undefined,
        endpoint: formData.endpoint.trim() || undefined,
      }
      const res = await validateLLMConfig(payload)
      if (res.data?.valid) {
        setTestResult({ ok: true, message: res.data.message || res.data.warning || 'Connection successful' })
      } else {
        setTestResult({ ok: false, message: res.data?.error || 'Validation failed' })
      }
    } catch (err) {
      let msg = err.response?.data?.detail
      if (Array.isArray(msg)) msg = msg.map(e => e.msg || JSON.stringify(e)).join(', ')
      else if (msg && typeof msg !== 'string') msg = msg.message || JSON.stringify(msg)
      setTestResult({ ok: false, message: msg || err.message || 'Test failed' })
    } finally {
      setTesting(false)
    }
  }

  const validate = () => {
    if (selectedProvider?.requiresKey && !editConfig && !formData.api_key.trim() && !hasReusableProviderKey) {
      setError('API key is required')
      return false
    }

    if (selectedProvider?.requiresEndpoint && !formData.endpoint.trim()) {
      setError('Endpoint URL is required')
      return false
    }

    return true
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    
    if (!validate()) return

    setIsSubmitting(true)
    setError(null)

    try {
      const effectiveModel = formData.model.trim() || selectedProvider?.defaultModel || null
      const configData = {
        // Name is no longer user-editable; use the model identifier so it
        // shows up consistently in selectors and history rows.
        name: effectiveModel || formData.provider,
        provider: formData.provider,
        model: effectiveModel,
        endpoint: formData.endpoint.trim() || null,
      }

      const effectiveApiKey = formData.api_key.trim() || reusableProviderKey

      // Only include API key if it was entered or is available from this browser cache.
      if (effectiveApiKey) {
        configData.api_key = effectiveApiKey
      }

      // Validate API connection before saving (only for new configs or when API key is provided)
      if (selectedProvider?.requiresKey && (effectiveApiKey || (!editConfig && !existingProviderConfig))) {
        setIsValidating(true)
        try {
          const validationData = {
            provider: configData.provider,
            model: configData.model,
            api_key: effectiveApiKey,
            endpoint: configData.endpoint,
          }
          logger.info('LLMConfigModal', 'Validating API connection...', { provider: configData.provider, model: configData.model })
          const response = await validateLLMConfig(validationData)
          if (!response.data.valid) {
            throw new Error(response.data.error || 'API validation failed')
          }
          if (response.data.warning) {
            logger.warn('LLMConfigModal', 'API validation warning', response.data.warning)
            // Don't setError here — the modal will close after save and
            // the warning would only flash briefly as a red error banner.
          }
          logger.info('LLMConfigModal', 'API validation successful')
        } catch (validationErr) {
          logger.error('LLMConfigModal', 'API validation failed', validationErr)
          // Handle various error response formats and sanitize output
          let errorMsg = 'Unknown error'
          const detail = validationErr.response?.data?.detail
          
          if (detail) {
            if (typeof detail === 'string') {
              errorMsg = detail
            } else if (Array.isArray(detail)) {
              // Pydantic validation errors - extract just the message
              const messages = detail.map(err => {
                const field = err.loc?.slice(1).join('.') || 'field'
                return `${field}: ${err.msg}`
              })
              errorMsg = messages.join(', ')
            } else if (detail.message) {
              errorMsg = detail.message
            } else {
              errorMsg = 'Validation failed'
            }
          } else if (validationErr.response?.data?.message) {
            errorMsg = validationErr.response.data.message
          } else if (typeof validationErr.message === 'string') {
            errorMsg = validationErr.message
          }
          
          // Remove any API key from error message for security
          errorMsg = errorMsg.replace(/sk-[a-zA-Z0-9-_]+/g, '[REDACTED]')
          errorMsg = errorMsg.replace(/"api_key":\s*"[^"]+"/g, '"api_key":"[REDACTED]"')
          
          setError(`API validation failed: ${errorMsg}`)
          setIsValidating(false)
          setIsSubmitting(false)
          return
        }
        setIsValidating(false)
      }

      let savedConfig = null
      if (editConfig) {
        savedConfig = await updateConfig(editConfig.id, configData)
        // Re-fetch to get updated has_key flags
        await useConfigStore.getState().fetchConfigs()
        logger.info('LLMConfigModal', 'Config updated')
      } else if (prefillConfig) {
        // Update the existing keyless config instead of creating a duplicate
        savedConfig = await updateConfig(prefillConfig.id, configData)
        // Re-fetch configs to get updated has_key flags from backend
        await useConfigStore.getState().fetchConfigs()
        if (selectionMode === 'hallucination') {
          selectHallucinationConfig(prefillConfig.id)
        } else {
          await selectConfig(prefillConfig.id)
        }
        logger.info('LLMConfigModal', 'Keyless config updated with key')
      } else {
        savedConfig = await addConfig(configData, { selectFor: selectionMode })
        logger.info('LLMConfigModal', 'Config created')
      }

      // Save the API key in memory for this tab so it's available for check submissions
      if (effectiveApiKey) {
        const configId = editConfig?.id || prefillConfig?.id || savedConfig?.id
        if (configId) {
          useKeyStore.getState().setKey(`llm:${configId}`, effectiveApiKey)
        }
        useKeyStore.getState().setKey(formData.provider, effectiveApiKey)
        logger.info('LLMConfigModal', 'API key saved to local key store', { provider: formData.provider })
      }

      onClose()
    } catch (err) {
      logger.error('LLMConfigModal', 'Failed to save config', err)
      setError(err.response?.data?.detail || err.message || 'Failed to save configuration')
    } finally {
      setIsSubmitting(false)
      setIsValidating(false)
    }
  }

  return (
    <Modal 
      isOpen={isOpen} 
      onClose={onClose} 
      title={editConfig ? 'Edit LLM Configuration' : 'Add LLM Configuration'}
      size="md"
    >
      <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-base)' }}>
        {/* Provider */}
        <div>
          <label
            htmlFor="provider"
            className="editorial-caption-upper"
            style={{
              display: 'block',
              color: 'var(--color-muted)',
              marginBottom: 'var(--space-xxs)',
            }}
          >
            Provider
          </label>
          <select
            id="provider"
            name="provider"
            value={formData.provider}
            onChange={handleProviderChange}
            className="w-full focus:outline-none"
            style={{
              padding: '8px 12px',
              backgroundColor: 'var(--color-surface-card)',
              border: '1px solid var(--color-hairline-strong)',
              borderRadius: 'var(--radius-md)',
              color: 'var(--color-ink)',
              fontSize: 'var(--type-body-sm)',
            }}
          >
            {availableProviders.map(p => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
          <p
            style={{
              marginTop: 'var(--space-xxs)',
              fontSize: 'var(--type-caption)',
              color: 'var(--color-muted)',
            }}
          >
            {selectedProvider?.hallucinationCapable
              ? 'Can be used for extraction and hallucination checks.'
              : 'Local vLLM is available for extraction only.'}
          </p>
        </div>

        {/* Model — combobox */}
        <div>
          <label
            htmlFor="model"
            className="editorial-caption-upper"
            style={{
              display: 'block',
              color: 'var(--color-muted)',
              marginBottom: 'var(--space-xxs)',
            }}
          >
            Model <span style={{ textTransform: 'none', letterSpacing: 0, fontWeight: 400 }}>(optional)</span>
          </label>
          <div className="flex" style={{ gap: 'var(--space-xs)' }}>
            <input
              type="text"
              id="model"
              name="model"
              list="llm-model-options"
              autoComplete="off"
              value={formData.model}
              onChange={handleChange}
              placeholder={selectedProvider?.defaultModel || 'Default model'}
              className="flex-1 mono focus:outline-none"
              style={{
                padding: '8px 12px',
                backgroundColor: 'var(--color-surface-card)',
                border: '1px solid var(--color-hairline-strong)',
                borderRadius: 'var(--radius-md)',
                color: 'var(--color-ink)',
                fontSize: 'var(--type-body-sm)',
              }}
            />
            <Button
              type="button"
              variant="secondary"
              size="md"
              onClick={handleFetchModels}
              disabled={modelFetching}
              loading={modelFetching}
              title="Query the provider's /models endpoint with the current API key. Falls back to a curated list when the live lookup isn't supported."
            >
              {modelFetching ? 'Loading…' : 'Fetch'}
            </Button>
          </div>
          <datalist id="llm-model-options">
            {modelOptions.map(m => <option key={m} value={m} />)}
          </datalist>
          <p
            style={{
              marginTop: 'var(--space-xxs)',
              fontSize: 'var(--type-caption)',
              color: 'var(--color-muted)',
            }}
          >
            {modelSource === 'live'
              ? `Live list from provider (${modelOptions.length} models). You can also type any model id.`
              : modelSource === 'fallback'
                ? `Showing curated fallback list (${modelOptions.length} models). Type any model id, or click Fetch with a valid API key.`
                : `Default: ${selectedProvider?.defaultModel}. Type any model id, or click Fetch to query the provider with your API key.`}
          </p>
          {modelError && (
            <p
              style={{
                marginTop: 'var(--space-xxs)',
                fontSize: 'var(--type-caption)',
                color: 'var(--color-status-error)',
              }}
            >
              Lookup error: {modelError}
            </p>
          )}
        </div>

        {/* API Key */}
        {selectedProvider?.requiresKey && (
          <div>
            <label
              htmlFor="api_key"
              className="editorial-caption-upper"
              style={{
                display: 'block',
                color: 'var(--color-muted)',
                marginBottom: 'var(--space-xxs)',
              }}
            >
              API Key
              {editConfig && (
                <span style={{ textTransform: 'none', letterSpacing: 0, fontWeight: 400, marginLeft: 6 }}>
                  (leave blank to keep existing)
                </span>
              )}
            </label>
            <input
              type="password"
              id="api_key"
              name="api_key"
              value={formData.api_key}
              onChange={handleChange}
              placeholder={editConfig ? '••••••••' : hasReusableProviderKey ? 'Reuse existing provider key' : 'Enter API key'}
              className="w-full mono focus:outline-none"
              style={{
                padding: '8px 12px',
                backgroundColor: 'var(--color-surface-card)',
                border: '1px solid var(--color-hairline-strong)',
                borderRadius: 'var(--radius-md)',
                color: 'var(--color-ink)',
                fontSize: 'var(--type-body-sm)',
              }}
            />
            <p
              style={{
                marginTop: 'var(--space-xxs)',
                fontSize: 'var(--type-caption)',
                color: 'var(--color-muted)',
              }}
            >
              {multiuser
                ? 'Retrieved from this encrypted browser cache for the local web interface and not stored in the local database or on the server.'
                : hasReusableProviderKey && !editConfig
                  ? 'Defaults to the existing encrypted provider key in the local RefChecker database.'
                  : 'Stored encrypted in the local RefChecker database and never shown again.'}
            </p>
          </div>
        )}

        {/* Endpoint */}
        {selectedProvider?.requiresEndpoint && (
          <div>
            <label
              htmlFor="endpoint"
              className="editorial-caption-upper"
              style={{
                display: 'block',
                color: 'var(--color-muted)',
                marginBottom: 'var(--space-xxs)',
              }}
            >
              Endpoint URL
            </label>
            <input
              type="url"
              id="endpoint"
              name="endpoint"
              value={formData.endpoint}
              onChange={handleChange}
              placeholder={formData.provider === 'vllm' ? 'http://localhost:8000' : 'https://your-resource.openai.azure.com'}
              className="w-full mono focus:outline-none"
              style={{
                padding: '8px 12px',
                backgroundColor: 'var(--color-surface-card)',
                border: '1px solid var(--color-hairline-strong)',
                borderRadius: 'var(--radius-md)',
                color: 'var(--color-ink)',
                fontSize: 'var(--type-body-sm)',
              }}
            />
          </div>
        )}

        {/* Error message */}
        {error && (
          <div
            style={{
              padding: 'var(--space-sm)',
              borderRadius: 'var(--radius-md)',
              backgroundColor: 'var(--color-status-error-bg)',
              color: 'var(--color-status-error)',
              fontSize: 'var(--type-body-sm)',
              maxHeight: '120px',
              overflowY: 'auto',
              wordBreak: 'break-word',
            }}
          >
            {error}
          </div>
        )}

        {/* Test result */}
        {testResult && (
          <div
            style={{
              padding: 'var(--space-sm)',
              borderRadius: 'var(--radius-md)',
              backgroundColor: testResult.ok
                ? 'var(--color-status-verified-bg)'
                : 'var(--color-status-error-bg)',
              border: `1px solid ${testResult.ok ? 'var(--color-status-verified)' : 'var(--color-status-error)'}`,
              color: testResult.ok
                ? 'var(--color-status-verified)'
                : 'var(--color-status-error)',
              fontSize: 'var(--type-body-sm)',
              wordBreak: 'break-word',
            }}
          >
            {testResult.ok ? '✓ ' : '✗ '}{testResult.message}
          </div>
        )}

        {/* Actions */}
        <div
          className="flex justify-between items-center flex-wrap"
          style={{ gap: 'var(--space-sm)', paddingTop: 'var(--space-xs)' }}
        >
          <Button
            type="button"
            variant="secondary"
            onClick={handleTestConnection}
            disabled={isSubmitting || isValidating || testing}
            loading={testing}
            title="Run a small live call to verify the API key + model before saving"
          >
            {testing ? 'Testing…' : 'Test connection'}
          </Button>
          <div className="flex ml-auto" style={{ gap: 'var(--space-sm)' }}>
            <Button
              type="button"
              variant="secondary"
              onClick={onClose}
              disabled={isSubmitting || isValidating}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              loading={isSubmitting || isValidating}
            >
              {isValidating ? 'Validating…' : (editConfig ? 'Save Changes' : 'Add Configuration')}
            </Button>
          </div>
        </div>
      </form>
    </Modal>
  )
}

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
      setModelError(err.response?.data?.detail || err.message || '查询失败')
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
      setTestResult({ ok: false, message: '请先输入 API 密钥。' })
      return
    }
    if (selectedProvider?.requiresEndpoint && !formData.endpoint.trim()) {
      setTestResult({ ok: false, message: '需要填写端点 URL。' })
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
        setTestResult({ ok: true, message: res.data.message || res.data.warning || '连接成功' })
      } else {
        setTestResult({ ok: false, message: res.data?.error || '验证失败' })
      }
    } catch (err) {
      let msg = err.response?.data?.detail
      if (Array.isArray(msg)) msg = msg.map(e => e.msg || JSON.stringify(e)).join(', ')
      else if (msg && typeof msg !== 'string') msg = msg.message || JSON.stringify(msg)
      setTestResult({ ok: false, message: msg || err.message || '测试失败' })
    } finally {
      setTesting(false)
    }
  }

  const validate = () => {
    if (selectedProvider?.requiresKey && !editConfig && !formData.api_key.trim() && !hasReusableProviderKey) {
      setError('需要填写 API 密钥')
      return false
    }

    if (selectedProvider?.requiresEndpoint && !formData.endpoint.trim()) {
      setError('需要填写端点 URL')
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
            throw new Error(response.data.error || 'API 验证失败')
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
          let errorMsg = '未知错误'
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
              errorMsg = '验证失败'
            }
          } else if (validationErr.response?.data?.message) {
            errorMsg = validationErr.response.data.message
          } else if (typeof validationErr.message === 'string') {
            errorMsg = validationErr.message
          }
          
          // Remove any API key from error message for security
          errorMsg = errorMsg.replace(/sk-[a-zA-Z0-9-_]+/g, '[REDACTED]')
          errorMsg = errorMsg.replace(/"api_key":\s*"[^"]+"/g, '"api_key":"[REDACTED]"')
          
          setError(`API 验证失败：${errorMsg}`)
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
      setError(err.response?.data?.detail || err.message || '保存配置失败')
    } finally {
      setIsSubmitting(false)
      setIsValidating(false)
    }
  }

  return (
    <Modal 
      isOpen={isOpen} 
      onClose={onClose} 
      title={editConfig ? '编辑 LLM 配置' : '添加 LLM 配置'}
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
            供应商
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
              ? '可用于引用提取和编造检测。'
              : '本地 vLLM 仅支持引用提取。'}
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
            模型 <span style={{ textTransform: 'none', letterSpacing: 0, fontWeight: 400 }}>（可选）</span>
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
              placeholder={selectedProvider?.defaultModel || '默认模型'}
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
              title="使用当前 API 密钥查询供应商的 /models 端点。若不支持在线查询，则使用精选的备用列表。"
            >
              {modelFetching ? '加载中…' : '获取'}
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
              ? `来自供应商的实时列表（共 ${modelOptions.length} 个模型）。你也可以手动输入任意模型 ID。`
              : modelSource === 'fallback'
                ? `显示精选的备用列表（共 ${modelOptions.length} 个模型）。可手动输入任意模型 ID，或使用有效 API 密钥点击「获取」。`
                : `默认：${selectedProvider?.defaultModel}。可手动输入任意模型 ID，或点击「获取」用 API 密钥查询供应商。`}
          </p>
          {modelError && (
            <p
              style={{
                marginTop: 'var(--space-xxs)',
                fontSize: 'var(--type-caption)',
                color: 'var(--color-status-error)',
              }}
            >
              查询错误：{modelError}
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
              API 密钥
              {editConfig && (
                <span style={{ textTransform: 'none', letterSpacing: 0, fontWeight: 400, marginLeft: 6 }}>
                  （留空则保留现有值）
                </span>
              )}
            </label>
            <input
              type="password"
              id="api_key"
              name="api_key"
              value={formData.api_key}
              onChange={handleChange}
              placeholder={editConfig ? '••••••••' : hasReusableProviderKey ? '复用现有供应商密钥' : '请输入 API 密钥'}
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
                ? '密钥从浏览器加密缓存中读取，仅用于本地 Web 界面，不会保存到本地数据库或服务器上。'
                : hasReusableProviderKey && !editConfig
                  ? '默认使用本地 RefChecker 数据库中已有的加密供应商密钥。'
                  : '密钥将加密存储在本地 RefChecker 数据库中，且不会再次显示。'}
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
              端点 URL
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
            title="保存前发起一次小规模的实时调用，验证 API 密钥与模型是否可用"
          >
            {testing ? '测试中…' : '测试连接'}
          </Button>
          <div className="flex ml-auto" style={{ gap: 'var(--space-sm)' }}>
            <Button
              type="button"
              variant="secondary"
              onClick={onClose}
              disabled={isSubmitting || isValidating}
            >
              取消
            </Button>
            <Button
              type="submit"
              loading={isSubmitting || isValidating}
            >
              {isValidating ? '验证中…' : (editConfig ? '保存修改' : '添加配置')}
            </Button>
          </div>
        </div>
      </form>
    </Modal>
  )
}

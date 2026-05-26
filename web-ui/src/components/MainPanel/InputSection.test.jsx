import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import InputSection from './InputSection'

const mocks = vi.hoisted(() => ({
  startBatchCheck: vi.fn(),
  startCheck: vi.fn(),
  cancelCheckStore: vi.fn(),
  reset: vi.fn(),
  setError: vi.fn(),
  fetchHistory: vi.fn(),
  clearSelection: vi.fn(),
  selectCheck: vi.fn(),
  addToHistory: vi.fn(),
  registerSession: vi.fn(),
  getSelectedConfig: vi.fn(),
  getSelectedExtractionConfig: vi.fn(),
  getSelectedHallucinationConfig: vi.fn(),
  getKey: vi.fn(),
  logger: {
    info: vi.fn(),
    warn: vi.fn(),
    error: vi.fn(),
    debug: vi.fn(),
  },
}))

vi.mock('../../utils/api', () => ({
  startBatchCheck: mocks.startBatchCheck,
  startBatchFileCheck: vi.fn(),
  startCheck: vi.fn(),
  cancelCheck: vi.fn(),
}))

vi.mock('../../utils/logger', () => ({
  logger: mocks.logger,
}))

vi.mock('../../stores/useCheckStore', () => {
  const useCheckStore = () => ({
    status: 'idle',
    startCheck: mocks.startCheck,
    reset: mocks.reset,
    cancelCheck: mocks.cancelCheckStore,
    setError: mocks.setError,
  })

  useCheckStore.getState = () => ({
    registerSession: mocks.registerSession,
    sessionId: null,
  })

  return { useCheckStore }
})

vi.mock('../../stores/useConfigStore', () => ({
  useConfigStore: () => ({
    getSelectedConfig: mocks.getSelectedConfig,
    getSelectedExtractionConfig: mocks.getSelectedExtractionConfig,
    getSelectedHallucinationConfig: mocks.getSelectedHallucinationConfig,
  }),
}))

vi.mock('../../stores/useHistoryStore', () => {
  const useHistoryStore = () => ({
    fetchHistory: mocks.fetchHistory,
    clearSelection: mocks.clearSelection,
    selectCheck: mocks.selectCheck,
  })

  useHistoryStore.getState = () => ({
    addToHistory: mocks.addToHistory,
    selectedCheckId: -1,
  })

  return { useHistoryStore }
})

vi.mock('../../stores/useKeyStore', () => {
  const useKeyStore = () => ({})

  useKeyStore.getState = () => ({
    getKey: mocks.getKey,
  })

  return { useKeyStore }
})

vi.mock('../../hooks/useFileUpload', () => ({
  useFileUpload: () => ({
    file: null,
    isDragging: false,
    error: null,
    handleDragEnter: vi.fn(),
    handleDragLeave: vi.fn(),
    handleDragOver: vi.fn(),
    handleDrop: vi.fn(),
    handleInputChange: vi.fn(),
    clearFile: vi.fn(),
  }),
}))

describe('InputSection bulk mode', () => {
  beforeEach(() => {
    vi.clearAllMocks()

    mocks.getSelectedConfig.mockReturnValue({
      id: 7,
      provider: 'anthropic',
      model: 'claude-4',
      name: 'Hosted Claude',
    })
    mocks.getSelectedExtractionConfig.mockReturnValue({
      id: 7,
      provider: 'anthropic',
      model: 'claude-4',
      name: 'Hosted Claude',
    })
    mocks.getSelectedHallucinationConfig.mockReturnValue({
      id: 8,
      provider: 'google',
      model: 'gemini-2.5-flash',
      name: 'Hosted Gemini',
    })
    mocks.getKey.mockImplementation((provider) => {
      if (provider === 'anthropic') return 'llm-key'
      if (provider === 'google') return 'hallucination-key'
      if (provider === 'semantic_scholar') return 'ss-key'
      return null
    })
    mocks.startBatchCheck.mockResolvedValue({
      data: {
        batch_id: 'batch-1',
        batch_label: '2401.12345',
        checks: [
          {
            session_id: 'session-1',
            check_id: 42,
            source: '2401.12345',
          },
        ],
      },
    })
  })

  it('forwards only the Semantic Scholar key when starting a bulk URL batch', async () => {
    // Verification is deterministic — LLM fields (provider/model/use_llm/api_key
    // and hallucination_*) must NOT be sent. Only the Semantic Scholar key,
    // which is used by the metadata lookup pipeline and not by any LLM,
    // should be forwarded.
    render(<InputSection />)

    fireEvent.click(screen.getByRole('button', { name: '批量' }))
    fireEvent.change(screen.getByPlaceholderText(/每行输入一个 URL 或 arXiv ID/i), {
      target: { value: '2401.12345' },
    })
    fireEvent.click(screen.getByRole('button', { name: /核查\s*1\s*篇论文/ }))

    await waitFor(() => {
      expect(mocks.startBatchCheck).toHaveBeenCalledWith({
        urls: ['2401.12345'],
        batch_label: '2401.12345',
        semantic_scholar_api_key: 'ss-key',
      })
    })

    // Guard against regressions: assert that no LLM-related field is sent.
    const payload = mocks.startBatchCheck.mock.calls[0][0]
    const forbiddenKeys = [
      'llm_config_id',
      'llm_provider',
      'llm_model',
      'hallucination_config_id',
      'hallucination_provider',
      'hallucination_model',
      'use_llm',
      'api_key',
      'hallucination_api_key',
    ]
    for (const key of forbiddenKeys) {
      expect(payload).not.toHaveProperty(key)
    }

    expect(mocks.clearSelection).toHaveBeenCalledTimes(1)
    expect(mocks.registerSession).toHaveBeenCalledWith('session-1', 42)
    expect(mocks.addToHistory).toHaveBeenCalledWith(expect.objectContaining({
      id: 42,
      paper_source: '2401.12345',
      llm_provider: null,
      llm_model: null,
      hallucination_provider: null,
      hallucination_model: null,
      batch_id: 'batch-1',
      batch_label: '2401.12345',
    }))
    expect(mocks.selectCheck).toHaveBeenCalledWith(42)
    expect(mocks.startCheck).toHaveBeenCalledWith('session-1', 42, '2401.12345', 'url', null)
  })
})

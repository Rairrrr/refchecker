import { useEffect, useRef, useState } from 'react'
import { useDebugStore } from '../stores/useDebugStore'
import { useAuthStore } from '../stores/useAuthStore'
import { clearCache, clearDatabase } from '../utils/api'

/**
 * Debug log panel that shows real-time logs.
 * Only visible to admin users in multi-user mode.
 */
export default function DebugPanel() {
  const { user, multiuser } = useAuthStore()
  const { logs, isEnabled, isVisible, filter, toggleEnabled, toggleVisible, setFilter, clearLogs } = useDebugStore()
  const [clearing, setClearing] = useState(null)
  const logsEndRef = useRef(null)

  // Auto-scroll to bottom when new logs arrive
  useEffect(() => {
    if (isVisible && logsEndRef.current) {
      logsEndRef.current.scrollIntoView({ behavior: 'smooth' })
    }
  }, [logs, isVisible])

  // In multi-user mode, only admins can see the debug panel
  if (multiuser && !user?.is_admin) {
    return null
  }

  const filteredLogs = logs.filter(log => {
    if (filter === 'all') return true
    return log.level.toLowerCase() === filter
  })

  // Log severity colours route through design tokens so the debug
  // panel adapts to light/dark mode and uses the same semantic palette
  // as the rest of the UI (ERROR = red, WARN = amber, INFO = unknown
  // lavender to match the ❓ status badge). Hard-coded blue/grey was
  // an unstyled holdover from the original template.
  const getLevelColor = (level) => {
    switch (level) {
      case 'ERROR': return 'var(--color-status-error)'
      case 'WARN':  return 'var(--color-status-warning)'
      case 'INFO':  return 'var(--color-status-unknown)'
      case 'DEBUG': return 'var(--color-muted)'
      default:      return 'var(--color-text-muted)'
    }
  }

  const getLevelBg = (level) => {
    switch (level) {
      case 'ERROR': return 'var(--color-status-error-bg)'
      case 'WARN':  return 'var(--color-status-warning-bg)'
      case 'INFO':  return 'var(--color-status-unknown-bg)'
      default:      return 'transparent'
    }
  }

  const handleClearCache = async () => {
    if (!confirm('确认清除所有缓存的核查结果吗？')) return
    setClearing('cache')
    try {
      await clearCache()
    } catch (err) {
      alert('清除缓存失败：' + (err.response?.data?.detail || err.message))
    } finally {
      setClearing(null)
    }
  }

  const handleClearDatabase = async () => {
    if (!confirm('确认清除所有数据（缓存 + 历史记录）吗？此操作不可撤销。')) return
    setClearing('database')
    try {
      const response = await clearDatabase()
      alert(response.data.message)
      // Reload to refresh history panel
      window.location.reload()
    } catch (err) {
      alert('清除数据库失败：' + (err.response?.data?.detail || err.message))
    } finally {
      setClearing(null)
    }
  }

  // Debug toggle button (always visible). Three-state visual:
  //   enabled + visible → Cursor brand orange (active accent)
  //   enabled + hidden  → warm ink (configured but tucked away)
  //   disabled          → muted (off)
  const toggleButton = (
    <button
      onClick={toggleVisible}
      className="fixed bottom-4 right-4 z-50 p-2 rounded-full shadow-lg transition-all"
      style={{
        backgroundColor: isEnabled
          ? (isVisible ? 'var(--color-primary)' : 'var(--color-ink)')
          : 'var(--color-muted)',
        color: isEnabled ? 'var(--color-canvas)' : 'var(--color-text-muted)',
      }}
      title={isVisible ? '隐藏调试面板' : '显示调试面板'}
    >
      <svg className="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 20l4-16m4 4l4 4-4 4M6 16l-4-4 4-4" />
      </svg>
    </button>
  )

  if (!isVisible) {
    return toggleButton
  }

  return (
    <>
      {toggleButton}
      <div
        className="fixed bottom-16 right-4 z-40 w-[600px] max-w-[90vw] rounded-lg shadow-xl border overflow-hidden"
        style={{
          backgroundColor: '#1f2937',
          borderColor: '#374151',
          maxHeight: '50vh',
        }}
      >
        {/* Header */}
        <div 
          className="flex items-center justify-between px-4 py-2 border-b"
          style={{ borderColor: '#374151', backgroundColor: '#111827' }}
        >
          <div className="flex items-center gap-3">
            <span className="text-white font-medium text-sm">调试日志</span>
            <span 
              className="text-xs px-2 py-0.5 rounded"
              style={{ backgroundColor: '#374151', color: '#9ca3af' }}
            >
              {filteredLogs.length} 条日志
            </span>
          </div>
          <div className="flex items-center gap-2">
            {/* Clear Cache button */}
            <button
              onClick={handleClearCache}
              disabled={clearing !== null}
              className="text-xs px-2 py-1 rounded"
              style={{ backgroundColor: '#374151', color: '#9ca3af' }}
              title="清除核查缓存"
            >
              {clearing === 'cache' ? '...' : '清除缓存'}
            </button>

            {/* Clear All button */}
            <button
              onClick={handleClearDatabase}
              disabled={clearing !== null}
              className="text-xs px-2 py-1 rounded"
              style={{ backgroundColor: '#7f1d1d', color: '#fca5a5' }}
              title="清除全部数据（缓存 + 历史）"
            >
              {clearing === 'database' ? '...' : '清除全部'}
            </button>

            <div className="w-px h-4 bg-gray-600" />

            {/* Filter dropdown */}
            <select
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              className="text-xs px-2 py-1 rounded border-0"
              style={{ backgroundColor: '#374151', color: '#e5e7eb' }}
            >
              <option value="all">全部</option>
              <option value="error">错误</option>
              <option value="warn">警告</option>
              <option value="info">信息</option>
              <option value="debug">调试</option>
            </select>
            
            {/* Enable/Disable toggle */}
            <button
              onClick={toggleEnabled}
              className="text-xs px-2 py-1 rounded"
              style={{
                backgroundColor: isEnabled ? '#059669' : '#374151',
                color: isEnabled ? 'white' : '#9ca3af',
              }}
            >
              {isEnabled ? '开' : '关'}
            </button>

            {/* Clear logs button */}
            <button
              onClick={clearLogs}
              className="text-xs px-2 py-1 rounded"
              style={{ backgroundColor: '#374151', color: '#9ca3af' }}
            >
              清除日志
            </button>

            {/* Close button */}
            <button
              onClick={toggleVisible}
              className="text-gray-400 hover:text-white"
            >
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>
        </div>

        {/* Logs */}
        <div 
          className="overflow-y-auto font-mono text-xs"
          style={{ maxHeight: 'calc(50vh - 44px)' }}
        >
          {!isEnabled ? (
            <div className="p-4 text-center text-gray-500">
              调试日志已禁用。点击「开」启用。
            </div>
          ) : filteredLogs.length === 0 ? (
            <div className="p-4 text-center text-gray-500">
              暂无日志。开始核查后将显示日志。
            </div>
          ) : (
            filteredLogs.map(log => (
              <div
                key={log.id}
                className="px-3 py-1.5 border-b hover:bg-gray-800"
                style={{ 
                  borderColor: '#374151',
                  backgroundColor: getLevelBg(log.level),
                }}
              >
                <div className="flex items-start gap-2">
                  <span className="text-gray-500 shrink-0">
                    {log.timestamp.split('T')[1].split('.')[0]}
                  </span>
                  <span 
                    className="font-bold shrink-0 w-12"
                    style={{ color: getLevelColor(log.level) }}
                  >
                    {log.level}
                  </span>
                  <span className="text-purple-400 shrink-0">
                    [{log.component}]
                  </span>
                  <span className="text-gray-200 break-all">
                    {log.message}
                  </span>
                </div>
                {log.data && (
                  <pre 
                    className="mt-1 ml-24 text-gray-400 whitespace-pre-wrap break-all"
                    style={{ fontSize: '10px' }}
                  >
                    {log.data}
                  </pre>
                )}
              </div>
            ))
          )}
          <div ref={logsEndRef} />
        </div>
      </div>
    </>
  )
}

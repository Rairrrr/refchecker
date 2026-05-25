import { useEffect, useState, useRef, useCallback } from 'react'
import HistoryList from './HistoryList'
import { useConfigStore } from '../../stores/useConfigStore'
import { useHistoryStore } from '../../stores/useHistoryStore'
import { useCheckStore } from '../../stores/useCheckStore'
import { useSettingsStore } from '../../stores/useSettingsStore'
import { useAuthStore } from '../../stores/useAuthStore'
import { logger } from '../../utils/logger'

const MIN_WIDTH = 220
const MAX_WIDTH = 500
const DEFAULT_WIDTH = 280
const STORAGE_KEY = 'refchecker-sidebar-width'
const APP_VERSION = '1.0.0'
const GITHUB_URL = 'https://github.com/markrussinovich/refchecker'

/**
 * Sidebar component containing LLM selector and history list.
 * On mobile (<=1023px) it renders as a slide-out drawer controlled by
 * `mobileOpen` / `onMobileClose` props from App.
 *
 * Editorial restyle: cream-soft canvas, hairline separators, line-icons only,
 * .editorial-caption-upper for section headers.
 */
export default function Sidebar({ mobileOpen, onMobileClose }) {
  const { fetchConfigs } = useConfigStore()
  const { initializeWithPlaceholder, ensureNewRefcheckItem, selectCheck } = useHistoryStore()
  const status = useCheckStore(s => s.status)
  const reset = useCheckStore(s => s.reset)
  const { toggleSettings } = useSettingsStore()
  const isAuthLoading = useAuthStore(s => s.isLoading)
  const [width, setWidth] = useState(() => {
    const saved = localStorage.getItem(STORAGE_KEY)
    return saved ? Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, parseInt(saved, 10))) : DEFAULT_WIDTH
  })
  const [isResizing, setIsResizing] = useState(false)
  const sidebarRef = useRef(null)

  useEffect(() => {
    // Don't fetch configs until auth check has finished
    if (isAuthLoading) return
    logger.info('Sidebar', 'Initializing sidebar data')
    fetchConfigs()
    // Use initializeWithPlaceholder for startup - adds placeholder and selects it
    initializeWithPlaceholder()
  }, [fetchConfigs, initializeWithPlaceholder, isAuthLoading])

  // Save width to localStorage when it changes
  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, width.toString())
  }, [width])

  const startResizing = useCallback((e) => {
    e.preventDefault()
    setIsResizing(true)
  }, [])

  const stopResizing = useCallback(() => {
    setIsResizing(false)
  }, [])

  const resize = useCallback((e) => {
    if (isResizing && sidebarRef.current) {
      const newWidth = e.clientX - sidebarRef.current.getBoundingClientRect().left
      if (newWidth >= MIN_WIDTH && newWidth <= MAX_WIDTH) {
        setWidth(newWidth)
      }
    }
  }, [isResizing])

  useEffect(() => {
    if (isResizing) {
      window.addEventListener('mousemove', resize)
      window.addEventListener('mouseup', stopResizing)
      document.body.style.cursor = 'col-resize'
      document.body.style.userSelect = 'none'
    }

    return () => {
      window.removeEventListener('mousemove', resize)
      window.removeEventListener('mouseup', stopResizing)
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
    }
  }, [isResizing, resize, stopResizing])

  const sidebarContent = (
    <>
      {/* Wordmark header — small editorial display */}
      <div
        className="flex-shrink-0"
        style={{
          padding: 'var(--space-base) var(--space-base) var(--space-sm)',
          borderBottom: '1px solid var(--color-hairline)',
        }}
      >
        <div
          className="editorial-display-sm"
          style={{ color: 'var(--color-ink)', lineHeight: 1.1 }}
        >
          RefChecker
        </div>
        <div
          className="editorial-caption-upper"
          style={{ color: 'var(--color-muted)', marginTop: '2px' }}
        >
          citation verifier
        </div>
      </div>

      {/* New Refcheck — primary CTA */}
      <div
        className="flex-shrink-0"
        style={{ padding: 'var(--space-sm) var(--space-base)' }}
      >
        <button
          onClick={() => {
            ensureNewRefcheckItem()
            if (status !== 'checking') {
              reset()
            }
            selectCheck(-1)
          }}
          className="w-full flex items-center justify-center transition-colors cursor-pointer"
          style={{
            gap: 'var(--space-xs)',
            padding: '10px 14px',
            backgroundColor: 'var(--color-primary)',
            color: 'var(--color-on-primary)',
            border: '1px solid transparent',
            borderRadius: 'var(--radius-md)',
            fontSize: 'var(--type-body-sm)',
            fontWeight: 500,
            lineHeight: 1,
          }}
          onMouseEnter={(e) => {
            e.currentTarget.style.backgroundColor = 'var(--color-primary-active)'
          }}
          onMouseLeave={(e) => {
            e.currentTarget.style.backgroundColor = 'var(--color-primary)'
          }}
          title="Create new refcheck"
        >
          {/* Line plus icon */}
          <svg
            xmlns="http://www.w3.org/2000/svg"
            className="w-4 h-4"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth={1.5}
          >
            <path strokeLinecap="round" strokeLinejoin="round" d="M12 5v14m7-7H5" />
          </svg>
          <span>New refcheck</span>
        </button>
      </div>

      {/* History Section — scrollable */}
      <div className="flex-1 flex flex-col overflow-hidden min-h-0">
        <div
          style={{
            padding: 'var(--space-md) var(--space-base) var(--space-xs)',
          }}
        >
          <h2
            className="editorial-caption-upper"
            style={{ color: 'var(--color-muted)', margin: 0 }}
          >
            History
          </h2>
        </div>
        <HistoryList />
      </div>

      {/* Footer — settings + theme indicator + version + github */}
      <div
        className="flex-shrink-0"
        style={{
          padding: 'var(--space-sm) var(--space-base)',
          borderTop: '1px solid var(--color-hairline)',
        }}
      >
        {/* Settings row */}
        <button
          onClick={toggleSettings}
          className="flex items-center w-full transition-colors cursor-pointer"
          style={{
            gap: 'var(--space-xs)',
            padding: 'var(--space-xs) var(--space-sm)',
            borderRadius: 'var(--radius-sm)',
            backgroundColor: 'transparent',
            color: 'var(--color-body)',
            fontSize: 'var(--type-body-sm)',
            border: 'none',
          }}
          onMouseEnter={(e) => {
            e.currentTarget.style.backgroundColor = 'var(--color-hairline-soft)'
          }}
          onMouseLeave={(e) => {
            e.currentTarget.style.backgroundColor = 'transparent'
          }}
          title="Settings"
        >
          {/* Line settings icon (gear, 1.5px stroke) */}
          <svg
            xmlns="http://www.w3.org/2000/svg"
            className="w-4 h-4"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth={1.5}
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z"
            />
            <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
          </svg>
          <span>Settings</span>
        </button>

        {/* Meta row — version + github */}
        <div
          className="flex items-center justify-between"
          style={{
            padding: 'var(--space-xs) var(--space-sm) 0',
            color: 'var(--color-muted)',
          }}
        >
          <span
            className="mono"
            style={{ fontSize: 'var(--type-caption)' }}
          >
            v{APP_VERSION}
          </span>
          <a
            href={GITHUB_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="transition-colors"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              color: 'var(--color-muted)',
              textDecoration: 'none',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.color = 'var(--color-ink)'
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.color = 'var(--color-muted)'
            }}
            title="View on GitHub"
            aria-label="View on GitHub"
          >
            {/* Line GitHub icon (mark, 1.5px stroke equivalent) */}
            <svg
              xmlns="http://www.w3.org/2000/svg"
              className="w-4 h-4"
              fill="currentColor"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path d="M12 .5C5.65.5.5 5.65.5 12c0 5.08 3.29 9.39 7.86 10.91.58.11.79-.25.79-.56v-2c-3.2.7-3.88-1.37-3.88-1.37-.52-1.33-1.28-1.68-1.28-1.68-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.77 2.7 1.26 3.36.96.1-.75.4-1.26.73-1.55-2.55-.29-5.24-1.28-5.24-5.69 0-1.26.45-2.29 1.18-3.1-.12-.29-.51-1.46.11-3.04 0 0 .97-.31 3.18 1.18a11 11 0 015.79 0c2.21-1.49 3.18-1.18 3.18-1.18.62 1.58.23 2.75.11 3.04.73.81 1.18 1.84 1.18 3.1 0 4.42-2.69 5.39-5.25 5.68.41.36.78 1.06.78 2.14v3.17c0 .31.21.67.8.56C20.21 21.39 23.5 17.08 23.5 12 23.5 5.65 18.35.5 12 .5z" />
            </svg>
          </a>
        </div>
      </div>
    </>
  )

  return (
    <>
      {/* Desktop sidebar */}
      <aside
        ref={sidebarRef}
        className="sidebar-desktop flex flex-col h-full relative"
        style={{
          width: `${width}px`,
          minWidth: `${MIN_WIDTH}px`,
          maxWidth: `${MAX_WIDTH}px`,
          backgroundColor: 'var(--sidebar-bg)',
          borderRight: '1px solid var(--color-hairline)',
        }}
      >
        {sidebarContent}

        {/* Resize handle (desktop only) */}
        <div
          onMouseDown={startResizing}
          className="absolute top-0 right-0 w-1 h-full cursor-col-resize transition-colors"
          style={{
            backgroundColor: isResizing ? 'var(--color-primary)' : 'transparent',
          }}
        />
      </aside>

      {/* Mobile drawer overlay */}
      {mobileOpen && (
        <div
          className="sidebar-backdrop fixed inset-0 z-40"
          onClick={onMobileClose}
          style={{
            display: 'block',
            backgroundColor: 'rgba(38, 37, 30, 0.55)',
          }}
        />
      )}
      <aside
        className="sidebar-drawer fixed inset-y-0 left-0 z-50 flex flex-col w-72"
        style={{
          backgroundColor: 'var(--sidebar-bg)',
          borderRight: '1px solid var(--color-hairline)',
          transform: mobileOpen ? 'translateX(0)' : 'translateX(-100%)',
          display: 'none', // hidden on desktop; overridden below
        }}
        /* show only on mobile via inline style toggled by CSS media query trick:
           we use a className and a @media rule wouldn't override inline display,
           so we use a data-attr approach instead */
      >
        <style>{`
          @media (max-width: 1023px) {
            .sidebar-drawer { display: flex !important; }
          }
        `}</style>
        {sidebarContent}
      </aside>
    </>
  )
}

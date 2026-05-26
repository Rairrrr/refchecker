import { useState, useRef, useEffect, memo } from 'react'
import {
  formatAuthors,
  exportReferenceAsMarkdown,
  exportReferenceAsPlainText,
  exportReferenceAsBibtex,
  copyToClipboard
} from '../../utils/formatters'
import {
  getEffectiveReferenceStatus,
  llmFoundMetadataMatchesCitation,
} from '../../utils/referenceStatus'
import { openExternal, isTauri } from '../../utils/tauriBridge'

// Click handler that routes link clicks through Tauri's shell plugin when
// running inside the desktop app. Belt-and-braces alongside the global
// capture-phase handler in main.jsx — if the global one is somehow
// missed (e.g. by an earlier listener calling stopImmediatePropagation),
// the explicit onClick here still does the right thing.
const handleExternalClick = (url) => (e) => {
  if (!isTauri()) return // let the browser handle it normally
  if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return
  e.preventDefault()
  openExternal(url)
}

const urlPattern = /https?:\/\/[^\s]+/g

// Parse error_details to extract cited/actual values and format on separate lines
// Handles new format: "Title mismatch:\n       cited:  value\n       actual: value"
const parseErrorDetails = (details) => {
  if (!details) return null

  // Split by newlines to handle multiline format
  const lines = details.split('\n')

  if (lines.length >= 3) {
    // New three-line format: prefix on first line, cited on second, actual on third
    const prefix = lines[0].replace(/:$/, '').trim() // Remove trailing colon

    // Extract value after "cited:" (with any amount of whitespace)
    const citedLine = lines[1]
    const citedMatch = citedLine.match(/cited:\s*(.*)/)
    const cited = citedMatch ? citedMatch[1].trim() : null

    // Extract value after "actual:" or "source says:" (with any amount of whitespace)
    // Backend renamed `actual:` -> `source says:`; accept both for backward compatibility.
    const actualLine = lines[2]
    const actualMatch = actualLine.match(/(?:actual|source says):\s*(.*)/)
    const actual = actualMatch ? actualMatch[1].trim() : null

    return { prefix, cited, actual, isMultiline: true }
  }

  // Legacy format: "prefix cited: 'value' actual: 'value'" on one line (with quotes)
  const citedMatch = details.match(/cited:\s*'([^']*)'/)
  const actualMatch = details.match(/(?:actual|source says):\s*'([^']*)'/)

  // Get the prefix (everything before "cited:" if it exists)
  let prefix = details
  const citedIndex = details.indexOf('cited:')
  if (citedIndex > 0) {
    prefix = details.substring(0, citedIndex).trim()
  } else if (citedIndex === 0) {
    prefix = null
  }

  return {
    prefix,
    cited: citedMatch ? citedMatch[1] : null,
    actual: actualMatch ? actualMatch[1] : null,
    isMultiline: false
  }
}

// Render text with clickable URLs, preserving surrounding text
const renderTextWithLinks = (text) => {
  if (!text) return null

  const parts = []
  let lastIndex = 0
  let match

  while ((match = urlPattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index))
    }
    const url = match[0]
    parts.push({ type: 'link', url })
    lastIndex = match.index + url.length
  }

  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex))
  }

  return parts.map((part, idx) => {
    if (typeof part === 'string') {
      return <span key={`txt-${idx}`}>{part}</span>
    }
    return (
      <a
        key={`url-${idx}`}
        href={part.url}
        target="_blank"
        rel="noopener noreferrer"
        className="hover:underline"
        style={{ color: 'var(--color-link)' }}
      >
        {part.url}
      </a>
    )
  })
}

// Render long text collapsed to 3 visible rows with a chevron toggle to the left
const COLLAPSE_LINES = 3
const LINE_HEIGHT_EM = 1.4

function CollapsibleText({ text }) {
  const [expanded, setExpanded] = useState(false)
  const [needsCollapse, setNeedsCollapse] = useState(false)
  const contentRef = useRef(null)
  const collapsedMaxHeight = `${COLLAPSE_LINES * LINE_HEIGHT_EM}em`

  useEffect(() => {
    if (contentRef.current) {
      const el = contentRef.current
      const lineH = parseFloat(getComputedStyle(el).lineHeight) || (parseFloat(getComputedStyle(el).fontSize) * LINE_HEIGHT_EM)
      setNeedsCollapse(el.scrollHeight > lineH * COLLAPSE_LINES + 2)
    }
  }, [text])

  if (!text) return null

  return (
    <div style={{ position: 'relative', minWidth: 0 }}>
      {needsCollapse && (
        <button
          onClick={() => setExpanded(e => !e)}
          title={expanded ? '收起' : '展开'}
          onMouseEnter={e => {
            e.currentTarget.style.background = 'var(--color-bg-hover)'
            e.currentTarget.style.borderColor = 'var(--color-text-secondary)'
            e.currentTarget.style.color = 'var(--color-text-primary)'
          }}
          onMouseLeave={e => {
            e.currentTarget.style.background = 'var(--color-bg-secondary)'
            e.currentTarget.style.borderColor = 'var(--color-border)'
            e.currentTarget.style.color = 'var(--color-text-secondary)'
          }}
          style={{
            position: 'absolute',
            left: '-28px',
            top: `calc(${COLLAPSE_LINES} * ${LINE_HEIGHT_EM}em - 22px)`,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            width: '20px',
            height: '20px',
            border: '1px solid var(--color-border)',
            borderRadius: '4px',
            background: 'var(--color-bg-secondary)',
            color: 'var(--color-text-secondary)',
            cursor: 'pointer',
            padding: 0,
            fontSize: '12px',
            lineHeight: 1,
            zIndex: 1,
            transition: 'background 0.15s ease, border-color 0.15s ease, color 0.15s ease',
          }}
        >
          <svg
            width="12"
            height="12"
            viewBox="0 0 12 12"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            style={{
              transform: expanded ? 'rotate(180deg)' : 'none',
              transition: 'transform 0.15s ease',
            }}
          >
            <polyline points="2,4 6,8 10,4" />
          </svg>
        </button>
      )}
      <span
        ref={contentRef}
        style={{
          display: 'block',
          lineHeight: `${LINE_HEIGHT_EM}em`,
          maxHeight: (!expanded && needsCollapse) ? collapsedMaxHeight : 'none',
          overflow: 'hidden',
        }}
      >
        {renderTextWithLinks(text)}
      </span>
    </div>
  )
}

/**
 * Individual reference card matching CLI output format
 */
const ReferenceCard = memo(function ReferenceCard({ reference, index, displayIndex, totalRefs: _totalRefs, isCheckComplete = false }) {
  // Always use the original index for consistent numbering, even when filtered
  const numberToShow = typeof index === 'number' ? index : (typeof displayIndex === 'number' ? displayIndex : 0)
  const assessment = reference.hallucination_assessment || {}
  const foundMetadataMatchesCitation = llmFoundMetadataMatchesCitation(reference)
  const status = getEffectiveReferenceStatus(reference, isCheckComplete)

  // Export menu state
  const [showExportMenu, setShowExportMenu] = useState(false)
  const exportMenuRef = useRef(null)

  // Close export menu on outside click
  useEffect(() => {
    const handleClickOutside = (event) => {
      if (exportMenuRef.current && !exportMenuRef.current.contains(event.target)) {
        setShowExportMenu(false)
      }
    }
    if (showExportMenu) {
      document.addEventListener('mousedown', handleClickOutside)
    }
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [showExportMenu])

  // Handle export for this single reference
  const handleExport = async (format) => {
    let content
    switch (format) {
      case 'markdown':
        content = exportReferenceAsMarkdown(reference)
        break
      case 'plaintext':
        content = exportReferenceAsPlainText(reference)
        break
      case 'bibtex':
        content = exportReferenceAsBibtex(reference)
        break
      default:
        content = exportReferenceAsMarkdown(reference)
    }
    await copyToClipboard(content)
    setShowExportMenu(false)
  }

  // Map status to the editorial status token. Verified/warning/error/unknown
  // come from --color-status-* vars; checking/pending fall back to a subtle
  // muted tone so the spinner never dominates the layout.
  const getStatusToken = () => {
    switch (status) {
      case 'verified':       return { color: 'var(--color-status-verified)', bg: 'var(--color-status-verified-bg)', label: '已核实',         glyph: '✓', badge: 'verified' }
      case 'warning':        return { color: 'var(--color-status-warning)',  bg: 'var(--color-status-warning-bg)',  label: '字段不一致',   glyph: '⚠', badge: 'warning'  }
      case 'error':          return { color: 'var(--color-status-error)',    bg: 'var(--color-status-error-bg)',    label: '错误',            glyph: '✕', badge: 'error'    }
      case 'hallucination':  return { color: 'var(--color-status-error)',    bg: 'var(--color-status-error-bg)',    label: '高度疑似编造', glyph: '🚩', badge: 'error' }
      case 'suggestion':     return { color: 'var(--color-status-unknown)',  bg: 'var(--color-status-unknown-bg)',  label: '建议',       glyph: 'ⓘ', badge: 'unknown'  }
      case 'unverified':     return { color: 'var(--color-status-unknown)',  bg: 'var(--color-status-unknown-bg)',  label: '未核实',       glyph: '?',      badge: 'unknown'  }
      case 'unchecked':      return { color: 'var(--color-muted)',           bg: 'var(--color-surface-strong)',     label: '未核查',      glyph: '–', badge: 'unknown'  }
      case 'checking':       return { color: 'var(--color-muted-soft)',      bg: 'var(--color-surface-strong)',     label: '核查中',         glyph: '',       badge: 'unknown'  }
      case 'pending':        return { color: 'var(--color-muted-soft)',      bg: 'var(--color-surface-strong)',     label: '等待中',           glyph: '',       badge: 'unknown'  }
      default:               return { color: 'var(--color-muted)',           bg: 'var(--color-surface-strong)',     label: '未知',          glyph: '?',      badge: 'unknown'  }
    }
  }

  const statusToken = getStatusToken()

  // Small typographic status glyph in the matching status color. Used inline
  // beside Warning / Error / Suggestion labels instead of the old colored SVG.
  const renderInlineGlyph = (color, glyph) => (
    <span
      aria-hidden="true"
      className="flex-shrink-0 inline-flex items-center justify-center"
      style={{
        color,
        width: '16px',
        height: '20px',
        fontSize: '14px',
        lineHeight: 1,
        fontWeight: 600,
      }}
    >
      {glyph}
    </span>
  )

  // Spinner used for checking/pending states — recolored to muted-soft so it
  // stays subtle and never competes with the headline status badge.
  const renderPendingSpinner = (title) => (
    <span className="inline-flex items-center" title={title}>
      <svg
        className="animate-spin"
        viewBox="0 0 24 24"
        fill="none"
        style={{ color: 'var(--color-muted-soft)', width: '14px', height: '14px' }}
      >
        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="3" />
        <path
          className="opacity-75"
          fill="currentColor"
          d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
        />
      </svg>
    </span>
  )

  // Format URL type for display
  const formatUrlType = (type) => {
    switch (type) {
      case 'llm_verified': return '已验证链接'
      case 'verified_url': return '已验证链接'
      case 'semantic_scholar': return '已验证链接'
      case 'arxiv': return 'arXiv 链接'
      case 'doi': return 'DOI 链接'
      case 'openalex': return 'OpenAlex 链接'
      case 'openreview': return 'OpenReview 链接'
      default: return 'URL'
    }
  }

  const formatWarningType = (type) => {
    switch (type) {
      case 'author': return '作者'
      case 'year': return '年份'
      case 'venue': return '发表来源'
      case 'title': return '标题'
      default: return type?.charAt(0).toUpperCase() + type?.slice(1) || '未知'
    }
  }

  const hasLlmVerifiedUrl = foundMetadataMatchesCitation || reference.authoritative_urls?.some(urlObj => urlObj.type === 'llm_verified')

  const matchedDatabase = hasLlmVerifiedUrl
    ? 'Web 检索'
    : reference.matched_database || (
      reference.status === 'verified' && reference.cited_url && !reference.authoritative_urls?.length
        ? '网页'
        : null
    )

  const displayUrls = hasLlmVerifiedUrl
    ? (reference.authoritative_urls || []).filter(urlObj => urlObj.type === 'llm_verified').concat(
      foundMetadataMatchesCitation && !(reference.authoritative_urls || []).some(urlObj => urlObj.type === 'llm_verified')
        ? [{ type: 'llm_verified', url: assessment.link }]
        : []
    )
    : reference.authoritative_urls?.length
      ? reference.authoritative_urls
    : reference.status === 'verified' && reference.cited_url
      ? [{ type: 'verified_url', url: reference.cited_url }]
      : []

  // Pick the most authoritative URL for "数据库显示" diff rows so users can
  // click through and verify the source actually says what we claim it does.
  // Priority follows source authority: DOI > arxiv > publisher landing pages
  // > verified-via-cited-URL > whatever else we have. Returns null if the
  // reference is unverified / hallucinated (no source to attribute to).
  const primarySourceUrl = (() => {
    if (!displayUrls?.length) return null
    const byType = (t) => displayUrls.find(u => u.type === t)?.url
    return (
      byType('doi') ||
      byType('arxiv') ||
      byType('semantic_scholar') ||
      byType('openalex') ||
      byType('openreview') ||
      byType('verified_url') ||
      displayUrls[0]?.url ||
      null
    )
  })()

  const recheckWarnings = (reference.errors || [])
    .filter(issue => issue.warning_type && !issue.error_type)
    .map(issue => ({
      ...issue,
      error_type: issue.warning_type,
      error_details: issue.warning_details || '',
    }))
  const displayWarnings = foundMetadataMatchesCitation ? [] : (recheckWarnings.length > 0 ? recheckWarnings : (reference.warnings || []))
  const displayErrors = (reference.errors || [])
    .filter(issue => issue.error_type && issue.error_type !== 'unverified')
    .filter(() => !foundMetadataMatchesCitation)

  // Cited/source-says micro-row: caption-upper label, mono value, hanging
  // under the parent message. Reused by warnings and errors. Optional
  // sourceUrl tail-appends a small ↗ link so the user can verify the
  // source actually says what we claim — passed only for "数据库显示"
  // rows, never for "你的引用" rows.
  const renderDiffRow = (label, value, sourceUrl = null) => (
    <div className="flex" style={{ gap: 'var(--space-sm)', marginTop: 'var(--space-xxs)' }}>
      <span
        className="editorial-caption-upper flex-shrink-0"
        style={{ color: 'var(--color-muted)', width: '96px', paddingTop: '2px' }}
      >
        {label}
      </span>
      <span className="mono flex-1 min-w-0" style={{ color: 'var(--color-ink)', fontSize: 'var(--type-body-sm)' }}>
        <CollapsibleText text={value} />
        {sourceUrl && (
          <a
            href={sourceUrl}
            target="_blank"
            rel="noopener noreferrer"
            onClick={handleExternalClick(sourceUrl)}
            title="查看权威源数据"
            aria-label="查看权威源数据"
            style={{
              marginLeft: 'var(--space-xs)',
              color: 'var(--color-muted)',
              textDecoration: 'none',
              fontSize: 'var(--type-caption)',
              display: 'inline-block',
              verticalAlign: 'baseline',
              transition: 'color 0.15s ease',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-primary)' }}
            onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-muted)' }}
          >
            ↗
          </a>
        )}
      </span>
    </div>
  )

  const showVerificationSection = (
    !!matchedDatabase ||
    displayUrls.length > 0 ||
    displayErrors.length > 0 ||
    displayWarnings.length > 0 ||
    reference.status === 'unverified' ||
    reference.hallucination_assessment?.verdict === 'LIKELY' ||
    !!reference.hallucination_check_pending ||
    (reference.suggestions?.length ?? 0) > 0
  )

  return (
    <article
      style={{
        position: 'relative',
        backgroundColor: 'var(--color-surface-card)',
        border: '1px solid var(--color-hairline)',
        borderLeft: `4px solid ${statusToken.color}`,
        borderRadius: 'var(--radius-lg)',
        marginBottom: 'var(--space-base)',
        overflow: 'hidden',
        contentVisibility: 'auto',
        containIntrinsicSize: 'auto 160px',
      }}
    >
      <div
        className="flex items-start"
        style={{ padding: 'var(--space-lg)', gap: 'var(--space-base)' }}
      >
        {/* Reference number — small mono digit, right-aligned 48px column */}
        <div
          className="flex-shrink-0 mono"
          style={{
            width: '48px',
            color: 'var(--color-muted)',
            fontSize: 'var(--type-body-sm)',
            textAlign: 'right',
            paddingTop: '4px',
            letterSpacing: '0',
          }}
        >
          #{(numberToShow ?? 0) + 1}
        </div>

        {/* Body column */}
        <div className="flex-1 min-w-0">
          {/* Title + export */}
          <div className="flex items-start" style={{ gap: 'var(--space-sm)' }}>
            <h3
              className="editorial-display-sm flex-1 min-w-0"
              style={{ color: 'var(--color-ink)', margin: 0, wordBreak: 'break-word' }}
            >
              {reference.title || reference.cited_url || '未知标题'}
            </h3>

            {/* Export button */}
            <div className="relative flex-shrink-0" ref={exportMenuRef}>
              <button
                onClick={() => setShowExportMenu(!showExportMenu)}
                className="cursor-pointer transition-colors"
                style={{
                  background: 'transparent',
                  border: 'none',
                  padding: 'var(--space-xxs)',
                  borderRadius: 'var(--radius-sm)',
                  color: 'var(--color-muted)',
                  display: 'inline-flex',
                }}
                onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-ink)' }}
                onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-muted)' }}
                title="复制更正后的引用"
                aria-label="导出引用"
              >
                <svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.75">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                </svg>
              </button>

              {/* Export dropdown menu */}
              {showExportMenu && (
                <div
                  className="absolute right-0 z-50"
                  style={{
                    top: 'calc(100% + var(--space-xxs))',
                    minWidth: '160px',
                    padding: 'var(--space-xxs) 0',
                    backgroundColor: 'var(--color-surface-card)',
                    border: '1px solid var(--color-hairline)',
                    borderRadius: 'var(--radius-md)',
                    boxShadow: '0 4px 12px rgba(0, 0, 0, 0.08)',
                  }}
                >
                  {[
                    { fmt: 'markdown', label: '导出为 Markdown' },
                    { fmt: 'plaintext', label: '导出为 Plain Text' },
                    { fmt: 'bibtex', label: '导出为 BibTeX' },
                  ].map(({ fmt, label }) => (
                    <button
                      key={fmt}
                      onClick={() => handleExport(fmt)}
                      className="w-full text-left cursor-pointer transition-colors"
                      style={{
                        padding: 'var(--space-xs) var(--space-sm)',
                        fontSize: 'var(--type-body-sm)',
                        color: 'var(--color-body)',
                        background: 'transparent',
                        border: 'none',
                      }}
                      onMouseEnter={(e) => { e.currentTarget.style.backgroundColor = 'var(--color-hairline-soft)' }}
                      onMouseLeave={(e) => { e.currentTarget.style.backgroundColor = 'transparent' }}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Authors — body color, ` · ` separator */}
          {reference.authors?.length > 0 && (
            <div
              style={{
                color: 'var(--color-body)',
                fontSize: 'var(--type-body)',
                marginTop: 'var(--space-xs)',
                wordBreak: 'break-word',
              }}
            >
              {formatAuthors(reference.authors).replace(/,\s+/g, ' · ')}
            </div>
          )}

          {/* Venue · Year — single line, muted, year in mono */}
          {((reference.venue && reference.venue !== 0 && reference.venue !== '0') ||
            (reference.year && reference.year !== 0 && reference.year !== '0')) && (
            <div
              style={{
                color: 'var(--color-muted)',
                fontSize: 'var(--type-body-sm)',
                marginTop: 'var(--space-xxs)',
              }}
            >
              {reference.venue && reference.venue !== 0 && reference.venue !== '0' && (
                <span>{reference.venue}</span>
              )}
              {reference.venue && reference.venue !== 0 && reference.venue !== '0' &&
                reference.year && reference.year !== 0 && reference.year !== '0' && (
                <span> · </span>
              )}
              {reference.year && reference.year !== 0 && reference.year !== '0' && (
                <span className="mono">{reference.year}</span>
              )}
            </div>
          )}

          {/* Cited URL — mono, body color, hairline underline on hover */}
          {reference.cited_url && (
            <div style={{ marginTop: 'var(--space-xs)' }}>
              <a
                href={reference.cited_url}
                target="_blank"
                rel="noopener noreferrer"
                onClick={handleExternalClick(reference.cited_url)}
                className="mono mobile-break-url"
                style={{
                  color: 'var(--color-body)',
                  fontSize: 'var(--type-body-sm)',
                  textDecoration: 'none',
                  borderBottom: '1px solid transparent',
                  transition: 'border-color 0.15s ease, color 0.15s ease',
                  wordBreak: 'break-all',
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.borderBottomColor = 'var(--color-hairline-strong)'
                  e.currentTarget.style.color = 'var(--color-ink)'
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.borderBottomColor = 'transparent'
                  e.currentTarget.style.color = 'var(--color-body)'
                }}
              >
                {reference.cited_url}
              </a>
            </div>
          )}

          {/* Verification section */}
          {showVerificationSection && (
            <>
              <div
                className="flex items-center"
                style={{
                  gap: 'var(--space-sm)',
                  marginTop: 'var(--space-lg)',
                  marginBottom: 'var(--space-sm)',
                }}
              >
                <span className="editorial-caption-upper" style={{ color: 'var(--color-muted)' }}>
                  核查结果
                </span>
                <div
                  className="flex-1"
                  style={{ borderTop: '1px solid var(--color-hairline)' }}
                />
              </div>

              {/* Headline status badge + matched DB */}
              {(status === 'verified' || status === 'warning' || status === 'error' ||
                status === 'suggestion' || status === 'unverified' || status === 'unchecked' ||
                status === 'hallucination' || matchedDatabase) && (
                <div className="flex items-center flex-wrap" style={{ gap: 'var(--space-xs)' }}>
                  {(status === 'verified' || status === 'warning' || status === 'error' ||
                    status === 'suggestion' || status === 'unverified' || status === 'unchecked' ||
                    status === 'hallucination') && (
                    <span className={`status-badge status-badge--${statusToken.badge}`}>
                      <span aria-hidden="true">{statusToken.glyph}</span>
                      <span>{statusToken.label}</span>
                    </span>
                  )}
                  {matchedDatabase && (
                    <span style={{ color: 'var(--color-muted)', fontSize: 'var(--type-body-sm)' }}>
                      · {matchedDatabase}
                    </span>
                  )}
                </div>
              )}

              {/* Checking / pending — subtle spinner row */}
              {(status === 'checking' || status === 'pending') && (
                <div
                  className="flex items-center"
                  style={{
                    gap: 'var(--space-xs)',
                    marginTop: 'var(--space-xs)',
                    color: 'var(--color-muted)',
                    fontSize: 'var(--type-body-sm)',
                  }}
                >
                  {renderPendingSpinner(status === 'checking' ? '核查中...' : '已排队')}
                  <span>{status === 'checking' ? '核查中…' : '已排队等待核查'}</span>
                </div>
              )}

              {/* Authoritative URLs - deduplicate arxiv URLs (prefer abs over pdf) */}
              {(() => {
                const urls = displayUrls
                const seenTypes = new Set()
                const filteredUrls = urls.filter(urlObj => {
                  if (urlObj.type === 'arxiv') {
                    if (seenTypes.has('arxiv')) return false
                    const hasAbsUrl = urls.some(u => u.type === 'arxiv' && u.url?.includes('/abs/'))
                    if (hasAbsUrl && urlObj.url?.includes('/pdf/')) return false
                    seenTypes.add('arxiv')
                    return true
                  }
                  return true
                })

                if (filteredUrls.length === 0) return null

                return (
                  <div style={{ marginTop: 'var(--space-sm)', display: 'flex', flexDirection: 'column', gap: 'var(--space-xxs)' }}>
                    {filteredUrls.map((urlObj, i) => (
                      <div key={i} className="flex" style={{ gap: 'var(--space-sm)', minWidth: 0 }}>
                        <span
                          className="editorial-caption-upper flex-shrink-0"
                          style={{ color: 'var(--color-muted)', width: '96px', paddingTop: '2px' }}
                        >
                          {formatUrlType(urlObj.type)}
                        </span>
                        <a
                          href={urlObj.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          onClick={handleExternalClick(urlObj.url)}
                          className="mono"
                          style={{
                            color: 'var(--color-body)',
                            fontSize: 'var(--type-body-sm)',
                            textDecoration: 'none',
                            borderBottom: '1px solid transparent',
                            transition: 'border-color 0.15s ease, color 0.15s ease',
                            overflowWrap: 'anywhere',
                            wordBreak: 'break-all',
                            minWidth: 0,
                            flex: '1 1 auto',
                          }}
                          onMouseEnter={(e) => {
                            e.currentTarget.style.borderBottomColor = 'var(--color-hairline-strong)'
                            e.currentTarget.style.color = 'var(--color-ink)'
                          }}
                          onMouseLeave={(e) => {
                            e.currentTarget.style.borderBottomColor = 'transparent'
                            e.currentTarget.style.color = 'var(--color-body)'
                          }}
                        >
                          {urlObj.url}
                        </a>
                      </div>
                    ))}
                  </div>
                )
              })()}

              {/* Unverified subreason */}
              {reference.status === 'unverified' && (
                <div
                  style={{
                    marginTop: 'var(--space-sm)',
                    color: 'var(--color-body)',
                    fontSize: 'var(--type-body-sm)',
                    wordBreak: 'break-word',
                  }}
                >
                  <div>无法核实：{reference.title || '未知'}</div>
                  {reference.errors?.find(e => e.error_type === 'unverified') && (
                    <div style={{ marginTop: 'var(--space-xxs)', color: 'var(--color-muted)' }}>
                      详细原因：{renderTextWithLinks(reference.errors.find(e => e.error_type === 'unverified')?.error_details || '所有核查器均未找到该论文')}
                    </div>
                  )}
                </div>
              )}

              {/* Hallucination assessment — prominent rose callout */}
              {reference.hallucination_assessment?.verdict === 'LIKELY' && !foundMetadataMatchesCitation && (
                <div
                  style={{
                    marginTop: 'var(--space-sm)',
                    padding: 'var(--space-sm) var(--space-base)',
                    backgroundColor: 'var(--color-status-error-bg)',
                    color: 'var(--color-status-error)',
                    borderRadius: 'var(--radius-md)',
                  }}
                >
                  <div className="flex items-start" style={{ gap: 'var(--space-xs)' }}>
                    <span aria-hidden="true" style={{ fontSize: '16px', lineHeight: '20px', flexShrink: 0 }}>🚩</span>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div className="editorial-caption-upper">高度疑似编造</div>
                      {reference.hallucination_assessment.explanation && (
                        <div style={{ marginTop: 'var(--space-xxs)', fontSize: 'var(--type-body-sm)', color: 'var(--color-status-error)' }}>
                          {reference.hallucination_assessment.explanation}
                        </div>
                      )}
                      {reference.hallucination_assessment.link && (
                        <div style={{ marginTop: 'var(--space-xxs)' }}>
                          <a
                            href={reference.hallucination_assessment.link}
                            target="_blank"
                            rel="noopener noreferrer"
                            onClick={handleExternalClick(reference.hallucination_assessment.link)}
                            className="mono"
                            style={{
                              color: 'var(--color-status-error)',
                              fontSize: 'var(--type-body-sm)',
                              textDecoration: 'underline',
                              textUnderlineOffset: '3px',
                              wordBreak: 'break-all',
                            }}
                          >
                            {reference.hallucination_assessment.link}
                          </a>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {/* Hallucination check pending */}
              {!reference.hallucination_assessment && (
                reference.hallucination_check_pending ||
                (status === 'checking' && reference.errors?.some(e => e.error_type === 'unverified'))
              ) && (
                <div
                  className="flex items-center"
                  style={{
                    gap: 'var(--space-xs)',
                    marginTop: 'var(--space-xs)',
                    color: 'var(--color-muted)',
                    fontSize: 'var(--type-body-sm)',
                  }}
                >
                  {renderPendingSpinner('等待编造检测')}
                  <span>
                    {reference.hallucination_check_pending
                      ? '正在进行深度核查…'
                      : '等待深度核查…'}
                  </span>
                </div>
              )}

              {/* Warnings */}
              {displayWarnings.map((warning, i) => {
                const parsedDetails = parseErrorDetails(warning.error_details)
                const hasParsedCitedActual = parsedDetails?.cited || parsedDetails?.actual

                const extractVersionAnnotation = (type) => {
                  if (!type) return null
                  const match = type.match(/\(v\d+\s+vs\s+v\d+\s+update\)/i)
                  return match ? match[0] : null
                }

                const versionAnnotation = extractVersionAnnotation(warning.error_type)

                const baseText = (hasParsedCitedActual && typeof parsedDetails?.prefix === 'string')
                  ? parsedDetails.prefix.replace(/:$/, '')
                  : (warning.error_details || `${formatWarningType(warning.error_type)}不一致`)

                const warningText = versionAnnotation && baseText && !baseText.includes(versionAnnotation)
                  ? `${baseText} ${versionAnnotation}`
                  : (baseText || '')

                return (
                  <div
                    key={`warning-${i}`}
                    style={{ marginTop: 'var(--space-sm)', wordBreak: 'break-word' }}
                  >
                    <div className="flex items-start" style={{ gap: 'var(--space-xs)' }}>
                      {renderInlineGlyph('var(--color-status-warning)', '⚠')}
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div className="flex items-baseline flex-wrap" style={{ gap: 'var(--space-xs)' }}>
                          <span className="editorial-caption-upper" style={{ color: 'var(--color-status-warning)' }}>
                            警告
                          </span>
                          <span style={{ color: 'var(--color-body)', fontSize: 'var(--type-body)' }}>{warningText}</span>
                        </div>
                        {(parsedDetails?.cited || warning.cited_value) && renderDiffRow('你的引用', parsedDetails?.cited || warning.cited_value)}
                        {(parsedDetails?.actual || warning.actual_value) && renderDiffRow('数据库显示', parsedDetails?.actual || warning.actual_value, primarySourceUrl)}
                      </div>
                    </div>
                  </div>
                )
              })}

              {/* Errors (non-unverified) */}
              {displayErrors.map((error, i) => {
                const parsedDetails = parseErrorDetails(error.error_details)
                const hasParsedCitedActual = parsedDetails?.cited || parsedDetails?.actual

                const extractVersionAnnotation = (type) => {
                  if (!type) return null
                  const match = type.match(/\(v\d+\s+vs\s+v\d+\s+update\)/i)
                  return match ? match[0] : null
                }

                const versionAnnotation = extractVersionAnnotation(error.error_type)

                const baseText = (hasParsedCitedActual && typeof parsedDetails?.prefix === 'string')
                  ? parsedDetails.prefix
                  : (error.error_details || error.error_type)

                const errorText = versionAnnotation && baseText && !baseText.includes(versionAnnotation)
                  ? `${baseText} ${versionAnnotation}`
                  : (baseText || '')

                return (
                  <div
                    key={`error-${i}`}
                    style={{ marginTop: 'var(--space-sm)', wordBreak: 'break-word' }}
                  >
                    <div className="flex items-start" style={{ gap: 'var(--space-xs)' }}>
                      {renderInlineGlyph('var(--color-status-error)', '✕')}
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div className="flex items-baseline flex-wrap" style={{ gap: 'var(--space-xs)' }}>
                          <span className="editorial-caption-upper" style={{ color: 'var(--color-status-error)' }}>
                            错误
                          </span>
                          <span style={{ color: 'var(--color-body)', fontSize: 'var(--type-body)' }}>
                            {hasParsedCitedActual ? errorText : renderTextWithLinks(errorText)}
                          </span>
                        </div>
                        {(parsedDetails?.cited || error.cited_value) && renderDiffRow('你的引用', parsedDetails?.cited || error.cited_value)}
                        {(parsedDetails?.actual || error.actual_value) && renderDiffRow('数据库显示', parsedDetails?.actual || error.actual_value, primarySourceUrl)}
                      </div>
                    </div>
                  </div>
                )
              })}

              {/* Suggestions (info) */}
              {reference.suggestions?.map((suggestion, i) => (
                <div
                  key={`suggestion-${i}`}
                  style={{ marginTop: 'var(--space-sm)', wordBreak: 'break-word' }}
                >
                  <div className="flex items-start" style={{ gap: 'var(--space-xs)' }}>
                    {renderInlineGlyph('var(--color-status-unknown)', 'ⓘ')}
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div className="flex items-baseline flex-wrap" style={{ gap: 'var(--space-xs)' }}>
                        <span className="editorial-caption-upper" style={{ color: 'var(--color-status-unknown)' }}>
                          建议
                        </span>
                        <span style={{ color: 'var(--color-body)', fontSize: 'var(--type-body)' }}>
                          {renderTextWithLinks(suggestion.suggestion_details || suggestion)}
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </>
          )}
        </div>
      </div>
    </article>
  )
}, (prevProps, nextProps) => {
  // Custom comparator: skip re-render if reference data hasn't changed
  if (prevProps.index !== nextProps.index) return false
  if (prevProps.displayIndex !== nextProps.displayIndex) return false
  if (prevProps.totalRefs !== nextProps.totalRefs) return false
  if (prevProps.isCheckComplete !== nextProps.isCheckComplete) return false
  const prev = prevProps.reference
  const next = nextProps.reference
  if (prev === next) return true
  if (!prev || !next) return false
  return (
    prev.status === next.status &&
    prev.title === next.title &&
    prev.authors === next.authors &&
    prev.year === next.year &&
    prev.venue === next.venue &&
    prev.hallucination_check_pending === next.hallucination_check_pending &&
    prev.hallucination_assessment === next.hallucination_assessment &&
    prev.errors === next.errors &&
    prev.warnings === next.warnings &&
    prev.suggestions === next.suggestions &&
    (prev.matched_database ?? null) === (next.matched_database ?? null) &&
    prev.authoritative_urls === next.authoritative_urls
  )
})

export default ReferenceCard

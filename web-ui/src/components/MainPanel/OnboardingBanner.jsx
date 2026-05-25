import { useEffect, useState } from 'react'
import { useConfigStore } from '../../stores/useConfigStore'
import { useSettingsStore } from '../../stores/useSettingsStore'
import { useAuthStore } from '../../stores/useAuthStore'
import { openExternal, isTauri } from '../../utils/tauriBridge'

/**
 * First-launch hero + setup steps. Editorial restraint: caption-upper label,
 * display headline, numbered steps with hairline rule. No emoji, no gradients.
 *
 * Shown when the user lands cold and is missing config. Dismissed state
 * persists per-browser via localStorage.
 */
const DISMISS_KEY = 'refchecker.onboarding.dismissed.v1'

export default function OnboardingBanner({ onOpenSettings }) {
  const configs = useConfigStore(s => s.configs)
  const settings = useSettingsStore(s => s.settings)
  const multiuser = useAuthStore(s => s.multiuser)
  const [dismissed, setDismissed] = useState(() => {
    try { return localStorage.getItem(DISMISS_KEY) === '1' } catch { return false }
  })

  const fetchSettings = useSettingsStore(s => s.fetchSettings)
  useEffect(() => { fetchSettings?.() }, [fetchSettings])

  if (dismissed) return null

  const hasLlm = Array.isArray(configs) && configs.some(c => c.has_key || c.id)
  const dbPathSet = !!settings?.db_path?.value
  const allDone = hasLlm && (multiuser || dbPathSet)
  if (allDone) return null

  const dismiss = () => {
    try { localStorage.setItem(DISMISS_KEY, '1') } catch {}
    setDismissed(true)
  }

  // Step item — numbered circle, headline, body. Hairline separator above.
  const StepItem = ({ stepLabel, done, title, children, isFirst = false }) => (
    <li
      style={{
        display: 'flex',
        gap: 'var(--space-base)',
        paddingTop: isFirst ? 0 : 'var(--space-base)',
        borderTop: isFirst ? 'none' : '1px solid var(--color-hairline-soft)',
        marginTop: isFirst ? 0 : 'var(--space-base)',
      }}
    >
      <span
        style={{
          flexShrink: 0,
          width: 28,
          height: 28,
          borderRadius: 'var(--radius-pill)',
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontFamily: 'var(--font-mono)',
          fontSize: 'var(--type-caption)',
          fontWeight: 600,
          backgroundColor: done ? 'var(--color-status-verified-bg)' : 'var(--color-surface-strong)',
          color: done ? 'var(--color-status-verified)' : 'var(--color-ink)',
        }}
      >
        {done ? '✓' : stepLabel}
      </span>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div
          style={{
            color: 'var(--color-ink)',
            fontSize: 'var(--type-body-sm)',
            fontWeight: 500,
            marginBottom: 'var(--space-xxs)',
          }}
        >
          {title}
          {done && (
            <span
              className="status-badge status-badge--verified"
              style={{ marginLeft: 'var(--space-xs)' }}
            >
              Configured
            </span>
          )}
        </div>
        <div
          style={{
            color: 'var(--color-body)',
            fontSize: 'var(--type-body-sm)',
            lineHeight: 1.55,
          }}
        >
          {children}
        </div>
      </div>
    </li>
  )

  return (
    <section
      style={{
        backgroundColor: 'var(--color-surface-card)',
        border: '1px solid var(--color-hairline)',
        borderRadius: 'var(--radius-lg)',
        padding: 'var(--space-xl)',
        marginBottom: 'var(--space-base)',
      }}
    >
      <div className="flex items-start justify-between" style={{ gap: 'var(--space-base)', marginBottom: 'var(--space-lg)' }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div
            className="editorial-caption-upper"
            style={{
              color: 'var(--color-primary)',
              marginBottom: 'var(--space-xs)',
            }}
          >
            Refchecker · Setup
          </div>
          <h2
            className="editorial-display-sm"
            style={{
              color: 'var(--color-ink)',
              margin: 0,
              marginBottom: 'var(--space-xs)',
            }}
          >
            Welcome to RefChecker
          </h2>
          <p
            style={{
              color: 'var(--color-body)',
              fontSize: 'var(--type-body-sm)',
              margin: 0,
              maxWidth: '60ch',
            }}
          >
            {multiuser
              ? 'Adding an LLM API key will make bibliography parsing and hallucination checks more accurate. You can paste an ArXiv ID right now and it will still work using public APIs.'
              : 'Two quick things will make verification faster and more accurate. Both are optional — you can paste an ArXiv ID right now and it will work using public APIs.'}
          </p>
        </div>

        <button
          type="button"
          onClick={dismiss}
          className="editorial-caption-upper"
          style={{
            color: 'var(--color-muted)',
            background: 'transparent',
            border: '1px solid var(--color-hairline)',
            borderRadius: 'var(--radius-pill)',
            padding: '6px 12px',
            cursor: 'pointer',
            flexShrink: 0,
          }}
          title="Hide this banner (re-show by clearing site data)"
        >
          Dismiss
        </button>
      </div>

      <ol style={{ listStyle: 'none', padding: 0, margin: 0 }}>
        <StepItem
          stepLabel="1"
          done={hasLlm}
          title="Add an LLM API key"
          isFirst
        >
          Needed for accurate bibliography parsing and the hallucination check.
          {multiuser
            ? ' OpenAI, Anthropic, Google, or Azure are supported. '
            : ' OpenAI, Anthropic, Google, Azure, or a local vLLM server are supported. '}
          Open{' '}
          <button
            type="button"
            onClick={() => onOpenSettings?.('LLM')}
            style={{
              color: 'var(--color-primary)',
              background: 'none',
              border: 'none',
              padding: 0,
              cursor: 'pointer',
              textDecoration: 'underline',
              textUnderlineOffset: '3px',
              font: 'inherit',
            }}
          >
            Settings → LLM
          </button>{' '}
          to paste your key — click <strong style={{ color: 'var(--color-ink)' }}>Test connection</strong> first, then Save.
        </StepItem>

        {!multiuser && (
          <StepItem
            stepLabel="2"
            done={dbPathSet}
            title="Download the offline database pack (optional)"
          >
            Speeds up verification 5–10× and lets you check papers without an internet round-trip.
            Open{' '}
            <button
              type="button"
              onClick={() => onOpenSettings?.('General')}
              style={{
                color: 'var(--color-primary)',
                background: 'none',
                border: 'none',
                padding: 0,
                cursor: 'pointer',
                textDecoration: 'underline',
                textUnderlineOffset: '3px',
                font: 'inherit',
              }}
            >
              Settings → General
            </button>
            , click <strong style={{ color: 'var(--color-ink)' }}>Use default</strong> next to <em>Local Database Directory</em>, then{' '}
            <strong style={{ color: 'var(--color-ink)' }}>Build local databases</strong>.
          </StepItem>
        )}

        <StepItem
          stepLabel="ⓘ"
          done={false}
          title="Bonus: Semantic Scholar API key"
        >
          Cuts verification time from 5–10s to 1–2s per reference. Free key at{' '}
          <button
            type="button"
            onClick={() => openExternal('https://www.semanticscholar.org/product/api')}
            style={{
              color: 'var(--color-primary)',
              background: 'none',
              border: 'none',
              padding: 0,
              cursor: 'pointer',
              textDecoration: 'underline',
              textUnderlineOffset: '3px',
              font: 'inherit',
            }}
          >
            semanticscholar.org/product/api
          </button>
          {' '}— paste it into{' '}
          <button
            type="button"
            onClick={() => onOpenSettings?.('API Keys')}
            style={{
              color: 'var(--color-primary)',
              background: 'none',
              border: 'none',
              padding: 0,
              cursor: 'pointer',
              textDecoration: 'underline',
              textUnderlineOffset: '3px',
              font: 'inherit',
            }}
          >
            Settings → API Keys
          </button>
          .
        </StepItem>
      </ol>

      {isTauri() && (
        <p
          className="mono"
          style={{
            color: 'var(--color-muted)',
            fontSize: 'var(--type-caption)',
            marginTop: 'var(--space-base)',
            marginBottom: 0,
            paddingTop: 'var(--space-sm)',
            borderTop: '1px solid var(--color-hairline-soft)',
          }}
        >
          Keys live in the encrypted local DB, never on a server. Updates are checked on every launch.
        </p>
      )}
    </section>
  )
}

import { useEffect, useState } from 'react'
import { useConfigStore } from '../../stores/useConfigStore'
import { useSettingsStore } from '../../stores/useSettingsStore'
import { useAuthStore } from '../../stores/useAuthStore'
import { useKeyStore } from '../../stores/useKeyStore'
import { getSemanticScholarKeyStatus } from '../../utils/api'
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
  const settings = useSettingsStore(s => s.settings)
  const multiuser = useAuthStore(s => s.multiuser)
  const hasKey = useKeyStore(s => s.hasKey)
  const [dismissed, setDismissed] = useState(() => {
    try { return localStorage.getItem(DISMISS_KEY) === '1' } catch { return false }
  })
  // Server-side SS key state — covers both the database setting AND the
  // SEMANTIC_SCHOLAR_API_KEY env var loaded from .env. Without this, users
  // who configured the key through the documented .env path would never
  // see the 已配置 badge light up.
  const [ssServerHasKey, setSsServerHasKey] = useState(false)

  const fetchSettings = useSettingsStore(s => s.fetchSettings)
  useEffect(() => { fetchSettings?.() }, [fetchSettings])

  useEffect(() => {
    let cancelled = false
    getSemanticScholarKeyStatus()
      .then(res => { if (!cancelled) setSsServerHasKey(!!res?.data?.has_key) })
      .catch(() => { /* not signed in / offline — best-effort only */ })
    return () => { cancelled = true }
  }, [])

  if (dismissed) return null

  const dbPathSet = !!settings?.db_path?.value
  const ssKeySet = (hasKey?.('semantic_scholar') ?? false) || ssServerHasKey
  // Both onboarding steps are optional. Auto-dismiss once the user has
  // engaged with at least one (so we stop nagging power users who set
  // up SS but not the DB pack, or vice versa). Multi-user web installs
  // don't see the DB step at all, so we auto-dismiss for them once the
  // SS key is set (or they can click 关闭 to dismiss manually).
  const allDone = (dbPathSet && ssKeySet) || (multiuser && ssKeySet)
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
              已配置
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
            RefChecker · 初始设置
          </div>
          <h2
            className="editorial-display-sm"
            style={{
              color: 'var(--color-ink)',
              margin: 0,
              marginBottom: 'var(--space-xs)',
            }}
          >
            欢迎使用 RefChecker
          </h2>
          <p
            style={{
              color: 'var(--color-body)',
              fontSize: 'var(--type-body-sm)',
              margin: 0,
              maxWidth: '60ch',
            }}
          >
            拖入 .bib、粘贴文本，或直接粘贴 arXiv ID 即可核查。所有核查走真实学术数据库，不调用任何 LLM。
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
          title="隐藏此提示（清除站点数据后可重新显示）"
        >
          关闭
        </button>
      </div>

      <ol style={{ listStyle: 'none', padding: 0, margin: 0 }}>
        {!multiuser && (
          <StepItem
            stepLabel="1"
            done={dbPathSet}
            isFirst
            title="下载离线数据库包（可选） · Download the offline database pack"
          >
            可将核查速度提升 5–10 倍。覆盖库内的论文优先走本地核查，未覆盖的仍需联网或显示「无法核实」。
            请打开{' '}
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
              设置 → 通用
            </button>
            ，在 <em>本地数据库目录</em> 旁点击 <strong style={{ color: 'var(--color-ink)' }}>使用默认值</strong>，再点击{' '}
            <strong style={{ color: 'var(--color-ink)' }}>构建本地数据库</strong>。
          </StepItem>
        )}

        <StepItem
          stepLabel={multiuser ? '1' : '2'}
          done={ssKeySet}
          isFirst={multiuser}
          title="Semantic Scholar API 密钥（可选）"
        >
          可将每条引用的核查时间从 5–10 秒缩短到 1–2 秒。可在{' '}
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
          {' '}申请免费密钥——然后粘贴到{' '}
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
            设置 → API 密钥
          </button>
          。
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
          密钥保存在本地加密数据库中，不会上传到服务器。每次启动时都会检查更新。
        </p>
      )}
    </section>
  )
}

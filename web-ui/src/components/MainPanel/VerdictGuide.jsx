import { useState } from 'react'
import Modal from '../common/Modal'

/**
 * Verdict guide — surfaces the tool's judgement rules so users can see why
 * a reference was marked the way it was. Two layers:
 *
 *   1. Compact card (always visible above StatsSection) — six one-liners.
 *   2. Modal (opened from card) — full rules incl. design philosophy and
 *      the IdentityResolver four-strike adjudication.
 *
 * Editorial restraint: no emoji as primary signal, caption-upper labels,
 * hairline rules, status-badge colour tokens. Card dismissable via
 * localStorage so power users can hide it after they've internalised it.
 */
const DISMISS_KEY = 'refchecker.verdict-guide.dismissed.v1'

/**
 * @typedef {Object} VerdictRow
 * @property {string} key
 * @property {string} label              中文显示名
 * @property {string} latin              英文/拉丁名（caption-upper 显示）
 * @property {'verified'|'warning'|'error'|'unknown'} tone  对应 status-badge--{tone}
 * @property {string} summary            一句话定义（卡片用）
 * @property {string} trigger            触发条件（Modal 用）
 * @property {string} action             用户该怎么做（Modal 用）
 */

/** @type {VerdictRow[]} */
const VERDICT_ROWS = [
  {
    key: 'verified',
    label: '已核实',
    latin: 'verified',
    tone: 'verified',
    summary: '多源至少一个找到论文，标题与第一作者均对得上。',
    trigger: '至少一个数据库返回的候选通过 IdentityResolver 的四条硬拒规则，且无身份级错误。',
    action: '可以放心引用。字段级差异（年份/venue 等）已自动降级为信息提示，不影响判定。',
  },
  {
    key: 'suggestion',
    label: '建议',
    latin: 'suggestion',
    tone: 'unknown',
    summary: '论文存在且字段都对，只是有可优化的引用格式提示。',
    trigger: '没有 error / warning，但 suggestions 列表非空（例如建议补全 DOI、统一作者全名）。',
    action: '看一眼提示，可改可不改 —— 引用本身没问题。',
  },
  {
    key: 'warning',
    label: '仅有警告',
    latin: 'warning',
    tone: 'warning',
    summary: '论文存在，但有可疑迹象（例如多个 venue 矛盾、旧版本数据）。',
    trigger: 'warnings 列表非空，且没有更严重的 error。',
    action: '快速核对原文，多数情况是数据库间的小差异。',
  },
  {
    key: 'error',
    label: '存在错误',
    latin: 'error',
    tone: 'error',
    summary: '找到了论文，但匹配上的可能不是你引用的那一篇。',
    trigger: '出现身份级错误：标题不匹配 / 第一作者不匹配 / 无任何匹配作者 ——这些不会被降级。',
    action: '认真核对。要么你的引用有错，要么数据库返回了同名异篇 —— 都需要人工裁决。',
  },
  {
    key: 'unverified',
    label: '无法核实',
    latin: 'unverifiable',
    tone: 'unknown',
    summary: '所有数据库都没回应或都没匹配，但不能就此断定是假。',
    trigger: '8 个源全跑完，没有任何一个返回可接受的候选；也没有足够证据判定为伪造。',
    action: '诚实地说"查不到"。请人工到 Google Scholar / 知网 等其他渠道复核。',
  },
  {
    key: 'hallucination',
    label: '疑似伪造',
    latin: 'hallucinated',
    tone: 'error',
    summary: '多源都查不到，且证据指向 AI 编造（标题完全对不上 / 作者完全对不上）。',
    trigger: '后端高置信判定 + IdentityResolver 所有候选都被四条硬拒规则拒掉。',
    action: '⚠️ 重点警惕。极有可能是 AI 编的引用，删掉或换一篇真实文献。',
  },
]

const HARD_REJECT_RULES = [
  {
    title: '标题相似度低于阈值',
    body: '候选论文的标题与引用标题的相似度（编辑距离 + token 重叠）低于阈值，直接拒。',
  },
  {
    title: '第一作者不匹配',
    body: '候选论文的第一作者与引用第一作者对不上 —— 即便 venue / year 都对，也拒。',
  },
  {
    title: '包含关系不充分',
    body: '一个标题包含在另一个里但实质内容差异过大（例如长综述包短论文标题），拒。',
  },
  {
    title: '短标题证据不足',
    body: '短标题（<6 词）很容易撞名，要求更多旁证（作者全配 / venue 完全一致）才接受。',
  },
]

const STRONG_ID_RULES = [
  { title: 'DOI 完全匹配', body: '直接通过，不需要走四条硬拒规则。' },
  { title: 'arXiv ID 完全匹配', body: '直接通过，不需要走四条硬拒规则。' },
]

/* ──────────────────────────────────────────────────────────────────── */

function StatusChip({ tone, label, latin }) {
  return (
    <span
      className={`status-badge status-badge--${tone}`}
      style={{ display: 'inline-flex', alignItems: 'baseline', gap: 'var(--space-xxs)' }}
      title={latin}
    >
      <span>{label}</span>
    </span>
  )
}

function CompactRow({ row, onOpen }) {
  return (
    <li
      style={{
        display: 'grid',
        gridTemplateColumns: 'minmax(96px, max-content) 1fr',
        alignItems: 'baseline',
        gap: 'var(--space-base)',
        paddingTop: 'var(--space-xs)',
        paddingBottom: 'var(--space-xs)',
        borderTop: '1px solid var(--color-hairline-soft)',
      }}
    >
      <button
        type="button"
        onClick={onOpen}
        style={{
          background: 'none',
          border: 'none',
          padding: 0,
          cursor: 'pointer',
          textAlign: 'left',
        }}
        title="查看完整判定规则"
      >
        <StatusChip tone={row.tone} label={row.label} latin={row.latin} />
      </button>
      <div
        style={{
          color: 'var(--color-body)',
          fontSize: 'var(--type-body-sm)',
          lineHeight: 1.55,
        }}
      >
        {row.summary}
      </div>
    </li>
  )
}

function FullRulesModalBody() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-lg)' }}>
      {/* §1 立场 */}
      <section>
        <div
          className="editorial-caption-upper"
          style={{ color: 'var(--color-primary)', marginBottom: 'var(--space-xs)' }}
        >
          § 1 · 立场
        </div>
        <p
          style={{
            color: 'var(--color-body)',
            fontSize: 'var(--type-body-sm)',
            lineHeight: 1.6,
            margin: 0,
          }}
        >
          所有判定基于真实学术数据库 —— Semantic Scholar、CrossRef、OpenAlex、DBLP、ACL Anthology、arXiv、OpenReview、GitHub。
          中文论文实验性支持（基于 OpenAlex + CrossRef 中文过滤；未接入 CNKI / 万方 / 维普 / AMiner）。
          <strong style={{ color: 'var(--color-ink)' }}> 全程不调用任何 LLM。</strong>
          因为如果你信得过 LLM，你就不会需要这个工具。
        </p>
      </section>

      {/* §2 六种状态详解 */}
      <section>
        <div
          className="editorial-caption-upper"
          style={{ color: 'var(--color-primary)', marginBottom: 'var(--space-xs)' }}
        >
          § 2 · 六种判定结果
        </div>
        <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          {VERDICT_ROWS.map((row, idx) => (
            <li
              key={row.key}
              style={{
                paddingTop: idx === 0 ? 0 : 'var(--space-base)',
                paddingBottom: 'var(--space-base)',
                borderTop: idx === 0 ? 'none' : '1px solid var(--color-hairline-soft)',
              }}
            >
              <div
                style={{
                  display: 'flex',
                  alignItems: 'baseline',
                  gap: 'var(--space-sm)',
                  marginBottom: 'var(--space-xs)',
                  flexWrap: 'wrap',
                }}
              >
                <StatusChip tone={row.tone} label={row.label} latin={row.latin} />
                <span
                  className="mono"
                  style={{ color: 'var(--color-muted)', fontSize: 'var(--type-caption)' }}
                >
                  {row.latin}
                </span>
              </div>
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'minmax(72px, max-content) 1fr',
                  gap: 'var(--space-xs) var(--space-base)',
                  fontSize: 'var(--type-body-sm)',
                  lineHeight: 1.55,
                }}
              >
                <span style={{ color: 'var(--color-muted)' }}>触发</span>
                <span style={{ color: 'var(--color-body)' }}>{row.trigger}</span>
                <span style={{ color: 'var(--color-muted)' }}>建议</span>
                <span style={{ color: 'var(--color-body)' }}>{row.action}</span>
              </div>
            </li>
          ))}
        </ul>
      </section>

      {/* §3 设计哲学 */}
      <section>
        <div
          className="editorial-caption-upper"
          style={{ color: 'var(--color-primary)', marginBottom: 'var(--space-xs)' }}
        >
          § 3 · 三条设计取舍
        </div>
        <ol
          style={{
            margin: 0,
            paddingLeft: 'var(--space-lg)',
            display: 'flex',
            flexDirection: 'column',
            gap: 'var(--space-sm)',
            color: 'var(--color-body)',
            fontSize: 'var(--type-body-sm)',
            lineHeight: 1.6,
          }}
        >
          <li>
            <strong style={{ color: 'var(--color-ink)' }}>为什么没有 LLM 验证？</strong>{' '}
            用户来这儿就是因为不信 LLM。再让 LLM 来"验证" LLM 给的引用，等于自证清白 —— 没有意义。
          </li>
          <li>
            <strong style={{ color: 'var(--color-ink)' }}>为什么字段差异被降级为提示？</strong>{' '}
            数据库间的年份（preprint vs 正式发表）、venue（arXiv vs ICLR）、作者数量差异是常态。
            这些是 <em>数据库脏数据</em>，不是 <em>用户引用错误</em>。只有标题或第一作者完全对不上才算 error。
          </li>
          <li>
            <strong style={{ color: 'var(--color-ink)' }}>为什么宁可 ❓ 也不假 ✅？</strong>{' '}
            一个被错误标记为"已核实"的伪造引用，比一个诚实标记为"无法核实"的真实引用伤害更大。
            前者会让你失去警惕，后者只是让你多查一下。
          </li>
        </ol>
      </section>

      {/* §4 候选论文裁决细节 */}
      <section>
        <div
          className="editorial-caption-upper"
          style={{ color: 'var(--color-primary)', marginBottom: 'var(--space-xs)' }}
        >
          § 4 · 候选论文裁决（IdentityResolver）
        </div>
        <p
          style={{
            color: 'var(--color-body)',
            fontSize: 'var(--type-body-sm)',
            lineHeight: 1.55,
            marginTop: 0,
            marginBottom: 'var(--space-base)',
          }}
        >
          每个数据库都会返回若干候选论文。逐个跑这套裁决，先匹配的赢。
        </p>

        <div
          style={{
            marginBottom: 'var(--space-base)',
            color: 'var(--color-ink)',
            fontSize: 'var(--type-body-sm)',
            fontWeight: 600,
          }}
        >
          强 ID 短路（命中即接受）
        </div>
        <ul style={{ listStyle: 'none', padding: 0, margin: 0, marginBottom: 'var(--space-lg)' }}>
          {STRONG_ID_RULES.map((rule, idx) => (
            <li
              key={rule.title}
              style={{
                paddingTop: idx === 0 ? 0 : 'var(--space-xs)',
                paddingBottom: 'var(--space-xs)',
                borderTop: idx === 0 ? 'none' : '1px solid var(--color-hairline-soft)',
                color: 'var(--color-body)',
                fontSize: 'var(--type-body-sm)',
                lineHeight: 1.55,
              }}
            >
              <strong style={{ color: 'var(--color-ink)' }}>{rule.title}</strong> · {rule.body}
            </li>
          ))}
        </ul>

        <div
          style={{
            marginBottom: 'var(--space-base)',
            color: 'var(--color-ink)',
            fontSize: 'var(--type-body-sm)',
            fontWeight: 600,
          }}
        >
          四条硬拒规则（任一触发即拒）
        </div>
        <ol
          style={{
            margin: 0,
            paddingLeft: 'var(--space-lg)',
            display: 'flex',
            flexDirection: 'column',
            gap: 'var(--space-sm)',
            color: 'var(--color-body)',
            fontSize: 'var(--type-body-sm)',
            lineHeight: 1.6,
          }}
        >
          {HARD_REJECT_RULES.map(rule => (
            <li key={rule.title}>
              <strong style={{ color: 'var(--color-ink)' }}>{rule.title}</strong> —— {rule.body}
            </li>
          ))}
        </ol>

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
          注：第一作者规则的优先级高于短标题规则 —— 避免靠 venue/year
          把作者完全错的论文"洗白"。
        </p>
      </section>
    </div>
  )
}

/* ──────────────────────────────────────────────────────────────────── */

export default function VerdictGuide() {
  const [dismissed, setDismissed] = useState(() => {
    try { return localStorage.getItem(DISMISS_KEY) === '1' } catch { return false }
  })
  const [modalOpen, setModalOpen] = useState(false)

  const dismiss = () => {
    try { localStorage.setItem(DISMISS_KEY, '1') } catch { /* private mode etc. */ }
    setDismissed(true)
  }

  // Even when dismissed, keep the modal accessible so the floating "评判标准"
  // link (rendered as a thin reopen affordance) still works.
  const reopen = () => {
    try { localStorage.removeItem(DISMISS_KEY) } catch { /* noop */ }
    setDismissed(false)
  }

  if (dismissed) {
    return (
      <>
        <div
          style={{
            display: 'flex',
            justifyContent: 'flex-end',
            marginBottom: 'var(--space-xs)',
          }}
        >
          <button
            type="button"
            onClick={reopen}
            className="editorial-caption-upper"
            style={{
              color: 'var(--color-muted)',
              background: 'transparent',
              border: 'none',
              padding: '4px 8px',
              cursor: 'pointer',
            }}
            title="重新显示判定标准卡片"
          >
            显示判定标准
          </button>
        </div>
      </>
    )
  }

  return (
    <>
      <section
        aria-label="判定标准"
        style={{
          backgroundColor: 'var(--color-surface-card)',
          border: '1px solid var(--color-hairline)',
          borderRadius: 'var(--radius-lg)',
          padding: 'var(--space-xl)',
          marginBottom: 'var(--space-base)',
        }}
      >
        {/* Header */}
        <div
          className="flex items-start justify-between"
          style={{ gap: 'var(--space-base)', marginBottom: 'var(--space-base)' }}
        >
          <div style={{ flex: 1, minWidth: 0 }}>
            <div
              className="editorial-caption-upper"
              style={{
                color: 'var(--color-primary)',
                marginBottom: 'var(--space-xxs)',
              }}
            >
              RefChecker · 判定标准
            </div>
            <h2
              className="editorial-display-sm"
              style={{
                color: 'var(--color-ink)',
                margin: 0,
                marginBottom: 'var(--space-xxs)',
              }}
            >
              结果是怎么判出来的
            </h2>
            <p
              style={{
                color: 'var(--color-body)',
                fontSize: 'var(--type-body-sm)',
                margin: 0,
                maxWidth: '60ch',
                lineHeight: 1.55,
              }}
            >
              所有判定走真实学术数据库，全程不调用 LLM。点击徽章或下方链接查看完整规则。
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
            title="隐藏此卡片（顶部链接可重新显示）"
          >
            关闭
          </button>
        </div>

        {/* Six status one-liners */}
        <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          {VERDICT_ROWS.map(row => (
            <CompactRow
              key={row.key}
              row={row}
              onOpen={() => setModalOpen(true)}
            />
          ))}
        </ul>

        {/* Footer link to full rules */}
        <div
          style={{
            marginTop: 'var(--space-base)',
            paddingTop: 'var(--space-sm)',
            borderTop: '1px solid var(--color-hairline-soft)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 'var(--space-base)',
            flexWrap: 'wrap',
          }}
        >
          <span
            className="mono"
            style={{
              color: 'var(--color-muted)',
              fontSize: 'var(--type-caption)',
            }}
          >
            8 个学术数据库 · 0 个 LLM 调用
          </span>
          <button
            type="button"
            onClick={() => setModalOpen(true)}
            style={{
              color: 'var(--color-primary)',
              background: 'none',
              border: 'none',
              padding: 0,
              cursor: 'pointer',
              textDecoration: 'underline',
              textUnderlineOffset: '3px',
              font: 'inherit',
              fontSize: 'var(--type-body-sm)',
              fontWeight: 500,
            }}
          >
            查看完整判定规则 →
          </button>
        </div>
      </section>

      <Modal
        isOpen={modalOpen}
        onClose={() => setModalOpen(false)}
        title="判定标准 · 完整规则"
        size="xl"
        closeOnBackdropClick
      >
        <FullRulesModalBody />
      </Modal>
    </>
  )
}

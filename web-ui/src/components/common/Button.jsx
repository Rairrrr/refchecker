/**
 * Reusable button component — Cursor-inspired editorial pill.
 *
 * Variants:
 *   primary   — solid Cursor Orange CTA (the single brand voltage)
 *   secondary — white pill with hairline (cards / inline actions)
 *   download  — ink-filled pill (heavy CTA, e.g. "Export")
 *   ghost     — transparent text button
 *   danger    — semantic error pill (destructive actions only)
 */
export default function Button({
  children,
  variant = 'primary',
  size = 'md',
  disabled = false,
  loading = false,
  className = '',
  ...props
}) {
  const baseStyles =
    'inline-flex items-center justify-center font-medium transition-colors ' +
    'focus-visible:outline-2 focus-visible:outline-offset-2 ' +
    'focus-visible:outline-[var(--color-primary)]'

  const variants = {
    primary: {
      backgroundColor: 'var(--color-primary)',
      color: 'var(--color-on-primary)',
      border: '1px solid transparent',
      hoverBg: 'var(--color-primary-active)',
    },
    secondary: {
      backgroundColor: 'var(--color-surface-card)',
      color: 'var(--color-ink)',
      border: '1px solid var(--color-hairline-strong)',
      hoverBg: 'var(--color-hairline-soft)',
    },
    download: {
      backgroundColor: 'var(--color-ink)',
      color: 'var(--color-canvas)',
      border: '1px solid transparent',
      hoverBg: '#3a382f',
    },
    ghost: {
      backgroundColor: 'transparent',
      color: 'var(--color-body)',
      border: '1px solid transparent',
      hoverBg: 'var(--color-hairline-soft)',
    },
    danger: {
      backgroundColor: 'var(--color-status-error)',
      color: 'var(--color-on-primary)',
      border: '1px solid transparent',
      hoverBg: '#a8224a',
    },
  }

  // Cursor-inspired heights: 40px md (8px radius), 44px lg (download), 32px sm.
  const sizes = {
    sm: { padding: '7px 12px', fontSize: '13px', height: '32px', radius: '6px' },
    md: { padding: '10px 18px', fontSize: '14px', height: '40px', radius: '8px' },
    lg: { padding: '12px 20px', fontSize: '14px', height: '44px', radius: '8px' },
  }

  const style = variants[variant] || variants.primary
  const sz = sizes[size] || sizes.md

  return (
    <button
      className={`${baseStyles} ${className}`}
      style={{
        backgroundColor: disabled ? 'var(--color-hairline-soft)' : style.backgroundColor,
        color: disabled ? 'var(--color-muted-soft)' : style.color,
        border: style.border,
        borderRadius: sz.radius,
        padding: sz.padding,
        height: sz.height,
        fontSize: sz.fontSize,
        fontWeight: 500,
        lineHeight: 1,
        cursor: disabled ? 'not-allowed' : 'pointer',
        opacity: disabled ? 0.6 : 1,
      }}
      disabled={disabled || loading}
      onMouseEnter={(e) => {
        if (!disabled) e.currentTarget.style.backgroundColor = style.hoverBg
      }}
      onMouseLeave={(e) => {
        if (!disabled) e.currentTarget.style.backgroundColor = style.backgroundColor
      }}
      {...props}
    >
      {loading && (
        <svg
          className="animate-spin -ml-1 mr-2 h-4 w-4"
          fill="none"
          viewBox="0 0 24 24"
        >
          <circle
            className="opacity-25"
            cx="12"
            cy="12"
            r="10"
            stroke="currentColor"
            strokeWidth="3"
          />
          <path
            className="opacity-75"
            fill="currentColor"
            d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
          />
        </svg>
      )}
      {children}
    </button>
  )
}

import { t } from '@lingui/core/macro'
import { useState } from 'react'

/** A button whose action can't be taken back: the first click asks, a second one does it. While
 * the action runs both are off, so a double click doesn't run it twice. */
export default function ConfirmButton({
  label,
  confirmLabel = label,
  className = 'su-btn ghost',
  title,
  ariaLabel,
  disabled = false,
  onConfirm,
}: {
  label: string
  /** The asking button's label, e.g. "Delete CC9". */
  confirmLabel?: string
  className?: string
  title?: string
  ariaLabel?: string
  disabled?: boolean
  onConfirm: () => Promise<unknown> | void
}) {
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  if (!asking)
    return (
      <button type="button" className={className} title={title} aria-label={ariaLabel} disabled={disabled} onClick={() => setAsking(true)}>
        {label}
      </button>
    )
  return (
    <span className="cf-ask">
      <button
        type="button"
        className={`${className} danger`}
        disabled={busy}
        autoFocus
        onClick={() => {
          setBusy(true)
          void Promise.resolve(onConfirm()).finally(() => {
            setBusy(false)
            setAsking(false)
          })
        }}
      >
        {confirmLabel}
      </button>
      <button type="button" className={className.replace(/\bdanger\b/, '')} disabled={busy} onClick={() => setAsking(false)}>
        {t`Cancel`}
      </button>
    </span>
  )
}

import { t } from '@lingui/core/macro'
import type { ReactNode } from 'react'
import { useUnsaved } from './unsaved'

// The unsaved-changes bar: parked below the viewport, it slides up while a draft differs from what
// is saved, with Discard and Save. `blocked` says why Save can't run yet; `error` is a refused save;
// `notice` is what the save asks to confirm. While it shows, leaving the page asks first, unless
// the draft is `kept` elsewhere and survives leaving.

export default function SaveBar({
  dirty,
  label,
  saving,
  blocked,
  error,
  notice,
  saveLabel = t`Save`,
  kept = false,
  onDiscard,
  onSave,
}: {
  dirty: boolean
  label: string
  saving: boolean
  blocked?: string | null
  error?: string | null
  notice?: ReactNode
  saveLabel?: string
  kept?: boolean
  onDiscard: () => void
  onSave: () => void
}) {
  useUnsaved(dirty && !kept)
  return (
    <div className={`su-savebar${dirty ? ' show' : ''}`} role="status">
      {error && (
        <span className="su-savebar-error" role="alert">
          {error}
        </span>
      )}
      {notice}
      <span>{blocked ? `${label} · ${blocked}` : label}</span>
      <button type="button" className="su-btn ghost" disabled={saving} onClick={onDiscard}>
        {t`Discard`}
      </button>
      <button type="button" className="su-btn primary" disabled={saving || !!blocked} onClick={onSave}>
        {saving ? t`Saving…` : saveLabel}
      </button>
    </div>
  )
}

// The unsaved-changes bar: parked below the viewport, it slides up while a draft differs from what
// is saved, with Discard and Save. `blocked` says why Save can't run yet; `error` is a refused save.

export default function SaveBar({
  dirty,
  label,
  saving,
  blocked,
  error,
  saveLabel = 'Save',
  onDiscard,
  onSave,
}: {
  dirty: boolean
  label: string
  saving: boolean
  blocked?: string | null
  error?: string | null
  saveLabel?: string
  onDiscard: () => void
  onSave: () => void
}) {
  return (
    <div className={`su-savebar${dirty ? ' show' : ''}`} role="status">
      {error && (
        <span className="su-savebar-error" role="alert">
          {error}
        </span>
      )}
      <span>{blocked ? `${label} · ${blocked}` : label}</span>
      <button type="button" className="su-btn ghost" disabled={saving} onClick={onDiscard}>
        Discard
      </button>
      <button type="button" className="su-btn primary" disabled={saving || !!blocked} onClick={onSave}>
        {saving ? 'Saving…' : saveLabel}
      </button>
    </div>
  )
}

import { t } from '@lingui/core/macro'
// Asked before the app moves away from a page with unsaved changes (unsaved.ts), and before a
// dialog with unsaved changes closes (closeGuard.tsx).

export default function LeaveDialog({
  text = t`This page has changes that are not saved. Leaving discards them.`,
  leaveLabel = t`Discard and leave`,
  onStay,
  onLeave,
}: {
  text?: string
  leaveLabel?: string
  onStay: () => void
  onLeave: () => void
}) {
  return (
    <div className="il-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onStay()}>
      <div
        className="il-dialog lv-dialog"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="lv-title"
        onKeyDown={(e) => {
          e.stopPropagation()
          if (e.key === 'Escape') onStay()
        }}
      >
        <header className="il-head">
          <div>
            <h3 id="lv-title">{t`Unsaved changes`}</h3>
            <div className="ink-3 il-sub">{text}</div>
          </div>
        </header>
        <footer className="il-foot">
          <span className="su-hint" />
          {/* Stay is the safe choice, so it takes the focus. */}
          <button type="button" className="su-btn primary" autoFocus onClick={onStay}>
            {t`Stay`}
          </button>
          <button type="button" className="su-btn ghost" onClick={onLeave}>
            {leaveLabel}
          </button>
        </footer>
      </div>
    </div>
  )
}

// Asked before the app moves away from a page with unsaved changes (unsaved.ts).

export default function LeaveDialog({ onStay, onLeave }: { onStay: () => void; onLeave: () => void }) {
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
            <h3 id="lv-title">Unsaved changes</h3>
            <div className="ink-3 il-sub">This page has changes that are not saved. Leaving discards them.</div>
          </div>
        </header>
        <footer className="il-foot">
          <span className="su-hint" />
          {/* Stay is the safe choice, so it takes the focus. */}
          <button type="button" className="su-btn primary" autoFocus onClick={onStay}>
            Stay
          </button>
          <button type="button" className="su-btn ghost" onClick={onLeave}>
            Discard and leave
          </button>
        </footer>
      </div>
    </div>
  )
}

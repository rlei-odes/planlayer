import { plural, t } from '@lingui/core/macro'
import { useState } from 'react'
import type { ListSummary } from './api'
import { useCloseGuard } from './closeGuard'

// Item lists as an Excel workbook (ADR 0017): an overview sheet, then one sheet per list. The
// user's own lists, or every list they can see; others' private lists are never included. Opened
// only when there are lists, so the chosen scope always has one.

type Scope = 'mine' | 'visible'

export default function ItemListExport({ lists, onClose }: { lists: ListSummary[]; onClose: () => void }) {
  const mine = lists.filter((l) => l.mine).length
  const [scope, setScope] = useState<Scope>(mine > 0 ? 'mine' : 'visible')
  const count = scope === 'mine' ? mine : lists.length
  const choices: [Scope, string, string, number][] = [
    ['mine', t`Mine`, t`The lists you own.`, mine],
    ['visible', t`Visible to me`, t`Every list on this page, yours and those shared with you.`, lists.length],
  ]

  // Nothing typed here is lost on closing: Escape and focus only (closeGuard.tsx).
  const { keyDown, dialogRef } = useCloseGuard(false, onClose)

  return (
    <div className="il-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        className="il-dialog il-export"
        role="dialog"
        aria-modal="true"
        aria-labelledby="il-export-title"
        ref={dialogRef}
        tabIndex={-1}
        onKeyDown={keyDown}
      >
        <header className="il-head">
          <div>
            <div className="su-eyebrow">{t`Item lists`}</div>
            <h3 id="il-export-title">{t`Export to Excel`}</h3>
            <div className="ink-3 il-sub">{t`An overview sheet, then one sheet per list with its items and subtotals.`}</div>
          </div>
          <button type="button" className="su-icon" aria-label={t`Close`} title={t`Close (Esc)`} onClick={onClose}>
            ×
          </button>
        </header>
        <div className="il-body il-export-body" role="radiogroup" aria-label={t`Lists to export`}>
          {choices.map(([value, label, text, n]) => (
            <label key={value} className={`il-export-choice${scope === value ? ' on' : ''}${n === 0 ? ' off' : ''}`}>
              <input type="radio" name="il-export-scope" checked={scope === value} disabled={n === 0} onChange={() => setScope(value)} />
              <span>
                <strong>
                  {label} <span className="ink-3">· {n}</span>
                </strong>
                <span className="su-hint">{text}</span>
              </span>
            </label>
          ))}
        </div>
        <footer className="il-foot">
          <span className="su-hint">
            {plural(count, { one: '# list, sorted by cost center and account.', other: '# lists, sorted by cost center and account.' })}
          </span>
          <button type="button" className="su-btn ghost" onClick={onClose}>
            {t`Cancel`}
          </button>
          <a className="su-btn primary" href={`/api/item-lists/export.xlsx?scope=${scope}`} download onClick={onClose}>
            {t`Download`}
          </a>
        </footer>
      </div>
    </div>
  )
}

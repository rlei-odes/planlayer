import { useEffect, useRef, useState } from 'react'
import { api, errorText, type CapexTakenOver as TakenOver } from './api'
import { display } from './amounts'
import ConfirmButton from './ConfirmButton'
import { useLatest } from './latest'

// Investments and large projects of the year before, taken over until those who plan their cost
// center settle them (ADR 0044): realized and obsolete end; kept, one becomes an investment of the
// round, open, with what is left of it for the new year.

type Decision = 'kept' | 'realized' | 'obsolete'
const DECISIONS: { value: Decision; label: string }[] = [
  { value: 'kept', label: 'Keep' },
  { value: 'realized', label: 'Realized' },
  { value: 'obsolete', label: 'Obsolete' },
]

export default function CapexTakenOver({
  version,
  locked,
  onKept,
  onError,
}: {
  version: string
  locked?: boolean
  onKept: () => void
  onError: (text: string | null) => void
}) {
  const [taken, setTaken] = useState<TakenOver | null>(null)
  const [busy, setBusy] = useState(false)
  const latest = useLatest()
  // The page's error banner; a new function each render, so not a reason to load again.
  const report = useRef(onError)
  useEffect(() => {
    report.current = onError
  })

  useEffect(() => {
    latest(api.capexTakenOver(version)).then(setTaken, (e: unknown) => report.current(errorText(e)))
  }, [version, latest])

  if (!taken || taken.items.length === 0) return null

  async function settle(itemId: number, decision: Decision) {
    setBusy(true)
    onError(null)
    try {
      setTaken(await api.capexSettle(version, itemId, decision))
      if (decision === 'kept') onKept()
    } catch (e) {
      onError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="su-card cx-taken">
      <h3>
        Taken over from {taken.source}
        <span className="su-pill">{taken.items.length}</span>
      </h3>
      <table className="tbl cx-taken-tbl">
        <thead>
          <tr>
            <th>Cost center</th>
            <th>Investment</th>
            <th>Status</th>
            <th className="num">Planned</th>
            <th className="num">Left</th>
            <th>Goal</th>
            <th aria-label="Decision" />
          </tr>
        </thead>
        <tbody>
          {taken.items.map((i) => (
            <tr key={i.item_id}>
              <td>
                {i.cost_center_code} <span className="ink-3">{i.cost_center_name}</span>
              </td>
              <td>
                {i.name}
                {i.kind === 'project' && (
                  <span className="ink-3"> · Large project{i.lines ? `, ${i.lines === 1 ? '1 line' : `${i.lines} lines`} left` : ''}</span>
                )}
              </td>
              <td className="ink-3">{i.status === 'confirmed' ? 'Confirmed' : 'Open'}</td>
              <td className="num ink-3">{display(i.amount ?? null)}</td>
              <td className="num">
                <strong>{display(i.left ?? null)}</strong>
              </td>
              <td className="ink-3">{i.goal ?? ''}</td>
              <td className="cx-taken-act">
                {!locked &&
                  i.can_decide &&
                  // Nothing left for the new year: it ends, realized or obsolete.
                  DECISIONS.filter(
                    (d) => d.value !== 'kept' || (i.kind === 'project' ? i.lines > 0 : i.left === null || Number(i.left) > 0),
                  ).map((d) =>
                    d.value === 'kept' ? (
                      <button
                        key={d.value}
                        type="button"
                        className="su-btn sm"
                        disabled={busy}
                        onClick={() => void settle(i.item_id, d.value)}
                      >
                        {d.label}
                      </button>
                    ) : (
                      <ConfirmButton
                        key={d.value}
                        label={d.label}
                        confirmLabel={`Mark ${d.label.toLowerCase()}`}
                        className="su-btn ghost sm"
                        disabled={busy}
                        onConfirm={() => settle(i.item_id, d.value)}
                      />
                    ),
                  )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

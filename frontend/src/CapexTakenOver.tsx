import { plural, t } from '@lingui/core/macro'
import { useEffect, useRef, useState } from 'react'
import { api, errorText, type CapexTakenOver as TakenOver } from './api'
import { display } from './amounts'
import ConfirmButton from './ConfirmButton'
import { useLatest } from './latest'

// Investments and large projects of the year before, taken over until those who plan their cost
// center settle them (ADR 0044): realized and obsolete end; kept, one becomes an investment of the
// round, open, with what is left of it for the new year.

type Decision = 'kept' | 'realized' | 'obsolete'
const DECISIONS: { value: Decision; label: string; confirm: string }[] = [
  { value: 'kept', label: t`Keep`, confirm: t`Keep` },
  { value: 'realized', label: t`Realized`, confirm: t`Mark as realized` },
  { value: 'obsolete', label: t`Obsolete`, confirm: t`Mark as obsolete` },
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
        {t`Taken over from ${{ round: taken.source ?? '' }}`}
        <span className="su-pill">{taken.items.length}</span>
      </h3>
      <table className="tbl cx-taken-tbl">
        <thead>
          <tr>
            <th>{t`Cost center`}</th>
            <th>{t`Investment`}</th>
            <th>{t`Status`}</th>
            <th className="num">{t`Planned`}</th>
            <th className="num">{t({ message: 'Left', comment: 'the amount still open of last year’s investment' })}</th>
            <th>{t`Goal`}</th>
            <th aria-label={t`Decision`} />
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
                  <span className="ink-3">
                    {' · '}
                    {i.lines
                      ? plural({ count: i.lines }, { one: 'Large project, # line left', other: 'Large project, # lines left' })
                      : t`Large project`}
                  </span>
                )}
              </td>
              <td className="ink-3">{i.status === 'confirmed' ? t`Confirmed` : t`Open`}</td>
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
                        confirmLabel={d.confirm}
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

import { useEffect, useState } from 'react'
import { api, type Version } from './api'

// A round in setup, for the controller (ADR 0041): what to check before planners see it, each
// linked to its page, and the round opened from here. Home, Responsibilities and the setup's
// review show it, so opening a round doesn't need the Status page.

export type PrepPage = 'setup' | 'forwarding' | 'responsibilities'

const CHECKS: { page: PrepPage; label: string; hint: string }[] = [
  { page: 'setup', label: 'Setup', hint: 'Cost centers, modules, entry forms and comparison columns, saved.' },
  { page: 'forwarding', label: 'Forwarding', hint: 'Costs passed on between cost centers. Only where the round forwards.' },
  { page: 'responsibilities', label: 'Responsibilities', hint: 'Who plans and who approves each cost center.' },
]

export default function RoundPrep({
  round,
  here,
  unplanned: given,
  onGo,
  onOpened,
}: {
  round: Version
  /** The page showing the card: its own check isn't linked. */
  here?: PrepPage
  /** Cost centers nobody plans, where the page knows them; otherwise read here. */
  unplanned?: number
  onGo: (round: string, page: PrepPage) => void
  onOpened: () => void
}) {
  const [read, setRead] = useState<number | null>(null)
  const unplanned = given ?? read
  const [opening, setOpening] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (given !== undefined) return
    // Cost centers nobody plans: their owner has no user, or a controller chose nobody.
    api.responsibilities().then(
      (r) => setRead(r.rows.filter((x) => x.kind === 'cost_center' && !x.planner).length),
      () => setRead(null),
    )
  }, [given])

  async function open() {
    setOpening(true)
    setError(null)
    try {
      await api.setRoundStatus(round.code, 'open')
      onOpened()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setOpening(false)
    }
  }

  return (
    <section className="su-card rp">
      <div className="rp-head">
        <div>
          <h3>
            {round.name} <span className="su-pill in_progress">In setup</span>
          </h3>
          <p className="su-hint">Planners don’t see the round yet. Check these, then open it for planning.</p>
        </div>
        <button type="button" className="su-btn primary" disabled={opening} onClick={() => void open()}>
          {opening ? 'Opening…' : 'Open round'}
        </button>
      </div>
      <ol className="rp-list">
        {CHECKS.map((c, i) => (
          <li key={c.page} className="rp-item">
            <span className="sg-num">{i + 1}</span>
            <span className="rp-text">
              <strong>{c.label}</strong>
              <span className="ink-3">{c.hint}</span>
              {c.page === 'responsibilities' && unplanned !== null && unplanned > 0 && (
                <span className="rp-warn">
                  {unplanned} {unplanned === 1 ? 'cost center has' : 'cost centers have'} no planner.
                </span>
              )}
            </span>
            {c.page !== here && (
              <button type="button" className="su-btn sm" onClick={() => onGo(round.code, c.page)}>
                Open
              </button>
            )}
          </li>
        ))}
      </ol>
      {error && <div className="su-note error">{error}</div>}
    </section>
  )
}

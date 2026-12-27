import { plural, t } from '@lingui/core/macro'
import { useCallback, useEffect, useState } from 'react'
import { api, type Version, errorText } from './api'
import { setupApi } from './setupShared'

// A round in setup, for the controller (ADR 0041): what to check before planners see it, each
// linked to its page, and the round opened from here. Home, Responsibilities and the setup's
// review show it, so opening a round doesn't need the Status page.

export type PrepPage = 'setup' | 'forwarding' | 'responsibilities'

type Check = { key: string; label: string; hint: string; page?: PrepPage }

const SETUP: Check = {
  key: 'setup',
  page: 'setup',
  label: t`Setup`,
  hint: t`Cost centers, modules, entry forms and comparison columns, saved.`,
}
// Only in a round planning positions: each round keeps its own, started from HR's staff list.
const POSITIONS: Check = { key: 'positions', label: t`Positions`, hint: t`The round’s own positions, started from HR’s staff list.` }
const FORWARDING: Check = {
  key: 'forwarding',
  page: 'forwarding',
  label: t`Forwarding`,
  hint: t`Costs passed on between cost centers. Only where the round forwards.`,
}
const RESPONSIBILITIES: Check = {
  key: 'responsibilities',
  page: 'responsibilities',
  label: t`Responsibilities`,
  hint: t`Who plans and who approves each cost center.`,
}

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
  // Per planned cost center, the people Add staff from HR would add; null: no positions planned.
  const [toAdd, setToAdd] = useState<Record<string, number> | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)

  useEffect(() => {
    if (given !== undefined) return
    // Cost centers nobody plans: their owner has no user, or a controller chose nobody.
    api.responsibilities().then(
      (r) => setRead(r.rows.filter((x) => x.kind === 'cost_center' && !x.planner).length),
      () => setRead(null),
    )
  }, [given])

  const loadPositions = useCallback(() => {
    setupApi.get(round.code).then(
      (v) => setToAdd(v.staff_to_add ?? null),
      () => setToAdd(null),
    )
  }, [round.code])
  useEffect(loadPositions, [loadPositions])

  async function run(task: () => Promise<string | null>) {
    setBusy(true)
    setNote(null)
    try {
      const done = await task()
      if (done) setNote({ kind: 'ok', text: done })
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  const open = () =>
    run(async () => {
      await api.setRoundStatus(round.code, 'open')
      onOpened()
      return null
    })

  const addStaff = () =>
    run(async () => {
      const { added } = await api.workforceFromHr(round.code)
      loadPositions()
      return added
        ? plural(added, {
            one: '# person from HR’s staff list added as a position.',
            other: '# people from HR’s staff list added as positions.',
          })
        : t`Nobody to add.`
    })

  const people = toAdd ? Object.values(toAdd).reduce((a, b) => a + b, 0) : 0
  const checks = [SETUP, ...(toAdd ? [POSITIONS] : []), FORWARDING, RESPONSIBILITIES]

  return (
    <section className="su-card rp">
      <div className="rp-head">
        <div>
          <h3>
            {round.name} <span className="su-pill in_progress">{t`In setup`}</span>
          </h3>
          <p className="su-hint">{t`Planners don’t see the round yet. Check these, then open it for planning.`}</p>
        </div>
        <button type="button" className="su-btn primary" disabled={busy} onClick={() => void open()}>
          {t`Open round`}
        </button>
      </div>
      <ol className="rp-list">
        {checks.map((c, i) => (
          <li key={c.key} className="rp-item">
            <span className="sg-num">{i + 1}</span>
            <span className="rp-text">
              <strong>{c.label}</strong>
              <span className="ink-3">{c.hint}</span>
              {c.key === 'positions' && people > 0 && (
                <span className="rp-warn">
                  {plural(people, {
                    one: '# person in HR’s staff list isn’t a position yet.',
                    other: '# people in HR’s staff list aren’t positions yet.',
                  })}
                </span>
              )}
              {c.key === 'responsibilities' && unplanned !== null && unplanned > 0 && (
                <span className="rp-warn">
                  {plural(unplanned, { one: '# cost center has no planner.', other: '# cost centers have no planner.' })}
                </span>
              )}
            </span>
            {c.key === 'positions'
              ? people > 0 && (
                  <button type="button" className="su-btn sm" disabled={busy} onClick={() => void addStaff()}>
                    {t`Add staff from HR`}
                  </button>
                )
              : c.page &&
                c.page !== here && (
                  <button type="button" className="su-btn sm" onClick={() => onGo(round.code, c.page as PrepPage)}>
                    {t`Open`}
                  </button>
                )}
          </li>
        ))}
      </ol>
      {note && <div className={`su-note ${note.kind}`}>{note.text}</div>}
    </section>
  )
}

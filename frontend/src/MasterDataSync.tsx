import { plural, t } from '@lingui/core/macro'
import { useEffect, useState } from 'react'
import { number } from './amounts'
import { api, type SyncPlan, type SyncYears, errorText } from './api'
import Select, { type Option } from './Select'
import Tile from './Tile'
import { FIELD } from './limits'
import { type Note, DATASET_LABEL } from './masterData'

// Master data: the sync preview with confirmation of matches, then the run (ADR 0012).

function Working({ text, since }: { text: string; since: number }) {
  const [now, setNow] = useState(since)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return (
    <div className="su-note info md-working" role="status">
      <span className="md-spinner" aria-hidden="true" />
      <span>{text}</span>
      <span className="md-elapsed">{Math.floor((now - since) / 1000)} s</span>
    </div>
  )
}

/** The years chosen, or null for the default window; one chosen alone is a window of one year. */

function yearsOf(first: string, last: string): { years: { first: number; last: number } | null; error?: string } {
  if (!first && !last) return { years: null }
  const a = Number(first || last)
  const b = Number(last || first)
  return a <= b ? { years: { first: a, last: b } } : { years: null, error: t`The first year comes after the last one.` }
}

export default function Sync() {
  const [entity, setEntity] = useState('')
  const [first, setFirst] = useState('')
  const [last, setLast] = useState('')
  const [plan, setPlan] = useState<SyncPlan | null>(null)
  const [confirmed, setConfirmed] = useState<Set<string>>(new Set())
  const [note, setNote] = useState<Note | null>(null)
  const [busy, setBusy] = useState(false)
  // What is running and since when, for the working panel.
  const [working, setWorking] = useState<{ text: string; since: number } | null>(null)
  const [years, setYears] = useState<SyncYears | null>(null)
  useEffect(() => {
    api.syncYears().then(setYears, (e: unknown) => setNote({ kind: 'error', text: errorText(e) }))
  }, [])
  const def = years?.default ?? null
  const yearOptions = (which: 'from' | 'to'): Option[] => [
    {
      value: '',
      label: def ? `${which === 'from' ? def.first : def.last} · ${t`default`}` : t`every year`,
    },
    ...(years?.years ?? []).map((y) => ({
      value: String(y.fiscal_year),
      label: String(y.fiscal_year),
      hint: y.stored ? t`${{ stored: number(y.stored) }} cells stored` : t`none stored`,
    })),
  ]

  async function preview() {
    const asked = yearsOf(first, last)
    if (asked.error) {
      setNote({ kind: 'error', text: asked.error })
      return
    }
    setBusy(true)
    setWorking({ text: t`Reading every mapped dataset from the source…`, since: Date.now() })
    try {
      const p = await api.syncPlan(entity || null, asked.years)
      setPlan(p)
      // Show the window the preview used, so a run syncs exactly what was previewed.
      setFirst(p.years ? String(p.years.first) : '')
      setLast(p.years ? String(p.years.last) : '')
      setConfirmed(new Set())
      setNote(null)
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    } finally {
      setBusy(false)
      setWorking(null)
    }
  }

  async function runSync() {
    setBusy(true)
    const cells = plan?.actual_cells
    setWorking({
      text: cells
        ? t`Syncing: reading the source again, then writing members and ${{ cells: number(cells) }} actual cells in one transaction. Nothing changes until it is done.`
        : t`Syncing: reading the source again, then writing members in one transaction. Nothing changes until it is done.`,
      since: Date.now(),
    })
    setNote(null)
    try {
      const r = await api.syncRun(entity || null, [...confirmed], plan?.years ?? null)
      setNote({
        kind: 'ok',
        text: t`Synced ${{ members: number(r.members) }} members and ${{ actual_rows: number(r.actual_rows) }} actual cells in ${{ seconds: Math.max(1, Math.round(r.seconds)) }} s.`,
      })
      setPlan(null)
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    } finally {
      setBusy(false)
      setWorking(null)
    }
  }

  const unconfirmed = plan ? plan.matches.filter((m) => !confirmed.has(m.key)).length : 0
  return (
    <div className="su-col">
      <section className="su-card">
        <h3>
          <span className="su-step">1</span> {t`Sync filter`}
        </h3>
        <p className="su-hint">
          {t`Members (cost centers, accounts, …) are always read in full. Actuals and work center hours are replaced only for the fiscal years chosen here and stay as they are for every other year.`}{' '}
          {def
            ? t`By default these are ${{ first: def.first }} to ${{ last: def.last }}: the years the rounds in setup or open compare with, their own year and the year before.`
            : t`No round is in setup or open, so by default every year is replaced.`}{' '}
          {t`The preview reads the source and writes nothing.`}
        </p>
        <div className="su-body su-row">
          <label className="su-field">
            {t`Actuals of entity`}
            <input
              maxLength={FIELD.code}
              className="su-input md-entity"
              value={entity}
              onChange={(e) => {
                setEntity(e.target.value)
                setPlan(null) // a run syncs what was previewed
              }}
              placeholder={t`all entities`}
            />
          </label>
          <div className="su-field">
            {t`Actuals of fiscal years`}
            <span className="md-years">
              <Select
                label={t`First fiscal year`}
                value={first}
                options={yearOptions('from')}
                onChange={(v) => {
                  setFirst(v)
                  setPlan(null)
                }}
              />
              <span className="ink-3">{t({ message: 'to', comment: 'between the first and the last fiscal year' })}</span>
              <Select
                label={t`Last fiscal year`}
                value={last}
                options={yearOptions('to')}
                onChange={(v) => {
                  setLast(v)
                  setPlan(null)
                }}
              />
            </span>
          </div>
          <button type="button" className="su-btn md-push" disabled={busy} onClick={() => void preview()}>
            {busy && !plan ? t`Reading the source…` : plan ? t`Preview again` : t`Preview sync`}
          </button>
        </div>
      </section>

      {working && <Working text={working.text} since={working.since} />}
      {note && <div className={`su-note ${note.kind}`}>{note.text}</div>}

      {plan && (
        <section className="su-card">
          <h3>
            <span className="su-step">2</span> {t`Sync preview`}
          </h3>
          <p className="su-hint">
            {plan.datasets.length
              ? t`Datasets: ${{ list: plan.datasets.map((d) => DATASET_LABEL[d as keyof typeof DATASET_LABEL] ?? d).join(', ') }}`
              : t`Datasets: none mapped`}
          </p>
          <div className="su-body">
            <div className="tiles md-tiles">
              <Tile label={t`new`} value={number(plan.new.length)} tone="add" />
              <Tile label={t`changed`} value={number(plan.changed.length)} tone="chg" />
              <Tile label={t`no longer delivered`} value={number(plan.gone.length)} tone="rem" />
              <Tile label={t`actual cells`} value={number(plan.actual_cells ?? 0)} tone="same" />
            </div>
            {plan.actual_cells !== null && <ActualYears plan={plan} />}
            {plan.problems.length > 0 && (
              <div className="su-note error md-gap">
                <strong>
                  {plural(
                    { count: plan.problems.length },
                    {
                      one: '# problem: nothing can be synced until they are fixed in the source or the mapping.',
                      other: '# problems: nothing can be synced until they are fixed in the source or the mapping.',
                    },
                  )}
                </strong>
                <ul className="md-list">
                  {plan.problems.slice(0, 50).map((p) => (
                    <li key={p}>{p}</li>
                  ))}
                </ul>
              </div>
            )}
            {plan.warnings.map((w) => (
              <div key={w} className="su-note warn md-gap">
                {w}
              </div>
            ))}
            {plan.matches.length > 0 && (
              <div className="su-note warn md-gap">
                <strong>
                  {plural(
                    { count: plan.matches.length },
                    { one: 'Found # match from the source.', other: 'Found # matches from the source.' },
                  )}
                </strong>{' '}
                {t`Confirm each: the source takes the member over, and its manual data is kept as a shadow record.`}
                <ul className="md-list md-checks">
                  {plan.matches.map((m) => (
                    <li key={m.key}>
                      <label>
                        <input
                          type="checkbox"
                          checked={confirmed.has(m.key)}
                          onChange={(e) => {
                            const next = new Set(confirmed)
                            if (e.target.checked) next.add(m.key)
                            else next.delete(m.key)
                            setConfirmed(next)
                          }}
                        />
                        {m.dimension} <span className="code">{m.code}</span>“{m.name}”
                      </label>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <Changes label={t`New`} items={plan.new} />
            <Changes label={t`Changed · was → becomes`} items={plan.changed} open />
            <Changes label={t`No longer delivered (kept with their values)`} items={plan.gone} />
            <div className="su-row md-actions">
              <button
                type="button"
                className="su-btn primary"
                disabled={busy || plan.problems.length > 0 || unconfirmed > 0}
                onClick={() => void runSync()}
              >
                {busy ? t`Syncing…` : t`Run sync`}
              </button>
              {unconfirmed > 0 && <span className="ink-3">{t`Confirm the matches above first.`}</span>}
            </div>
          </div>
        </section>
      )}
    </div>
  )
}

/** Actual cells per fiscal year of the window: stored now and delivered, with years the run would empty. */

function ActualYears({ plan }: { plan: SyncPlan }) {
  const emptied = plan.actual_years.filter((y) => y.stored > 0 && y.delivered === 0)
  const fmt = (n: number) => number(n)
  return (
    <div className="md-gap">
      <p className="md-window">
        {plan.years
          ? t`Actuals of fiscal years ${{ first: plan.years.first }} to ${{ last: plan.years.last }} are replaced; other years stay as they are.`
          : t`No round in setup or open: actuals of every year are replaced.`}
      </p>
      {plan.actual_years.length > 0 && (
        <div className="tbl-card md-years-table">
          <table className="tbl">
            <thead>
              <tr>
                <th>{t`Fiscal year`}</th>
                <th className="num">{t`Stored now`}</th>
                <th className="num">{t`From the source`}</th>
                <th className="num">{t`Difference`}</th>
              </tr>
            </thead>
            <tbody>
              {plan.actual_years.map((y) => (
                <tr key={y.fiscal_year} className={y.stored > 0 && y.delivered === 0 ? 'md-emptied' : undefined}>
                  <td>{y.fiscal_year}</td>
                  <td className="num">{fmt(y.stored)}</td>
                  <td className="num">{fmt(y.delivered)}</td>
                  <td className="num">
                    {y.delivered - y.stored > 0 ? '+' : ''}
                    {fmt(y.delivered - y.stored)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {emptied.length > 0 && (
        <div className="su-note warn">
          {t`The source delivers no actuals for ${{ years: emptied.map((y) => y.fiscal_year).join(', ') }}: the sync would remove the ${{ cells: fmt(emptied.reduce((n, y) => n + y.stored, 0)) }} cells stored. If the query names a fixed year, narrow the years above instead.`}
        </div>
      )}
    </div>
  )
}

function Changes({ label, items, open = false }: { label: string; items: string[]; open?: boolean }) {
  if (items.length === 0) return null
  return (
    <details className="md-changes" open={open && items.length <= 20}>
      <summary>
        {label} <span className="ink-3">{items.length}</span>
      </summary>
      <ul className="md-list">
        {items.slice(0, 200).map((i) => (
          <li key={i}>{i}</li>
        ))}
        {items.length > 200 && <li className="ink-3">{t`… and ${{ count: items.length - 200 }} more`}</li>}
      </ul>
    </details>
  )
}

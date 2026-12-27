import { plural, t } from '@lingui/core/macro'
import { useEffect, useState } from 'react'
import { number } from './amounts'
import { api, type SyncPlan, type Version, errorText } from './api'
import { closable, closedCount, fiscalPeriods, fitThrough, monthName, type Grain } from './periods'
import type { LatestActualsOut } from './schema'
import Select, { type Option } from './Select'
import type { CarryOver, NewRound, SetupView } from './setupTypes'
import { setupApi } from './setupShared'
import { FIELD } from './limits'
import { DATE_LOCALE } from './locale'

// The round itself on the setup page (ADR 0014, ADR 0015): a new round and what it carries,
// how it was created, its periods, and a forecast's closed months.

const DATE_TIME = new Intl.DateTimeFormat(DATE_LOCALE, { dateStyle: 'medium', timeStyle: 'short' })

/** How the round was created: from which round, by whom, and what it carried over. */
export function CreatedFrom({ view, sourceName }: { view: SetupView; sourceName: string | null }) {
  const created = view.created
  if (!created) return sourceName ? <p className="su-hint">{t`Set up from ${sourceName}.`}</p> : null
  const when = [DATE_TIME.format(new Date(created.at)), created.by].filter(Boolean).join(' · ')
  if (!created.carried || !sourceName) return <p className="su-hint su-created">{`${t`Created from the defaults`} · ${when}`}</p>
  const carried = created.carried
  const uplift = Number(carried.uplift ?? 0)
  return (
    <div className="su-created">
      <div className="su-sub">{`${t`Created from ${sourceName}`} · ${when}`}</div>
      <ul className="su-carried">
        {CARRY.map((c) => {
          const on = !!carried[c.key]
          return (
            <li key={c.key} className={on ? undefined : 'off'}>
              <span aria-hidden="true">{on ? '✓' : '–'}</span>
              {c.label}
              {c.key === 'values' && on && (
                <span className="ink-3">
                  {' '}
                  · {uplift ? `${uplift > 0 ? '+' : ''}${uplift} %` : t`unchanged`},{' '}
                  {plural(
                    { count: created.cells ?? 0 },
                    { one: `${{ number: number(created.cells ?? 0) }} cell`, other: `${{ number: number(created.cells ?? 0) }} cells` },
                  )}
                  {created.hours
                    ? `, ${plural({ count: created.hours }, { one: `${{ number: number(created.hours) }} hour cell (no uplift)`, other: `${{ number: number(created.hours) }} hour cells (no uplift)` })}`
                    : ''}
                  {created.sales
                    ? `, ${plural({ count: created.sales }, { one: `${{ number: number(created.sales) }} sales cell`, other: `${{ number: number(created.sales) }} sales cells` })}`
                    : ''}
                </span>
              )}
              {c.key === 'setup' && on && !!created.investments && (
                <span className="ink-3"> · {plural({ count: created.investments }, { one: '# investment', other: '# investments' })}</span>
              )}
              {!on && <span className="ink-3"> · {t`not carried`}</span>}
            </li>
          )
        })}
      </ul>
      {carried.values && <p className="su-hint">{t`Copied once, when the round is created. Later changes here don’t copy them again.`}</p>}
    </div>
  )
}

const CARRY: { key: keyof Omit<CarryOver, 'uplift'>; label: string; hint: string }[] = [
  { key: 'setup', label: t`Entry forms and comparisons`, hint: t`default form, exceptions, comparison columns` },
  { key: 'compare_with_source', label: t`Compare with the source round`, hint: t`adds it as a comparison column` },
  { key: 'scope', label: t`Cost center scope`, hint: t`cost centers not planned stay so` },
  { key: 'accounts', label: t`Accounts`, hint: t`accounts not planned, account sets and where they are assigned` },
  { key: 'capacity', label: t`Capacity`, hint: t`productive cost centers and their plan rates and lines` },
  { key: 'sheets', label: t`Sheets`, hint: t`accounts added to sheets, line spreads, sales lines added and prospects` },
  { key: 'forwarding', label: t`Cost forwarding`, hint: t`forwardings with their receivers, recomputed in the new round` },
  { key: 'workforce', label: t`Workforce`, hint: t`positions still there in the new year, lines added to workforce sheets` },
  {
    key: 'values',
    label: t`Plan values`,
    hint: t`moved to the new year month by month, with an uplift; planned hours, FTE and headcount too, without`,
  },
]

const NO_CARRY: CarryOver = {
  setup: true,
  compare_with_source: true,
  scope: true,
  accounts: true,
  capacity: true,
  sheets: true,
  forwarding: true,
  workforce: true,
  values: false,
  uplift: '0',
}

/** The latest round of a kind: the usual source, so budgets follow budgets and forecasts follow
 * forecasts. Rounds come newest first. A forecast follows the year's last forecast, else the
 * year's budget (ADR 0015). */
function latestOf(rounds: Version[], kind: string, fiscalYear?: number): string | null {
  if (kind === 'forecast' && fiscalYear !== undefined) {
    const ofYear = rounds.filter((v) => v.fiscal_year === fiscalYear)
    const found = ofYear.find((v) => v.kind === 'forecast') ?? ofYear.find((v) => v.kind === 'budget')
    if (found) return found.code
  }
  return (rounds.find((v) => v.kind === kind) ?? rounds[0])?.code ?? null
}

/** How the round is planned: by month or by quarter; a forecast also closes months up to its
 * actuals through (ADR 0015). By quarter, only quarter ends can be closed. */
export function PeriodFields({
  kind,
  periods,
  grain,
  through,
  latest,
  onChange,
}: {
  kind: string
  periods: string[]
  grain: Grain
  through: string | null
  latest: string | null
  onChange: (grain: Grain, through: string | null) => void
}) {
  const months: Option[] = [
    { value: '', label: t`None`, hint: t`plans the whole year` },
    ...closable(periods, grain).map((p) => {
      const n = closedCount(periods, p)
      return { value: p, label: monthName(p), hint: `${n}+${12 - n}${p === latest ? ` · ${t`latest actuals`}` : ''}` }
    }),
  ]
  return (
    <>
      <div className="su-field su-w-select">
        {t`Planned by`}
        <Select<Grain>
          label={t`Planned by`}
          value={grain}
          options={[
            { value: 'month', label: t`Month` },
            { value: 'quarter', label: t`Quarter`, hint: 'Q1–Q4' },
          ]}
          onChange={(g) => onChange(g, fitThrough(periods, g, through))}
        />
      </div>
      {kind === 'forecast' && (
        <div className="su-field su-w-select">
          {t`Actuals through`}
          <Select label={t`Actuals through`} value={through ?? ''} options={months} onChange={(p) => onChange(grain, p || null)} />
        </div>
      )}
    </>
  )
}

/** A forecast's closed months and the actuals they show: up to when they are synced, and a
 * refresh that syncs the round's fiscal year (ADR 0015), with the sync's preview first. */
export function ForecastActuals({ view, through, onRefreshed }: { view: SetupView; through: string | null; onRefreshed: () => void }) {
  const [plan, setPlan] = useState<SyncPlan | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ kind: 'ok' | 'error' | 'warn'; text: string } | null>(null)
  const year = view.round.fiscal_year
  const years = { first: year, last: year }
  const n = closedCount(view.periods, through)
  const latest = view.latest_actuals
  const short = n > 0 && (!latest || latest < view.periods[n - 1])

  async function check() {
    setBusy(true)
    setNote(null)
    try {
      setPlan(await api.syncPlan(null, years))
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  async function refresh() {
    setBusy(true)
    try {
      const done = await api.syncRun(null, [], years)
      setPlan(null)
      setNote({
        kind: 'ok',
        text: t`Actuals of ${year} refreshed: ${{ actual_rows: number(done.actual_rows) }} rows in ${{ seconds: done.seconds }} s. The sheets show them on their next load.`,
      })
      onRefreshed()
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  const counts = plan?.actual_years.find((y) => y.fiscal_year === year)
  const blocked = plan !== null && (plan.problems.length > 0 || plan.matches.length > 0)
  return (
    <div className="su-forecast">
      <p className="su-hint">
        {n > 0
          ? t`${{ split: `${n}+${12 - n}` }}: ${{ first: monthName(view.periods[0]) }} to ${{ last: monthName(view.periods[n - 1]) }} show actuals on the sheets, read only, as synced; planners forecast the rest. A year total entered is the full year.`
          : t`No month is closed: the forecast plans the whole year.`}{' '}
        {t`Latest synced actuals:`} <strong>{latest ? monthName(latest) : t`none`}</strong>.
        {short && ` ${t`The closed months go further than the synced actuals: refresh once they are booked.`}`}
      </p>
      <div className="su-row">
        {plan === null ? (
          <button type="button" className="su-btn" disabled={busy} onClick={() => void check()}>
            {busy ? t`Checking the source…` : t`Refresh actuals ${year}`}
          </button>
        ) : (
          <>
            <span className="su-hint">
              {counts
                ? t`The source delivers ${{ delivered: number(counts.delivered) }} actual cells for ${year}; ${{ stored: number(counts.stored) }} are stored now.`
                : t`No actuals for ${year} in the source.`}
              {plan.new.length > 0 && ` ${t`New members: ${{ count: plan.new.length }}.`}`}
              {plan.changed.length > 0 && ` ${t`Changed members: ${{ count: plan.changed.length }}.`}`}
            </span>
            <button type="button" className="su-btn ghost" disabled={busy} onClick={() => setPlan(null)}>
              {t`Cancel`}
            </button>
            <button type="button" className="su-btn primary" disabled={busy || blocked} onClick={() => void refresh()}>
              {busy ? t`Refreshing…` : t`Refresh now`}
            </button>
          </>
        )}
      </div>
      {blocked && (
        <div className="su-note warn">
          {t`The sync needs attention first:`}
          {[...plan.problems, ...plan.matches.map((m) => t`confirm ${{ code: m.code }}`)].slice(0, 3).join('; ')}.{' '}
          {t`Run it on Master data → Sync.`}
        </div>
      )}
      {note && <div className={`su-note ${note.kind}`}>{note.text}</div>}
    </div>
  )
}

export function NewRoundCard({
  rounds,
  onCancel,
  onCreated,
}: {
  rounds: Version[]
  onCancel: () => void
  onCreated: (code: string) => void
}) {
  const [r, setR] = useState<NewRound>(() => {
    const nextYear = (rounds[0]?.fiscal_year ?? new Date().getFullYear()) + 1
    return {
      code: `B${nextYear}`,
      // not translated: a round's name is stored, and the same for every user
      name: `Budget ${nextYear}`,
      kind: 'budget',
      fiscal_year: nextYear,
      deadline: null,
      copy_from: latestOf(rounds, 'budget'),
      carry: NO_CARRY,
      grain: 'month',
      actuals_through: null,
    }
  })
  const carry = r.carry ?? NO_CARRY
  const source = rounds.find((v) => v.code === r.copy_from)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [latest, setLatest] = useState<LatestActualsOut | null>(null)
  useEffect(() => {
    setupApi.latestActuals().then(setLatest, (e: unknown) => setError(errorText(e)))
  }, [])
  const startMonth = latest?.start_month ?? 1
  const periods = fiscalPeriods(r.fiscal_year, startMonth)
  const grain = r.grain ?? 'month'

  // Code and name follow the type, year and closed months until the controller types their own;
  // emptying a field makes it follow again.
  const [typed, setTyped] = useState({ code: false, name: false })

  /** A budget is named by its year (B2027, "Budget 2027"), a forecast also by its closed months
   * (FC2026-6, "Forecast 6+6 2026"). */
  function named(next: NewRound): NewRound {
    const year = next.fiscal_year
    const n = next.kind === 'forecast' ? closedCount(fiscalPeriods(year, startMonth), next.actuals_through) : 0
    // not translated: a round's name is stored, and the same for every user
    const kind = next.kind === 'budget' ? 'Budget' : 'Forecast'
    const code = next.kind === 'budget' ? `B${year}` : n ? `FC${year}-${n}` : `FC${year}`
    const name = [kind, n ? `${n}+${12 - n}` : '', year].filter(Boolean).join(' ')
    return { ...next, code: typed.code ? next.code : code, name: typed.name ? next.name : name }
  }

  function chooseKind(kind: NewRound['kind']) {
    if (kind === 'budget') {
      const year = (rounds[0]?.fiscal_year ?? new Date().getFullYear()) + 1
      setR(
        named({
          ...r,
          kind,
          fiscal_year: year,
          actuals_through: null,
          copy_from: latestOf(rounds, kind),
          carry: { ...carry, values: false },
        }),
      )
      return
    }
    // A forecast re-plans the year of the latest actuals, closed up to them, from its budget.
    const year = latest?.fiscal_year ?? r.fiscal_year
    const through = latest?.month ? fitThrough(fiscalPeriods(year, startMonth), grain, latest.month) : null
    setR(
      named({
        ...r,
        kind,
        fiscal_year: year,
        actuals_through: through,
        copy_from: latestOf(rounds, kind, year),
        carry: { ...carry, values: true },
      }),
    )
  }
  async function create() {
    setBusy(true)
    try {
      await setupApi.createRound(r)
      onCreated(r.code)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const uplift = Number(carry.uplift ?? 0)
  return (
    <section className="su-card">
      <h3>
        <span className="su-step">1</span> {t`Create the round`}
      </h3>
      <p className="su-hint">{t`The round stays in setup, unseen by planners, until it is opened.`}</p>
      <div className="su-row" style={{ marginTop: 10 }}>
        <div className="su-field su-w-select">
          {t`Round type`}
          <Select
            label={t`Round type`}
            value={r.kind}
            options={[
              { value: 'budget', label: t`Budget` },
              { value: 'forecast', label: t`Forecast` },
            ]}
            onChange={chooseKind}
          />
        </div>
        <label className="su-field">
          {t`Fiscal year`}
          <input
            className="su-input"
            type="number"
            min={2000}
            max={2100}
            value={r.fiscal_year}
            onChange={(e) => {
              const year = Number(e.target.value)
              setR(
                named({
                  ...r,
                  fiscal_year: year,
                  actuals_through: null,
                  copy_from: r.kind === 'forecast' ? latestOf(rounds, r.kind, year) : r.copy_from,
                }),
              )
            }}
            style={{ width: 90 }}
          />
        </label>
        <label className="su-field">
          {t`Code`}
          <input
            maxLength={20}
            className="su-input"
            value={r.code}
            onChange={(e) => {
              setTyped({ ...typed, code: e.target.value !== '' })
              setR({ ...r, code: e.target.value })
            }}
            style={{ width: 90 }}
          />
        </label>
        <label className="su-field" style={{ flex: 1 }}>
          {t`Name`}
          <input
            maxLength={FIELD.title}
            className="su-input"
            value={r.name}
            onChange={(e) => {
              setTyped({ ...typed, name: e.target.value !== '' })
              setR({ ...r, name: e.target.value })
            }}
          />
        </label>
        <PeriodFields
          kind={r.kind}
          periods={periods}
          grain={grain}
          through={r.actuals_through ?? null}
          latest={latest?.month ?? null}
          onChange={(g, actuals_through) => setR(named({ ...r, grain: g, actuals_through }))}
        />
        <div className="su-field su-w-select">
          {t`Set up like`}
          <Select
            label={t`Set up like`}
            value={r.copy_from ?? ''}
            options={[{ value: '', label: t`the defaults` }, ...rounds.map((v) => ({ value: v.code, label: v.name, dot: v.status }))]}
            onChange={(code) => setR({ ...r, copy_from: code || null })}
          />
        </div>
      </div>
      {source && (
        <div className="su-carry">
          <div className="su-sub">{t`Carry over from ${{ name: source.name }}`}</div>
          <ul>
            {CARRY.map((c) => (
              <li key={c.key}>
                <label>
                  <input
                    type="checkbox"
                    checked={!!carry[c.key]}
                    onChange={(e) => setR({ ...r, carry: { ...carry, [c.key]: e.target.checked } })}
                  />
                  <span>
                    {c.label} <span className="ink-3">· {c.hint}</span>
                  </span>
                </label>
                {c.key === 'values' && carry.values && (
                  <label className="su-uplift">
                    {t`Uplift`}
                    <input
                      className="su-input"
                      type="number"
                      step="0.1"
                      value={carry.uplift ?? '0'}
                      onChange={(e) => setR({ ...r, carry: { ...carry, uplift: e.target.value || '0' } })}
                      aria-label={t`Uplift in percent`}
                    />
                    %
                    <span className="ink-3">
                      {source.fiscal_year} → {r.fiscal_year}: {number(1000)} → {number(1000 * (1 + uplift / 100), 2)}
                      {closedCount(periods, r.actuals_through) > 0 && ` · ${t`into the open months only`}`}
                    </span>
                  </label>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="su-row" style={{ marginTop: 12, justifyContent: 'flex-end' }}>
        <button type="button" className="su-btn ghost" onClick={onCancel}>
          {t`Cancel`}
        </button>
        <button type="button" className="su-btn primary" disabled={busy} onClick={() => void create()}>
          {busy ? t`Creating…` : t`Create round`}
        </button>
      </div>
      {error && (
        <div className="su-note error" style={{ marginTop: 8 }}>
          {error}
        </div>
      )}
    </section>
  )
}

import { plural, t } from '@lingui/core/macro'
import { Fragment, useCallback, useEffect, useState } from 'react'
import { useLatest } from './latest'
import { detail, formatNumber, fromCents, number as shownNumber, toCents } from './amounts'
import {
  api,
  EVENT_LABEL,
  EVENT_TONE,
  type ChangeBatch,
  type ChangeDetail,
  type ChangeLine,
  type Changes,
  type StatusEvent,
  type Version,
  errorText,
} from './api'
import PageHeader from './PageHeader'
import Select from './Select'
import { DATE_LOCALE, LOCALE } from './locale'

// The round's change log for controllers: one entry per change batch (a save, a paste, an undo,
// a carry-over, a recalculation, a change of investments), newest first, opened to its lines; and the cost centers' status
// changes (submitted, recalled, approved, rejected, reopened), newest first.

type Kind = 'all' | 'entered' | 'calculated'
type Sheet = ChangeBatch['sheets'][number]
type Source = ChangeBatch['sources'][number]

const TIME = new Intl.DateTimeFormat(DATE_LOCALE, { hour: '2-digit', minute: '2-digit' })
const DAY = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short' })
const DAY_YEAR = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', year: 'numeric' })
const AGO = new Intl.RelativeTimeFormat(LOCALE, { numeric: 'auto' })

/** "Just now", "12 minutes ago", then "Today, 14:02", "Yesterday, 14:02", "18 Nov, 19:09";
 * a year before this one with the year. The exact time is the cell's tooltip. */
function when(at: Date, now: Date): string {
  const minutes = Math.floor((now.getTime() - at.getTime()) / 60_000)
  if (minutes < 1) return t`Just now`
  if (minutes < 60) return AGO.format(-minutes, 'minute')
  const days = Math.round(
    (new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() -
      new Date(at.getFullYear(), at.getMonth(), at.getDate()).getTime()) /
      86_400_000,
  )
  const day = days === 0 ? t`Today` : days === 1 ? t`Yesterday` : (at.getFullYear() === now.getFullYear() ? DAY : DAY_YEAR).format(at)
  return `${day}, ${TIME.format(at)}`
}
const MONTH = new Intl.DateTimeFormat(LOCALE, { month: 'short', timeZone: 'UTC' })
const SHEET_LABEL: Record<Sheet, string> = { costs: t`Costs`, capacity: t`Capacity`, workforce: t`Workforce`, investments: t`Investments` }
const SOURCE_LABEL: Record<Source, string> = {
  plan: t`Entered`,
  personnel: t`Personnel costs`,
  forwarding: t`Forwarding`,
  credit: t`Credits`,
  confirmation: t`Confirmation`,
}
type FieldChange = ChangeLine['fields'][number]
const FIELD_LABEL: Record<FieldChange['field'], string> = {
  name: t`Name`,
  type: t`Type`,
  priority: t`Priority`,
  start_month: t`Start`,
  status: t`Confirmation`,
  project: t`Project`,
  cost_center: t`Cost center`,
  cash_out: t`Cash out`,
  carried: t`Taken over`,
}
const MONTH_YEAR = new Intl.DateTimeFormat(LOCALE, { month: 'short', year: 'numeric', timeZone: 'UTC' })

/** One field of an investment as it was and is: "Start Mar 2026 → Apr 2026". */
function fieldText(f: FieldChange): string {
  const shown = (v: string | null) => {
    if (v === null) return '—'
    if (f.field === 'cash_out') return detail(v)
    if (f.field === 'start_month') return MONTH_YEAR.format(new Date(v))
    return v
  }
  return `${FIELD_LABEL[f.field]} ${shown(f.before)} → ${shown(f.after)}`
}
const KINDS: [Kind, string][] = [
  ['all', t`All`],
  ['entered', t`Entered`],
  ['calculated', t`Calculated`],
]

/** "Jan–Mar, Jun": the changed months, runs joined. */
function monthsText(months: string[]): string {
  const index = (m: string) => Number(m.slice(0, 4)) * 12 + Number(m.slice(5, 7))
  const runs: string[][] = []
  for (const m of months) {
    const run = runs.at(-1)
    if (run && index(m) === index(run.at(-1)!) + 1) run.push(m)
    else runs.push([m])
  }
  const name = (m: string) => MONTH.format(new Date(m))
  return runs.map((r) => (r.length === 1 ? name(r[0]) : `${name(r[0])}–${name(r.at(-1)!)}`)).join(', ')
}

function value(v: string | null, unit: ChangeLine['unit'], sheet?: Sheet): string {
  if (v === null) return sheet === 'investments' ? '—' : t`blank`
  return unit === 'amount' ? detail(v) : formatNumber(v)
}

function difference(line: ChangeLine): string {
  if (line.before === null || line.after === null) return ''
  const cents = toCents(line.after) - toCents(line.before)
  if (cents === 0n) return '±0'
  const text = value(fromCents(cents), line.unit)
  return cents > 0n ? `+${text}` : text
}

function without<T>(record: Record<string, T>, key: string): Record<string, T> {
  const rest = { ...record }
  delete rest[key]
  return rest
}

export default function ChangeLogPage({ version, round }: { version: string; round: Version | undefined }) {
  const [kind, setKind] = useState<Kind>('all')
  const [sheet, setSheet] = useState<Sheet | ''>('')
  const [actor, setActor] = useState('')
  const [costCenter, setCostCenter] = useState('')
  const [page, setPage] = useState<Changes | null>(null)
  const [batches, setBatches] = useState<ChangeBatch[]>([])
  const [open, setOpen] = useState<Record<string, ChangeDetail | 'loading'>>({})
  const [error, setError] = useState<string | null>(null)
  const [olderLoading, setOlderLoading] = useState(false)
  const [now, setNow] = useState(() => new Date())
  const [view, setView] = useState<'values' | 'status'>('values')
  const [events, setEvents] = useState<StatusEvent[] | null>(null)

  useEffect(() => {
    api.statusChanges(version).then(setEvents, (e: unknown) => setError(errorText(e)))
  }, [version])

  const latest = useLatest()
  const fetchPage = useCallback(
    (cursor: string | null) =>
      latest(api.changes(version, { kind, sheet: sheet || null, actor: actor || null, cost_center: costCenter || null, cursor })).then(
        (p) => {
          setNow(new Date())
          setPage(p)
          setBatches((before) => (cursor ? [...before, ...p.batches] : p.batches))
          if (!cursor) setOpen({})
          setError(null)
          // Here, not when the older page's request ends: one superseded by a new filter never
          // settles (useLatest), and the newest load always does.
          setOlderLoading(false)
        },
        (e: unknown) => {
          setError(errorText(e))
          setOlderLoading(false)
        },
      ),
    [version, kind, sheet, actor, costCenter, latest],
  )

  useEffect(() => {
    void fetchPage(null)
  }, [fetchPage])

  function older(cursor: string) {
    setOlderLoading(true)
    void fetchPage(cursor)
  }

  function toggle(b: ChangeBatch) {
    if (open[b.batch_id]) {
      setOpen((o) => without(o, b.batch_id))
      return
    }
    setOpen((o) => ({ ...o, [b.batch_id]: 'loading' }))
    api.changeBatch(version, b.batch_id, costCenter || null).then(
      (d) => setOpen((o) => ({ ...o, [b.batch_id]: d })),
      (e: unknown) => {
        setError(errorText(e))
        setOpen((o) => without(o, b.batch_id))
      },
    )
  }

  const filtered = sheet !== '' || actor !== '' || costCenter !== ''
  // The filters' choices: whoever and wherever changed values or a status.
  const users = new Map((page?.users ?? []).map((u) => [u.login, u.name]))
  const costCenters = new Map((page?.cost_centers ?? []).map((c) => [c.code, c.name]))
  for (const e of events ?? []) {
    if (e.login && !users.has(e.login)) users.set(e.login, e.by)
    if (!costCenters.has(e.cost_center)) costCenters.set(e.cost_center, e.cost_center_name)
  }
  const shownEvents = (events ?? []).filter(
    (e) => (actor === '' || e.login === actor) && (costCenter === '' || e.cost_center === costCenter),
  )
  return (
    <div className="page">
      <PageHeader
        eyebrow={t`Log · ${{ round: round?.name ?? version }}`}
        title={t`Change log`}
        sub={
          view === 'values' ? t`Changes of plan values, hours and FTE in this round.` : t`Status changes of the cost centers in this round.`
        }
        tabs={
          <div className="seg" role="group" aria-label={t`Show`}>
            {KINDS.map(([k, label]) => (
              <button
                key={k}
                type="button"
                aria-pressed={view === 'values' && kind === k}
                onClick={() => {
                  setView('values')
                  setKind(k)
                }}
              >
                {label}
                <span className="count">{page?.counts[k] ?? 0}</span>
              </button>
            ))}
            <button type="button" aria-pressed={view === 'status'} onClick={() => setView('status')}>
              {t`Status changes`}
              <span className="count">{events?.length ?? 0}</span>
            </button>
          </div>
        }
      />

      <div className="cl-filters">
        {view === 'values' && (
          <Select<Sheet | ''>
            variant="pill"
            label={t`Sheet`}
            value={sheet}
            options={[
              { value: '', label: t`All sheets` },
              ...(Object.keys(SHEET_LABEL) as Sheet[]).map((s) => ({ value: s, label: SHEET_LABEL[s] })),
            ]}
            onChange={setSheet}
          />
        )}
        <Select
          variant="pill"
          label={t`User`}
          value={actor}
          searchable
          options={[{ value: '', label: t`Everyone` }, ...[...users].map(([login, name]) => ({ value: login, label: name, hint: login }))]}
          onChange={setActor}
        />
        <Select
          variant="pill"
          label={t`Cost center`}
          value={costCenter}
          searchable
          options={[
            { value: '', label: t`All cost centers` },
            ...[...costCenters].sort(([a], [b]) => a.localeCompare(b)).map(([code, name]) => ({ value: code, label: `${code} ${name}` })),
          ]}
          onChange={setCostCenter}
        />
        {filtered && (
          <button
            type="button"
            className="su-btn ghost sm"
            onClick={() => {
              setSheet('')
              setActor('')
              setCostCenter('')
            }}
          >
            {t`Clear filters`}
          </button>
        )}
      </div>

      {error && <div className="su-note error st-gap">{error}</div>}

      {view === 'status' && (
        <StatusChanges events={shownEvents} loaded={events !== null} filtered={actor !== '' || costCenter !== ''} now={now} />
      )}

      <div className="tbl-card" hidden={view !== 'values'}>
        <div className="tbl-scroll">
          <table className="tbl cl-tbl">
            <thead>
              <tr>
                <th>{t`When`}</th>
                <th>{t`Who`}</th>
                <th>{t`Change`}</th>
                <th>{t`Cost centers`}</th>
                <th className="num">{t`Cells`}</th>
                <th aria-label={t`Open`} />
              </tr>
            </thead>
            <tbody>
              {batches.map((b) => {
                const shown = open[b.batch_id]
                return (
                  <Fragment key={b.batch_id}>
                    <tr className={`cl-row${shown ? ' open' : ''}`} onClick={() => toggle(b)}>
                      <td className="muted cl-when" title={new Date(b.at).toLocaleString(DATE_LOCALE)}>
                        {when(new Date(b.at), now)}
                      </td>
                      <td title={b.actor.login}>{b.actor.name}</td>
                      <td>
                        <span className="cl-tags">
                          {b.calculated && <span className="su-pill submitted">{t`Calculated`}</span>}
                          {(b.sheets.length > 1 || b.sheets[0] !== 'costs' ? b.sheets : []).map((s) => (
                            <span key={s} className="su-pill neutral">
                              {SHEET_LABEL[s]}
                            </span>
                          ))}
                          {b.sources
                            .filter((s) => s !== 'plan')
                            .map((s) => (
                              <span key={s} className="su-pill neutral">
                                {SOURCE_LABEL[s]}
                              </span>
                            ))}
                          {b.cleared > 0 && (
                            <span className="su-pill overdue-soft">
                              {b.cleared === b.cells ? t`Cleared` : plural({ count: b.cleared }, { one: '# cleared', other: '# cleared' })}
                            </span>
                          )}
                        </span>
                      </td>
                      <td>
                        {b.cost_center_count === 1 ? (
                          <span>
                            <span className="code">{b.cost_centers[0].code}</span>
                            {b.cost_centers[0].name}
                          </span>
                        ) : (
                          <span title={b.cost_centers.map((c) => `${c.code} ${c.name}`).join('\n')}>
                            {b.cost_centers.map((c) => c.code).join(', ')}
                            {b.cost_center_count > b.cost_centers.length && (
                              <span className="muted">
                                {' '}
                                {plural({ count: b.cost_center_count - b.cost_centers.length }, { one: '+# more', other: '+# more' })}
                              </span>
                            )}
                          </span>
                        )}
                      </td>
                      <td className="num">{shownNumber(b.cells)}</td>
                      <td className="right">
                        <button
                          type="button"
                          className="tbl-open cl-chevron"
                          aria-expanded={!!shown}
                          aria-label={shown ? t`Hide the cells` : t`Show the cells`}
                          onClick={(e) => {
                            e.stopPropagation()
                            toggle(b)
                          }}
                        >
                          ›
                        </button>
                      </td>
                    </tr>
                    {shown && (
                      <tr className="cl-detail">
                        <td colSpan={6}>
                          {shown === 'loading' ? (
                            <span className="muted">{t`Loading…`}</span>
                          ) : (
                            <Lines lines={shown.lines} total={shown.total_lines} />
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                )
              })}
              {batches.length === 0 && page !== null && (
                <tr>
                  <td colSpan={6} className="st-empty">
                    {filtered || kind !== 'all' ? t`No changes match the filters.` : t`Nothing has changed in this round yet.`}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
      {view === 'values' && page?.cursor && (
        <div className="cl-more">
          <button type="button" className="su-btn" disabled={olderLoading} onClick={() => older(page.cursor!)}>
            {olderLoading ? t`Loading…` : t`Show older changes`}
          </button>
        </div>
      )}
    </div>
  )
}

function Lines({ lines, total }: { lines: ChangeLine[]; total: number }) {
  return (
    <>
      <table className="cl-lines">
        <thead>
          <tr>
            <th>{t`Cost center`}</th>
            <th>{t`Line`}</th>
            <th>{t`Months`}</th>
            <th className="num">{t`Before`}</th>
            <th className="num">{t`After`}</th>
            <th className="num">{t`Change`}</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((l, i) => (
            <tr key={i}>
              <td>
                <span className="code">{l.cost_center.code}</span>
                {l.cost_center.name}
              </td>
              <td>
                <span className="code">{l.code}</span>
                {l.name}
                {(l.sheet === 'capacity' || l.sheet === 'workforce') && (
                  <span className="cl-unit">{l.unit === 'hours' ? 'hours' : l.unit === 'fte' ? 'FTE' : 'heads'}</span>
                )}
                {l.sheet === 'investments' && <span className="cl-unit">{t`investment`}</span>}
                {l.source !== 'plan' && <span className="cl-unit">{SOURCE_LABEL[l.source]}</span>}
                {l.fields.length > 0 && <div className="cl-fields">{l.fields.map(fieldText).join(' · ')}</div>}
              </td>
              <td className="muted">{monthsText(l.months)}</td>
              <td className={`num${l.before === null ? ' muted' : ''}`}>{value(l.before, l.unit, l.sheet)}</td>
              <td className={`num${l.after === null ? ' muted' : ''}`}>{value(l.after, l.unit, l.sheet)}</td>
              <td className="num">{difference(l)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {total > lines.length && (
        <p className="muted cl-cut">{t`The first ${{ count: shownNumber(lines.length) }} of ${{ total: shownNumber(total) }} lines.`}</p>
      )}
    </>
  )
}

function StatusChanges({ events, loaded, filtered, now }: { events: StatusEvent[]; loaded: boolean; filtered: boolean; now: Date }) {
  return (
    <div className="tbl-card">
      <div className="tbl-scroll">
        <table className="tbl cl-tbl">
          <thead>
            <tr>
              <th>{t`When`}</th>
              <th>{t`Who`}</th>
              <th>{t`Change`}</th>
              <th>{t`Cost center`}</th>
              <th>{t`Comment`}</th>
            </tr>
          </thead>
          <tbody>
            {events.map((e, i) => (
              <tr key={i}>
                <td className="muted cl-when" title={new Date(e.at).toLocaleString(DATE_LOCALE)}>
                  {when(new Date(e.at), now)}
                </td>
                <td title={e.login ?? undefined}>{e.by}</td>
                <td>
                  <span className={`su-pill ${EVENT_TONE[e.kind]}`}>{EVENT_LABEL[e.kind]}</span>
                </td>
                <td>
                  <span className="code">{e.cost_center}</span>
                  {e.cost_center_name}
                </td>
                <td className="muted">{e.comment}</td>
              </tr>
            ))}
            {events.length === 0 && loaded && (
              <tr>
                <td colSpan={5} className="st-empty">
                  {filtered ? t`No status changes match the filters.` : t`No cost center has changed its status in this round yet.`}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

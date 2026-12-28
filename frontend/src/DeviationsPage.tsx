import { plural, t } from '@lingui/core/macro'
import { useCallback, useEffect, useState } from 'react'
import { useLatest } from './latest'
import { display, parseNumber } from './amounts'
import {
  api,
  deviationsUrl,
  HttpError,
  STATUS_LABEL,
  type Deviation,
  type DeviationQuery,
  type Deviations,
  type ReviewAt,
  type Status,
  errorText,
} from './api'
import { FIELD } from './limits'
import NotesPanel from './NotesPanel'
import { useScale } from './numberContext'
import { SheetScale } from './NumberFormat'
import { percentText, tone } from './review'
import ReviewHead from './ReviewHead'
import Select from './Select'
import { PLACEMENT_LABEL } from './totals'

// Deviations (ADR 0037): the node's cost center x account lines against the reference, largest
// deviation first, so a reviewer sees what explains the totals. Each line's notes open beside the
// list: the planner's explanation, or a question to them with an @mention.

const STATUSES: Status[] = ['not_started', 'in_progress', 'submitted', 'approved']
const SHOWN = 300 // rows drawn at first; the rest on request
const FIRST: DeviationQuery = { by: 'account', sort: 'amount', min_amount: '', min_percent: '', line: '', group: '', status: '' }

export default function DeviationsPage({
  version,
  at,
  onAt,
  onOpenSheet,
}: {
  version: string
  at: ReviewAt
  onAt: (at: ReviewAt) => void
  onOpenSheet: (costCenter: string, account?: string) => void
}) {
  useScale()
  const [query, setQuery] = useState<DeviationQuery>(FIRST)
  // Thresholds as typed; applied when the field is left or Enter is pressed.
  const [typed, setTyped] = useState({ min_amount: '', min_percent: '' })
  const [data, setData] = useState<Deviations | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [all, setAll] = useState(false)
  const [notesFor, setNotesFor] = useState<Deviation | null>(null)
  const [groups, setGroups] = useState<{ code: string; name: string }[]>([])
  const latest = useLatest()
  const latestGroups = useLatest()

  const load = useCallback(() => {
    latest(api.deviations(version, at, query)).then(
      (d) => {
        setData(d)
        setError(null)
      },
      (e: unknown) => {
        if (e instanceof HttpError && e.status === 404 && at.node) onAt({ ...at, node: null })
        else setError(errorText(e))
      },
    )
  }, [version, at, query, onAt, latest])
  useEffect(load, [load])

  // The groups to filter by: those of the unfiltered lines, so the list never offers an empty one.
  useEffect(() => {
    latestGroups(api.deviations(version, at, { ...FIRST, by: 'group' })).then(
      (d) => {
        const seen = new Map(d.lines.map((x) => [x.group_code, x.group_name]))
        setGroups([...seen].map(([code, name]) => ({ code, name })).sort((a, b) => a.code.localeCompare(b.code)))
      },
      () => setGroups([]),
    )
  }, [version, at, latestGroups])

  if (!data) return error ? <div className="su-note error">{error}</div> : null
  const ref = data.reference
  const refLabel = ref === null ? t`Reference` : data.comparisons[ref].label
  const set = (patch: Partial<DeviationQuery>) => {
    setAll(false)
    setQuery({ ...query, ...patch })
  }
  // In the user's number format (1'000 or 2,5); sent in plain decimals, a text that doesn't read
  // as a number as typed, for the server to refuse.
  const plain = (v: string) => (v.trim() ? (parseNumber(v) ?? v) : '')
  const apply = () => set({ min_amount: plain(typed.min_amount), min_percent: plain(typed.min_percent) })
  const lines = all ? data.lines : data.lines.slice(0, SHOWN)
  const amount = (v: string | null) => display(v)
  const byGroup = data.by === 'group'

  return (
    <div className="su rv">
      <ReviewHead
        eyebrow={t`Deviations`}
        node={data.node}
        nodes={data.nodes}
        comparisons={data.comparisons}
        reference={ref}
        at={{ ...at, node: data.node.code }}
        onAt={onAt}
        sub={t`${{ count: data.lines.length }} of ${{ total: data.total }} lines`}
        actions={
          <>
            <SheetScale />
            <a className="su-btn" href={deviationsUrl(version, { ...at, node: data.node.code }, query, true)} download>
              {t`Export`}
            </a>
          </>
        }
        tabs={
          <div className="rv-tabs">
            <div className="seg" role="group" aria-label={t`Lines`}>
              <button type="button" aria-pressed={!byGroup} onClick={() => set({ by: 'account' })}>
                {t`Accounts`}
              </button>
              <button type="button" aria-pressed={byGroup} onClick={() => set({ by: 'group' })}>
                {t`Account groups`}
              </button>
            </div>
            <div className="seg" role="group" aria-label={t`Sort`}>
              <button type="button" aria-pressed={query.sort === 'amount'} onClick={() => set({ sort: 'amount' })}>
                {t`By amount`}
              </button>
              <button type="button" aria-pressed={query.sort === 'percent'} onClick={() => set({ sort: 'percent' })}>
                {t`By percent`}
              </button>
            </div>
          </div>
        }
      />
      <p className="su-hint rv-hint">{t`Lines of the cost centers you read, largest deviation first.`}</p>
      <div className="rv-filters">
        <label className="rv-filter">
          <span>{t`Deviation at least`}</span>
          <input
            maxLength={FIELD.search}
            className="su-input"
            inputMode="decimal"
            value={typed.min_amount}
            onChange={(e) => setTyped({ ...typed, min_amount: e.target.value })}
            onBlur={apply}
            onKeyDown={(e) => e.key === 'Enter' && apply()}
            placeholder="0"
          />
        </label>
        <label className="rv-filter">
          <span>{t`or %`}</span>
          <input
            maxLength={FIELD.search}
            className="su-input rv-narrow"
            inputMode="decimal"
            value={typed.min_percent}
            onChange={(e) => setTyped({ ...typed, min_percent: e.target.value })}
            onBlur={apply}
            onKeyDown={(e) => e.key === 'Enter' && apply()}
            placeholder="0"
          />
        </label>
        <Select
          className="rv-pick-filter"
          label={t`Total line`}
          value={query.line}
          placeholder={t`Every total line`}
          options={[
            { value: '', label: t`Every total line` },
            ...Object.entries(PLACEMENT_LABEL)
              .filter(([value]) => value !== 'forwarding')
              .map(([value, label]) => ({ value, label })),
          ]}
          onChange={(line) => set({ line })}
        />
        <Select
          className="rv-pick-filter"
          label={t`Account group`}
          value={query.group}
          placeholder={t`Every account group`}
          searchable
          options={[{ value: '', label: t`Every account group` }, ...groups.map((g) => ({ value: g.code, label: g.name, hint: g.code }))]}
          onChange={(group) => set({ group })}
        />
        <Select
          className="rv-pick-filter"
          label={t`Status`}
          value={query.status}
          placeholder={t`Every status`}
          options={[
            { value: '', label: t`Every status` },
            ...STATUSES.map((s) => ({ value: s, label: STATUS_LABEL[s], dot: `su-dot ${s}` })),
          ]}
          onChange={(status) => set({ status })}
        />
      </div>
      {error && <div className="su-note error">{error}</div>}
      <div className="rv-layout">
        <div className="su-card rv-card" key={data.node.code}>
          <div className="rv-scroll">
            <table className="tbl rv-table rv-list">
              <thead>
                <tr>
                  <th>{t`Cost center`}</th>
                  <th>{byGroup ? t`Account group` : t`Account`}</th>
                  <th className="num rv-cmp">{refLabel}</th>
                  <th className="num rv-plan">{t`Plan`}</th>
                  <th className="num rv-dev">{t`Deviation`}</th>
                  <th className="num rv-pct">%</th>
                  {!byGroup && <th className="rv-notes-col">{t`Notes`}</th>}
                </tr>
              </thead>
              <tbody>
                {lines.map((x) => {
                  const key = `${x.cost_center_code}:${x.code}`
                  const open = notesFor && `${notesFor.cost_center_code}:${notesFor.code}` === key
                  return (
                    <tr key={key} className={open ? 'rv-picked' : undefined}>
                      <td>
                        <button
                          type="button"
                          className="rv-cc"
                          title={t`Open its sheet`}
                          onClick={() => onOpenSheet(x.cost_center_code, byGroup ? undefined : x.code)}
                        >
                          <span className="pl-code">{x.cost_center_code}</span>
                          {x.cost_center_name}
                        </button>
                        <span className="rv-status rv-status-sm" title={STATUS_LABEL[x.status]}>
                          <i className={`su-dot ${x.status}`} />
                        </span>
                      </td>
                      <td className="rv-name">
                        {!byGroup && <span className="pl-code">{x.code}</span>}
                        {x.name}
                        {x.hidden_small && (
                          <span
                            className="rv-flag small"
                            title={t`Plan excludes hidden small-group personnel costs until HR charges them elsewhere.`}
                          >
                            {t`Small group hidden`}
                          </span>
                        )}
                      </td>
                      <td className="num rv-cmp">{amount(x.reference)}</td>
                      <td className="num rv-plan">{amount(x.plan)}</td>
                      <td className={`num rv-dev ${tone(x.deviation)}`}>{amount(x.deviation)}</td>
                      <td className={`num rv-pct ${tone(x.deviation)}`}>
                        {x.flag ? (
                          <span className={`rv-flag ${x.flag}`}>{x.flag === 'new' ? t`New` : t`Dropped`}</span>
                        ) : (
                          percentText(x.percent)
                        )}
                      </td>
                      {!byGroup && (
                        <td className="rv-notes-col">
                          <button
                            type="button"
                            className={`rv-notes${x.notes_open ? ' open' : ''}`}
                            aria-label={t`Notes on ${{ cost_center_code: x.cost_center_code }} ${{ code: x.code }}`}
                            onClick={() => setNotesFor(x)}
                          >
                            {x.notes_open
                              ? plural({ count: x.notes_open }, { one: '# open', other: '# open' })
                              : x.notes_resolved
                                ? plural({ count: x.notes_resolved }, { one: '# resolved', other: '# resolved' })
                                : t`Ask`}
                          </button>
                        </td>
                      )}
                    </tr>
                  )
                })}
                {lines.length === 0 && (
                  <tr>
                    <td colSpan={7} className="su-empty">
                      {t`No line matches.`}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          {!all && data.lines.length > SHOWN && (
            <div className="rv-more">
              <button type="button" className="su-btn sm" onClick={() => setAll(true)}>
                {t`Show all ${{ count: data.lines.length }} lines`}
              </button>
            </div>
          )}
        </div>
        {notesFor && (
          <NotesPanel
            key={`${notesFor.cost_center_code}/${notesFor.code}`}
            version={version}
            line={{ module: 'cost_center', cost_center: notesFor.cost_center_code, account: notesFor.code }}
            title={`${notesFor.code} ${notesFor.name}`}
            sub={`${notesFor.cost_center_code} ${notesFor.cost_center_name}`}
            onChanged={load}
            onClose={() => setNotesFor(null)}
          />
        )}
      </div>
    </div>
  )
}

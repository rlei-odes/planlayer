import { plural, t } from '@lingui/core/macro'
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { useLatest } from './latest'
import { display, numberFormat, sum } from './amounts'
import {
  api,
  HttpError,
  STATUS_LABEL,
  statusCount,
  type Action,
  type Breakdown,
  type NodeOverview,
  type ReviewAt,
  type Status,
  errorText,
} from './api'
import { ApprovalPills, BlockedApprove, type HrReview } from './ApprovalBadges'
import { useBusy } from './busy'
import { FIELD } from './limits'
import { useScale } from './numberContext'
import { SheetScale } from './NumberFormat'
import { percentText, tone } from './review'
import ReviewHead from './ReviewHead'
import { SUM_LINES, TOTAL_LABEL } from './totals'

// The Overview (ADR 0037): the cost center sheet for a hierarchy node, every cost center below it
// that the user reads summed, year totals only, with the deviation from one reference column.
// Clicking a figure opens the cost centers behind it beside the table, for the column clicked,
// with the reviewer's decisions on each. With a single cost center as the node, the decisions
// stand in the page's head.

/** A clicked figure: its row, and its column (an index into the values, the plan last) or the
 * deviation. */
type Picked = { what: Breakdown['what']; code: string; label: string; column: number | 'deviation' }
type Note = { kind: 'ok' | 'error'; text: string }

const ACTION_LABEL: Record<Action, string> = {
  submit: t`Submit`,
  recall: t`Recall`,
  approve: t`Approve`,
  reject: t`Reject`,
  reopen: t`Reopen`,
}
const NEEDS_COMMENT: Action[] = ['reject', 'reopen']

export default function OverviewPage({
  version,
  at,
  onAt,
  onOpenSheet,
  moduleSwitch,
}: {
  version: string
  at: ReviewAt
  onAt: (at: ReviewAt) => void
  onOpenSheet: (costCenter: string) => void
  moduleSwitch?: ReactNode
}) {
  useScale() // re-render when the scale changes
  const [data, setData] = useState<NodeOverview | null>(null)
  const [note, setNote] = useState<Note | null>(null)
  const [picked, setPicked] = useState<Picked | null>(null)
  const latest = useLatest()

  const load = useCallback(() => {
    latest(api.nodeOverview(version, at)).then(
      (o) => setData(o),
      (e: unknown) => {
        // A node the user no longer reads (or another round's): start from the default.
        if (e instanceof HttpError && e.status === 404 && at.node) onAt({ ...at, node: null })
        else setNote({ kind: 'error', text: errorText(e) })
      },
    )
  }, [version, at, onAt, latest])
  useEffect(load, [load])

  if (!data) return note ? <div className="su-note error">{note.text}</div> : null
  const shown = numberFormat()
  const amount = (v: string | null) => display(v, shown)
  const ref = data.reference
  const planLabel = `${data.version_kind === 'forecast' ? t`Forecast` : t`Plan`} ${data.fiscal_year}`
  const labels = [...data.comparisons.map((c) => c.label), planLabel]
  const statuses = (Object.entries(data.by_status) as [Status, number][]).filter(([, n]) => n > 0)

  const cells = (values: (string | null)[], deviation: string | null, percent: string | null, row: Omit<Picked, 'column'>) => {
    const on = (column: Picked['column']) =>
      picked?.what === row.what && picked.code === row.code && picked.column === column ? ' rv-on' : ''
    return (
      <>
        {values.map((v, i) => (
          <td
            key={i}
            className={`num rv-pick${i < values.length - 1 ? ' rv-cmp' : ' rv-plan'}${i === ref ? ' rv-ref' : ''}${on(i)}`}
            onClick={() => setPicked({ ...row, column: i })}
          >
            <button
              type="button"
              className="tbl-open"
              aria-pressed={!!on(i)}
              onClick={(e) => {
                e.stopPropagation()
                setPicked({ ...row, column: i })
              }}
            >
              {amount(v)}
            </button>
          </td>
        ))}
        {ref !== null && (
          <>
            <td
              className={`num rv-pick rv-dev ${tone(deviation)}${on('deviation')}`}
              onClick={() => setPicked({ ...row, column: 'deviation' })}
            >
              <button
                type="button"
                className="tbl-open"
                aria-pressed={!!on('deviation')}
                onClick={(e) => {
                  e.stopPropagation()
                  setPicked({ ...row, column: 'deviation' })
                }}
              >
                {amount(deviation)}
              </button>
            </td>
            <td className={`num rv-pct ${tone(deviation)}`}>{percentText(percent)}</td>
          </>
        )}
      </>
    )
  }
  const isPicked = (what: Picked['what'], code: string) => picked?.what === what && picked.code === code
  const single = !data.node.is_group

  return (
    <div className="su rv rv-ov">
      <ReviewHead
        eyebrow={t`Overview · ${{ version_name: data.version_name }}`}
        node={data.node}
        nodes={data.nodes}
        comparisons={data.comparisons}
        reference={ref}
        at={{ ...at, node: data.node.code }}
        onAt={(next) => {
          setPicked(null)
          onAt(next)
        }}
        sub={
          single && data.status ? (
            <span className="rv-count first">
              <i className={`su-dot ${data.status}`} />
              {STATUS_LABEL[data.status]}
            </span>
          ) : (
            <>
              {plural({ count: data.cost_centers }, { one: '# cost center', other: '# cost centers' })}
              {statuses.map(([s, n]) => (
                <span key={s} className="rv-count">
                  <i className={`su-dot ${s}`} />
                  {statusCount(s, n)}
                </span>
              ))}
            </>
          )
        }
        actions={
          <>
            {moduleSwitch}
            {single && (
              <Decisions
                key={data.node.code}
                cc={data.node.code}
                act={(action, comment) => api.act(version, { action, cost_centers: [data.node.code], comment })}
                actions={data.actions ?? []}
                hrReview={data.hr_review}
                smallGroups={data.small_groups}
                onDone={(text) => {
                  setNote({ kind: 'ok', text })
                  load()
                }}
                onError={(text) => setNote({ kind: 'error', text })}
              />
            )}
            <SheetScale />
          </>
        }
      />
      <p className="su-hint rv-hint">{t`Totals of the cost centers you read.`}</p>
      {(data.hidden_small ?? 0) > 0 && (
        <div className="su-note rv-note">
          {plural(data.hidden_small ?? 0, {
            one: 'Plan totals exclude hidden small-group personnel costs on # cost center until HR charges them elsewhere.',
            other: 'Plan totals exclude hidden small-group personnel costs on # cost centers until HR charges them elsewhere.',
          })}
        </div>
      )}
      {note && <div className={`su-note ${note.kind} rv-note`}>{note.text}</div>}
      <div className="rv-layout">
        <div className="su-card rv-card" key={data.node.code}>
          <div className="rv-scroll">
            <table className="tbl rv-table">
              <thead>
                <tr>
                  <th className="rv-name-col">{t`Account`}</th>
                  {data.comparisons.map((c, i) => (
                    <th key={i} className={`num rv-cmp${i === ref ? ' rv-ref' : ''}`} title={c.note ?? undefined}>
                      {c.label}
                    </th>
                  ))}
                  <th className="num rv-plan">{planLabel}</th>
                  {ref !== null && (
                    <>
                      <th className="num rv-dev">{t`Deviation`}</th>
                      <th className="num rv-pct">%</th>
                    </>
                  )}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((r) => (
                  <tr
                    key={`${r.kind}:${r.code}`}
                    className={`${r.kind === 'group' ? 'rv-group' : ''}${isPicked(r.kind, r.code) ? ' rv-picked' : ''}`}
                  >
                    <td className="rv-name" title={r.kind === 'account' ? `${r.code} ${r.name}` : r.name}>
                      {r.kind === 'account' && <span className="pl-code">{r.code}</span>}
                      {r.name}
                      {r.hidden_small && (
                        <span
                          className="rv-flag small"
                          title={t`Excludes hidden small-group personnel costs until HR charges them elsewhere.`}
                        >
                          {t`Small group hidden`}
                        </span>
                      )}
                    </td>
                    {cells(r.values, r.deviation, r.percent, {
                      what: r.kind,
                      code: r.code,
                      label: r.kind === 'account' ? `${r.code} ${r.name}` : r.name,
                    })}
                  </tr>
                ))}
                {data.rows.length === 0 && (
                  <tr>
                    <td colSpan={data.comparisons.length + 4} className="su-empty">
                      {t`No values below this node.`}
                    </td>
                  </tr>
                )}
                {data.totals.map((x, i) => (
                  <tr
                    key={x.line}
                    className={`rv-tot${SUM_LINES.has(x.line) ? ' rv-tot-sum' : ''}${i === 0 ? ' rv-tot-first' : ''}${isPicked('total', x.line) ? ' rv-picked' : ''}`}
                  >
                    <td className="rv-name">
                      {TOTAL_LABEL[x.line]}
                      {x.hidden_small && (
                        <span
                          className="rv-flag small"
                          title={t`Excludes hidden small-group personnel costs until HR charges them elsewhere.`}
                        >
                          {t`Small group hidden`}
                        </span>
                      )}
                    </td>
                    {cells(x.values, x.deviation, x.percent, { what: 'total', code: x.line, label: TOTAL_LABEL[x.line] })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        {picked && (
          <BreakdownPanel
            key={`${picked.what}:${picked.code}:${data.node.code}:${ref}`}
            version={version}
            node={data.node.code}
            reference={ref}
            picked={picked}
            labels={labels}
            onOpenSheet={onOpenSheet}
            onChanged={load}
            onClose={() => setPicked(null)}
          />
        )}
      </div>
    </div>
  )
}

/** The reviewer's decisions on one cost center, or an entity's sales: approve at once; reject
 * and reopen ask why first, since the planner sees the comment. ``act`` takes the decision. */
export function Decisions({
  cc,
  actions,
  hrReview,
  smallGroups,
  act,
  onDone,
  onError,
}: {
  cc: string
  actions: Action[]
  hrReview?: HrReview | null
  smallGroups?: number
  act: (action: Action, comment: string | null) => Promise<unknown>
  onDone: (text: string) => void
  onError: (text: string) => void
}) {
  const [pending, setPending] = useState<Action | null>(null)
  const [comment, setComment] = useState('')
  const { busy, lock } = useBusy()

  function run(action: Action, text: string | null) {
    void lock(async () => {
      try {
        await act(action, text)
        setPending(null)
        setComment('')
        onDone(`${ACTION_LABEL[action]}: ${cc}.`)
      } catch (e) {
        onError(errorText(e))
      }
    })
  }

  const hasPills = !!hrReview || (smallGroups ?? 0) > 0
  if (actions.length === 0 && !hasPills) return null
  if (pending)
    return (
      <form
        className="rv-decide"
        onSubmit={(e) => {
          e.preventDefault()
          run(pending, comment)
        }}
      >
        <input
          maxLength={FIELD.comment}
          className="su-input"
          value={comment}
          autoFocus
          disabled={busy}
          onChange={(e) => setComment(e.target.value)}
          placeholder={t`Why? The planner sees this comment.`}
          aria-label={`${ACTION_LABEL[pending]} ${cc}: ${t`comment`}`}
        />
        <button type="submit" className="su-btn primary sm" disabled={busy || !comment.trim()}>
          {ACTION_LABEL[pending]}
        </button>
        <button type="button" className="su-btn ghost sm" disabled={busy} onClick={() => setPending(null)}>
          {t`Cancel`}
        </button>
      </form>
    )
  return (
    <span className="rv-decide">
      <ApprovalPills hrReview={hrReview} smallGroups={smallGroups} />
      <BlockedApprove actions={actions} hrReview={hrReview} smallGroups={smallGroups} />
      {actions.map((action) => (
        <button
          key={action}
          type="button"
          className={`su-btn sm${action === 'approve' ? ' primary' : ''}`}
          disabled={busy}
          onClick={() => (NEEDS_COMMENT.includes(action) ? setPending(action) : run(action, null))}
        >
          {ACTION_LABEL[action]}
        </button>
      ))}
    </span>
  )
}

function BreakdownPanel({
  version,
  node,
  reference,
  picked,
  labels,
  onOpenSheet,
  onChanged,
  onClose,
}: {
  version: string
  node: string
  reference: number | null
  picked: Picked
  /** Each column's name: the comparison columns, the plan last. */
  labels: string[]
  onOpenSheet: (costCenter: string) => void
  onChanged: () => void
  onClose: () => void
}) {
  const [data, setData] = useState<Breakdown | null>(null)
  const [note, setNote] = useState<Note | null>(null)

  const load = useCallback(() => {
    api
      .breakdown(version, { node, reference }, picked.what, picked.code)
      .then(setData, (e: unknown) => setNote({ kind: 'error', text: errorText(e) }))
  }, [version, node, reference, picked.what, picked.code])
  useEffect(load, [load])

  const plan = labels.length - 1
  const byDeviation = picked.column === 'deviation' || picked.column === plan
  const column = picked.column === 'deviation' ? null : picked.column
  const heading =
    picked.column === 'deviation'
      ? reference === null
        ? t`Deviation from the reference`
        : t`Deviation from ${{ reference: labels[reference] }}`
      : labels[picked.column]
  // The cost centers with a value in the column clicked; for a deviation, in the plan or the
  // reference. Largest first.
  const shares = (data?.shares ?? [])
    .filter((s) =>
      column === null ? s.values[plan] !== null || (reference !== null && s.values[reference] !== null) : s.values[column] !== null,
    )
    .sort((a, b) => {
      const key = (s: Breakdown['shares'][number]) => Math.abs(Number(byDeviation ? (s.deviation ?? 0) : (s.values[column ?? plan] ?? 0)))
      return key(b) - key(a)
    })
  const main = (s: { values: (string | null)[]; deviation: string | null }) => (column === null ? s.deviation : s.values[column])
  const total = {
    values: labels.map((_, i) => sum(shares.map((s) => s.values[i]))),
    deviation: sum(shares.map((s) => s.deviation)),
  }
  const amount = (v: string | null) => display(v)
  const detail = (s: { values: (string | null)[]; deviation: string | null }) => {
    const parts = [t({ message: `Plan ${{ amount: amount(s.values[plan]) || '–' }}`, comment: 'noun: the planned amount' })]
    if (reference !== null) parts.push(`${labels[reference]} ${amount(s.values[reference]) || '–'}`)
    if (column !== null && column !== plan && column !== reference) parts.push(`${labels[column]} ${amount(s.values[column]) || '–'}`)
    return parts.join(' · ')
  }

  return (
    <aside
      className="su-card rv-panel"
      aria-label={t({ message: `Cost centers behind ${{ line: picked.label }}`, comment: 'the cost centers that make up a figure' })}
    >
      <div className="rv-panel-head">
        <div>
          <div className="su-eyebrow">{heading}</div>
          <h3>{picked.label}</h3>
        </div>
        <button type="button" className="su-btn ghost sm" aria-label={t`Close`} onClick={onClose}>
          ✕
        </button>
      </div>
      {note && <div className={`su-note ${note.kind}`}>{note.text}</div>}
      {data && (
        <ul className="rv-shares">
          <li className="rv-share-total">
            <div className="rv-share-row">
              <span>{plural({ count: shares.length }, { one: 'Total · # cost center', other: 'Total · # cost centers' })}</span>
              <span className={`rv-share-dev ${column === null ? tone(total.deviation) : ''}`}>{amount(main(total))}</span>
            </div>
            <div className="rv-share-row rv-share-sub">
              <span>{detail(total)}</span>
            </div>
          </li>
          {shares.map((s) => (
            <li key={s.code}>
              <div className="rv-share-row">
                <button type="button" className="rv-cc" title={t`Open its sheet`} onClick={() => onOpenSheet(s.code)}>
                  <span className="pl-code">{s.code}</span>
                  {s.name}
                </button>
                <span className={`rv-share-dev ${column === null ? tone(s.deviation) : ''}`}>
                  {amount(main(s))}
                  {column === null && s.percent !== null && <span className="rv-sub"> {percentText(s.percent)}</span>}
                </span>
              </div>
              <div className="rv-share-row rv-share-sub">
                <span className="rv-status">
                  <i className={`su-dot ${s.status}`} />
                  {STATUS_LABEL[s.status]}
                </span>
                <span>
                  {detail(s)}
                  {column !== null && reference !== null && s.deviation !== null && (
                    <span className={tone(s.deviation)}> · {t`Deviation ${{ amount: amount(s.deviation) }}`}</span>
                  )}
                </span>
              </div>
              <Decisions
                cc={s.code}
                act={(action, comment) => api.act(version, { action, cost_centers: [s.code], comment })}
                actions={s.actions}
                hrReview={s.hr_review}
                smallGroups={s.small_groups}
                onDone={(text) => {
                  setNote({ kind: 'ok', text })
                  load()
                  onChanged()
                }}
                onError={(text) => setNote({ kind: 'error', text })}
              />
            </li>
          ))}
          {shares.length === 0 && <li className="su-empty">{t`No cost center has a value here.`}</li>}
        </ul>
      )}
    </aside>
  )
}

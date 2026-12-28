import { plural, t } from '@lingui/core/macro'
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { useBusy } from './busy'
import {
  api,
  EVENT_LABEL,
  HttpError,
  STATUS_LABEL,
  type Action,
  type ActionRequest,
  type Me,
  type Overview,
  type ReviewModule,
  type Status,
  type StatusRow,
  errorText,
  statusCount,
} from './api'
import { ApprovalPills, BlockedApprove } from './ApprovalBadges'
import PageHeader from './PageHeader'
import Tile from './Tile'
import { FIELD } from './limits'
import { DATE_LOCALE } from './locale'

// The status page (T-20, ADR 0008): every enabled cost center of the round with its status and
// approver, rolled up per hierarchy node; approve, reject and reopen; the round's status. The
// actions shown are the ones the server says this user may take. With the module *Sales*, the
// entities whose sales the round plans, each with its status (ADR 0043).

type Filter = 'all' | 'mine' | 'submitted' | 'overdue'
type Pending = { request: ActionRequest; label: string }
type Note = { kind: 'ok' | 'error'; text: string }

const STATUSES: Status[] = ['not_started', 'in_progress', 'submitted', 'approved']
const NEEDS_COMMENT: Action[] = ['reject', 'reopen']
const ACTION_LABEL: Record<Action, string> = {
  submit: t`Submit`,
  recall: t`Recall`,
  approve: t`Approve`,
  reject: t`Reject`,
  reopen: t`Reopen`,
}
const PAST: Record<Action, string> = {
  submit: t`Submitted`,
  recall: t`Recalled`,
  approve: t`Approved`,
  reject: t`Rejected`,
  reopen: t`Reopened`,
}
const WHEN = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const SHOWN_EVENTS = 12
const ROUND_OPEN: Record<'setup' | 'open' | 'closed', string> = {
  setup: t`Round in setup`,
  open: t({ message: 'Round open', comment: 'status of a round' }),
  closed: t`Round closed`,
}

/** The status pill's tooltip: who did what when, newest first, with a reject's or reopen's comment. */
function historyText(events: StatusRow['history']): string | undefined {
  if (events.length === 0) return undefined
  const lines = events
    .slice(0, SHOWN_EVENTS)
    .map((e) => `${EVENT_LABEL[e.kind]} · ${e.by} · ${WHEN.format(new Date(e.at))}${e.comment ? `: “${e.comment}”` : ''}`)
  if (events.length > SHOWN_EVENTS) lines.push(t`… ${{ count: events.length - SHOWN_EVENTS }} earlier, in the log`)
  return lines.join('\n')
}

/** Whole days from today to the deadline (YYYY-MM-DD); negative once it has passed. */
function daysUntil(deadline: string, today: Date): number {
  const [y, m, d] = deadline.split('-').map(Number)
  const start = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())
  return Math.round((Date.UTC(y, m - 1, d) - start) / 86_400_000)
}

/** The deadline pill: calm while there's time, amber in the last two weeks, red once overdue. */
function deadlinePill(days: number): { tone: string; text: string } {
  const n = Math.abs(days)

  if (days < 0) return { tone: 'overdue', text: plural(n, { one: 'Overdue by # day', other: 'Overdue by # days' }) }
  if (days === 0) return { tone: 'in_progress', text: t`Due today` }
  return { tone: days <= 14 ? 'in_progress' : 'neutral', text: plural(n, { one: '# day left', other: '# days left' }) }
}

function matches(row: StatusRow, filter: Filter): boolean {
  if (filter === 'overdue') return row.overdue
  if (filter === 'submitted') return row.status === 'submitted'
  if (filter === 'mine') return row.actions.includes('approve')
  return true
}

/** Rows to show: matching cost centers, and the nodes that have one below them. */
function visible(rows: StatusRow[], filter: Filter): StatusRow[] {
  return rows.filter((row, i) => {
    if (row.kind !== 'node') return matches(row, filter)
    for (let j = i + 1; j < rows.length && rows[j].depth > row.depth; j++) {
      if (rows[j].kind !== 'node' && matches(rows[j], filter)) return true
    }
    return false
  })
}

export default function StatusPage({
  version,
  me,
  onRoundChanged,
  module = 'cost_center',
  moduleSwitch,
}: {
  version: string
  me: Me
  onRoundChanged: () => void
  module?: ReviewModule
  moduleSwitch?: ReactNode
}) {
  const sales = module === 'sales'
  const [overview, setOverview] = useState<Overview | null>(null)
  const [filter, setFilter] = useState<Filter>('all')
  const [pending, setPending] = useState<Pending | null>(null)
  const [comment, setComment] = useState('')
  const [note, setNote] = useState<Note | null>(null)
  const [today] = useState(() => new Date())
  const [closing, setClosing] = useState<string | null>(null)

  const load = useCallback(() => {
    const read = sales ? api.salesStatus : api.overview
    read(version).then(setOverview, (e: unknown) => setNote({ kind: 'error', text: errorText(e) }))
  }, [version, sales])

  useEffect(load, [load])

  const { busy, lock } = useBusy()

  const run = (request: ActionRequest) =>
    lock(async () => {
      try {
        const changed = sales
          ? await api.salesAct(version, { action: request.action, entities: request.cost_centers ?? [], comment: request.comment })
          : await api.act(version, request)
        setNote({ kind: 'ok', text: `${PAST[request.action]}: ${changed.join(', ') || t`nothing to change`}.` })
        setPending(null)
        setComment('')
        load()
      } catch (e) {
        setNote({ kind: 'error', text: errorText(e) })
      }
    })

  function start(request: ActionRequest, label: string) {
    if (NEEDS_COMMENT.includes(request.action)) {
      setPending({ request, label })
      setComment('')
    } else void run(request)
  }

  const guard = (task: () => Promise<unknown>, done?: string) =>
    lock(async () => {
      try {
        await task()
        if (done) setNote({ kind: 'ok', text: done })
        load()
      } catch (e) {
        setNote({ kind: 'error', text: errorText(e) })
      }
    })

  if (!overview) return note ? <div className="su-note error">{note.text}</div> : null
  const round = overview.round
  const ROUND_DONE = {
    open: t`Round opened: planners can enter values.`,
    closed: t`Round closed: no edits anywhere.`,
    setup: t`Round back in setup: planners can’t enter values until it opens again.`,
  }
  const setRound = (status: 'open' | 'closed' | 'setup', unapprovedOk = false) =>
    lock(async () => {
      try {
        await api.setRoundStatus(version, status, unapprovedOk)
        setClosing(null)
        setNote({ kind: 'ok', text: ROUND_DONE[status] })
        onRoundChanged()
        load()
      } catch (e) {
        // Cost centers not approved: the server lists them, the controller confirms.
        if (e instanceof HttpError && e.status === 409) setClosing(e.message)
        else setNote({ kind: 'error', text: errorText(e) })
      }
    })

  const centers = overview.rows.filter((r) => r.kind !== 'node')
  const count = (s: Status) => centers.filter((r) => r.status === s).length
  const counts = { all: centers.length, ...Object.fromEntries(STATUSES.map((s) => [s, count(s)])) } as Record<Status | 'all', number>
  const filterCount: Record<Filter, number> = {
    all: centers.length,
    mine: centers.filter((r) => matches(r, 'mine')).length,
    submitted: counts.submitted,
    overdue: centers.filter((r) => r.overdue).length,
  }
  const rows = visible(overview.rows, filter)
  const done = centers.length ? Math.round((counts.approved / centers.length) * 100) : 0
  const due = round.deadline && round.status !== 'closed' ? deadlinePill(daysUntil(round.deadline, today)) : null

  return (
    <div className="su st" aria-busy={busy}>
      <PageHeader
        eyebrow={t`Status`}
        title={round.name}
        sub={`${round.deadline ? t`Deadline ${{ date: round.deadline }}` : t`No deadline`} · ${
          sales
            ? plural({ count: centers.length }, { one: 'Sales of # entity to plan', other: 'Sales of # entities to plan' })
            : plural({ count: centers.length }, { one: '# cost center to plan', other: '# cost centers to plan' })
        }`}
        actions={
          <>
            <span className={`su-pill ${round.status === 'open' ? 'open' : round.status === 'closed' ? 'overdue' : 'in_progress'}`}>
              <i className={`su-dot ${round.status}`} />
              {ROUND_OPEN[round.status]}
            </span>
            {due && (
              <span className={`su-pill ${due.tone}`} title={t`Deadline ${{ date: round.deadline ?? '' }}`}>
                {due.text}
              </span>
            )}
            {me.is_controller && round.status !== 'open' && (
              <button type="button" className="su-btn primary" onClick={() => void setRound('open')}>
                {round.status === 'closed' ? t`Reopen round` : t`Open round`}
              </button>
            )}
            {me.is_controller && round.status === 'open' && counts.all > 0 && counts.not_started === counts.all && (
              <button
                type="button"
                className="su-btn ghost"
                title={t`Nobody has started yet: take the round back to setup`}
                onClick={() => void setRound('setup')}
              >
                {t`Back to setup`}
              </button>
            )}
            {me.is_controller && round.status === 'open' && (
              <button type="button" className="su-btn" onClick={() => void setRound('closed')}>
                {t`Close round`}
              </button>
            )}
          </>
        }
        tabs={
          <>
            {moduleSwitch}
            <div className="seg" role="group" aria-label={t`Show`}>
              {(
                [
                  ['all', t`All`],
                  ['mine', t`Waiting for me`],
                  ['submitted', t`Waiting for approval`],
                  ['overdue', t`Overdue`],
                ] as [Filter, string][]
              ).map(([f, label]) => (
                <button key={f} type="button" aria-pressed={filter === f} onClick={() => setFilter(f)}>
                  {label}
                  <span className="count">{filterCount[f]}</span>
                </button>
              ))}
            </div>
          </>
        }
      />

      <div className="tiles st-summary">
        {STATUSES.map((s) => (
          <Tile key={s} value={counts[s]} label={STATUS_LABEL[s]} dot={s} />
        ))}
        <Tile value={`${done}%`} label={t`approved`} className="st-progress">
          <StatusBar counts={counts} />
        </Tile>
      </div>

      {note && <div className={`su-note ${note.kind} st-gap`}>{note.text}</div>}
      {closing && (
        <div className="su-card st-comment">
          <strong>{t`Close the round?`}</strong>
          <span className="st-confirm-text">{closing.replace(/; close anyway.*$/, '.')}</span>
          <button type="button" className="su-btn ghost" onClick={() => setClosing(null)}>
            {t`Cancel`}
          </button>
          <button type="button" className="su-btn primary" onClick={() => void setRound('closed', true)}>
            {t`Close anyway`}
          </button>
        </div>
      )}
      {pending && (
        <form
          className="su-card st-comment"
          onSubmit={(e) => {
            e.preventDefault()
            void run({ ...pending.request, comment })
          }}
        >
          <strong>{pending.label}</strong>
          <input
            maxLength={FIELD.comment}
            className="su-input"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder={t`Why? The planner sees this comment.`}
            aria-label={t`Comment`}
            autoFocus
            required
          />
          <button type="button" className="su-btn ghost" onClick={() => setPending(null)}>
            {t`Cancel`}
          </button>
          <button type="submit" className="su-btn primary" disabled={!comment.trim()}>
            {ACTION_LABEL[pending.request.action]}
          </button>
        </form>
      )}

      <div className="tbl-card">
        <div className="tbl-scroll">
          <table className="tbl">
            <thead>
              <tr>
                <th>{sales ? t`Entity` : t`Cost center`}</th>
                <th>{t`Status`}</th>
                <th>{t`Approver`}</th>
                <th>{t`Last change`}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.code} className={row.kind === 'node' ? 'node' : undefined}>
                  <td style={{ paddingLeft: 14 + row.depth * 18 }}>
                    {row.kind !== 'node' ? (
                      <div className="st-cc">
                        <span>
                          <span className="code">{row.code}</span>
                          {row.name}
                        </span>
                        {row.kind === 'cost_center' && <span className="st-owner">{row.owner ?? t`no owner`}</span>}
                      </div>
                    ) : (
                      row.name
                    )}
                  </td>
                  <td>
                    {row.kind === 'node' ? (
                      <span className="st-node">
                        <StatusBar counts={row.counts} />
                        <span className="st-node-text">
                          {t`${{ approved: row.counts.approved ?? 0 }}/${{ total: STATUSES.reduce((n, s) => n + (row.counts[s] ?? 0), 0) }} approved`}
                        </span>
                      </span>
                    ) : (
                      row.status && (
                        <span className="btn-row">
                          <span className={`su-pill ${row.status}`} title={historyText(row.history)}>
                            {STATUS_LABEL[row.status]}
                          </span>
                          {row.overdue && <span className="su-pill overdue">{t`Overdue`}</span>}
                          {row.no_approver && (
                            <span
                              className="su-pill overdue-soft"
                              title={`${sales ? t`Its sales approvers and the controllers all plan its sales.` : t`Its approvers and the controllers all plan it.`} ${t`Assign another approver or change its planners under Responsibilities.`}`}
                            >
                              {t`No approver`}
                            </span>
                          )}
                          <ApprovalPills hrReview={row.hr_review} smallGroups={row.small_groups} />
                        </span>
                      )
                    )}
                  </td>
                  <td className="muted">{row.kind !== 'node' && (row.approvers.length ? row.approvers.join(', ') : t`Controller`)}</td>
                  <td className="muted">
                    {row.changed_at && (
                      <span
                        title={`${new Date(row.changed_at).toLocaleString(DATE_LOCALE)}${row.changed_by ? ` · ${row.changed_by}` : ''}`}
                      >
                        {WHEN.format(new Date(row.changed_at))}
                        {/* The name of who made the latest change; the login is in the tooltip. */}
                        {row.changed_by && ` · ${row.history[0]?.by ?? row.changed_by}`}
                      </span>
                    )}
                  </td>
                  <td className="right">
                    <span className="btn-row">
                      <Actions row={row} rows={overview.rows} start={start} />
                      {me.is_controller && row.kind === 'cost_center' && (
                        <button
                          type="button"
                          className="su-btn ghost sm"
                          title={t`Take this cost center out of the round`}
                          onClick={() =>
                            void guard(
                              () => api.setEnabled(version, row.code, false),
                              t`${{ code: row.code }} is no longer planned in this round.`,
                            )
                          }
                        >
                          {t`Disable`}
                        </button>
                      )}
                    </span>
                  </td>
                </tr>
              ))}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={5} className="st-empty">
                    {filter === 'mine'
                      ? t`Nothing is waiting for your approval.`
                      : filter === 'overdue'
                        ? t`Nothing is overdue.`
                        : filter === 'submitted'
                          ? t`Nothing is waiting for approval.`
                          : sales
                            ? t`No entity’s sales are planned in this round.`
                            : t`No cost center is planned in this round.`}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {me.is_controller && !sales && overview.not_planned.length > 0 && (
        <>
          <h3 className="st-h3">{t`Not planned in this round`}</h3>
          <p className="su-hint st-hint">{t`New cost centers from a sync, and disabled ones.`}</p>
          <div className="tbl-card">
            <table className="tbl">
              <tbody>
                {overview.not_planned.map((n) => (
                  <tr key={n.code}>
                    <td>
                      <span className="code">{n.code}</span>
                      {n.name}
                    </td>
                    <td>
                      <span className={`su-pill ${n.reason === 'new' ? 'submitted' : 'neutral'}`}>
                        {n.reason === 'new' ? t`New, not enabled` : t`Disabled`}
                      </span>
                    </td>
                    <td className="right">
                      <button
                        type="button"
                        className="su-btn sm"
                        onClick={() =>
                          void guard(() => api.setEnabled(version, n.code, true), t`${{ code: n.code }} is planned in this round.`)
                        }
                      >
                        {t`Enable`}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}

/** A stacked bar of statuses: not started, in progress, submitted, approved. */
// The bar fills from the left with what is done: approved first, not started last.
const FILL: Status[] = [...STATUSES].reverse()

function StatusBar({ counts }: { counts: Partial<Record<Status, number>> }) {
  const total = STATUSES.reduce((n, s) => n + (counts[s] ?? 0), 0)
  return (
    <span
      className="st-statusbar"
      role="img"
      aria-label={FILL.map((s) => statusCount(s, counts[s] ?? 0)).join(', ')}
      title={FILL.filter((s) => counts[s])
        .map((s) => statusCount(s, counts[s] ?? 0))
        .join(' · ')}
    >
      {total > 0 && FILL.map((s) => (counts[s] ? <i key={s} className={s} style={{ flexGrow: counts[s] }} /> : null))}
    </span>
  )
}

/** The actions the server says this user may take; on a node, approving what they may below it. */
function Actions({ row, rows, start }: { row: StatusRow; rows: StatusRow[]; start: (r: ActionRequest, label: string) => void }) {
  if (row.kind === 'node') {
    const at = rows.indexOf(row)
    let n = 0
    for (let j = at + 1; j < rows.length && rows[j].depth > row.depth; j++) {
      if (rows[j].actions.includes('approve')) n++
    }
    return n > 0 ? (
      <button
        type="button"
        className="su-btn primary sm"
        onClick={() => start({ action: 'approve', node: row.code }, t`Approve below ${{ name: row.name }}`)}
      >
        {t({
          message: plural(n, { one: 'Approve # submitted', other: 'Approve # submitted' }),
          comment: 'button, as short as possible: "Approve 3" is enough',
        })}
      </button>
    ) : null
  }
  return (
    <>
      <BlockedApprove actions={row.actions} hrReview={row.hr_review} smallGroups={row.small_groups} />
      {row.actions.map((action) => (
        <button
          type="button"
          key={action}
          className={`su-btn sm${action === 'approve' ? ' primary' : action === 'reject' ? ' danger' : ''}`}
          onClick={() => start({ action, cost_centers: [row.code] }, `${ACTION_LABEL[action]} ${row.code}`)}
        >
          {ACTION_LABEL[action]}
        </button>
      ))}
    </>
  )
}

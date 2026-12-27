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
} from './api'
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
  submit: 'Submit',
  recall: 'Recall',
  approve: 'Approve',
  reject: 'Reject',
  reopen: 'Reopen',
}
const PAST: Record<Action, string> = {
  submit: 'Submitted',
  recall: 'Recalled',
  approve: 'Approved',
  reject: 'Rejected',
  reopen: 'Reopened',
}
const WHEN = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const SHOWN_EVENTS = 12

/** The status pill's tooltip: who did what when, newest first, with a reject's or reopen's comment. */
function historyText(events: StatusRow['history']): string | undefined {
  if (events.length === 0) return undefined
  const lines = events
    .slice(0, SHOWN_EVENTS)
    .map((e) => `${EVENT_LABEL[e.kind]} · ${e.by} · ${WHEN.format(new Date(e.at))}${e.comment ? `: “${e.comment}”` : ''}`)
  if (events.length > SHOWN_EVENTS) lines.push(`… ${events.length - SHOWN_EVENTS} earlier, in the log`)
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
  const unit = n === 1 ? 'day' : 'days'
  if (days < 0) return { tone: 'overdue', text: `Overdue by ${n} ${unit}` }
  if (days === 0) return { tone: 'in_progress', text: 'Due today' }
  return { tone: days <= 14 ? 'in_progress' : 'neutral', text: `${n} ${unit} left` }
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
        setNote({ kind: 'ok', text: `${PAST[request.action]}: ${changed.join(', ') || 'nothing to change'}.` })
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
    open: 'Round opened: planners can enter values.',
    closed: 'Round closed: no edits anywhere.',
    setup: 'Round back in setup: planners can’t enter values until it opens again.',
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
        eyebrow="Status"
        title={round.name}
        sub={`${round.deadline ? `Deadline ${round.deadline}` : 'No deadline'} · ${centers.length} ${sales ? `entit${centers.length === 1 ? 'y’s' : 'ies’'} sales` : 'cost centers'} to plan`}
        actions={
          <>
            <span className={`su-pill ${round.status === 'open' ? 'open' : round.status === 'closed' ? 'overdue' : 'in_progress'}`}>
              <i className={`su-dot ${round.status}`} />
              Round {round.status}
            </span>
            {due && (
              <span className={`su-pill ${due.tone}`} title={`Deadline ${round.deadline}`}>
                {due.text}
              </span>
            )}
            {me.is_controller && round.status !== 'open' && (
              <button type="button" className="su-btn primary" onClick={() => void setRound('open')}>
                {round.status === 'closed' ? 'Reopen round' : 'Open round'}
              </button>
            )}
            {me.is_controller && round.status === 'open' && counts.all > 0 && counts.not_started === counts.all && (
              <button
                type="button"
                className="su-btn ghost"
                title="Nobody has started yet: take the round back to setup"
                onClick={() => void setRound('setup')}
              >
                Back to setup
              </button>
            )}
            {me.is_controller && round.status === 'open' && (
              <button type="button" className="su-btn" onClick={() => void setRound('closed')}>
                Close round
              </button>
            )}
          </>
        }
        tabs={
          <>
            {moduleSwitch}
            <div className="seg" role="group" aria-label="Show">
              {(
                [
                  ['all', 'All'],
                  ['mine', 'Waiting for me'],
                  ['submitted', 'Waiting for approval'],
                  ['overdue', 'Overdue'],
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
        <Tile value={`${done}%`} label="approved" className="st-progress">
          <StatusBar counts={counts} />
        </Tile>
      </div>

      {note && <div className={`su-note ${note.kind} st-gap`}>{note.text}</div>}
      {closing && (
        <div className="su-card st-comment">
          <strong>Close the round?</strong>
          <span className="st-confirm-text">{closing.replace(/; close anyway.*$/, '.')}</span>
          <button type="button" className="su-btn ghost" onClick={() => setClosing(null)}>
            Cancel
          </button>
          <button type="button" className="su-btn primary" onClick={() => void setRound('closed', true)}>
            Close anyway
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
            placeholder="Why? The planner sees this comment."
            aria-label="Comment"
            autoFocus
            required
          />
          <button type="button" className="su-btn ghost" onClick={() => setPending(null)}>
            Cancel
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
                <th>{sales ? 'Entity' : 'Cost center'}</th>
                <th>Status</th>
                <th>Approver</th>
                <th>Last change</th>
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
                        {row.kind === 'cost_center' && <span className="st-owner">{row.owner ?? 'no owner'}</span>}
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
                          {row.counts.approved ?? 0}/{STATUSES.reduce((n, s) => n + (row.counts[s] ?? 0), 0)} approved
                        </span>
                      </span>
                    ) : (
                      row.status && (
                        <span className="btn-row">
                          <span className={`su-pill ${row.status}`} title={historyText(row.history)}>
                            {STATUS_LABEL[row.status]}
                          </span>
                          {row.overdue && <span className="su-pill overdue">Overdue</span>}
                          {row.no_approver && (
                            <span
                              className="su-pill overdue-soft"
                              title={`${sales ? 'Its sales approvers and the controllers all plan its sales' : 'Its approvers and the controllers all plan it'}. Assign another approver or change its planners under Responsibilities.`}
                            >
                              No approver
                            </span>
                          )}
                        </span>
                      )
                    )}
                  </td>
                  <td className="muted">{row.kind !== 'node' && (row.approvers.length ? row.approvers.join(', ') : 'Controller')}</td>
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
                          title="Take this cost center out of the round"
                          onClick={() =>
                            void guard(() => api.setEnabled(version, row.code, false), `${row.code} is no longer planned in this round.`)
                          }
                        >
                          Disable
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
                      ? 'Nothing is waiting for your approval.'
                      : filter === 'overdue'
                        ? 'Nothing is overdue.'
                        : filter === 'submitted'
                          ? 'Nothing is waiting for approval.'
                          : sales
                            ? 'No entity’s sales are planned in this round.'
                            : 'No cost center is planned in this round.'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {me.is_controller && !sales && overview.not_planned.length > 0 && (
        <>
          <h3 className="st-h3">Not planned in this round</h3>
          <p className="su-hint st-hint">New cost centers from a sync, and disabled ones.</p>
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
                        {n.reason === 'new' ? 'New, not enabled' : 'Disabled'}
                      </span>
                    </td>
                    <td className="right">
                      <button
                        type="button"
                        className="su-btn sm"
                        onClick={() => void guard(() => api.setEnabled(version, n.code, true), `${n.code} is planned in this round.`)}
                      >
                        Enable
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
      aria-label={FILL.map((s) => `${counts[s] ?? 0} ${STATUS_LABEL[s].toLowerCase()}`).join(', ')}
      title={FILL.filter((s) => counts[s])
        .map((s) => `${counts[s]} ${STATUS_LABEL[s].toLowerCase()}`)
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
        onClick={() => start({ action: 'approve', node: row.code }, `Approve below ${row.name}`)}
      >
        Approve {n} submitted
      </button>
    ) : null
  }
  return (
    <>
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

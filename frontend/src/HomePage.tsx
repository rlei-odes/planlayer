import { plural, t } from '@lingui/core/macro'
import { useCallback, useEffect, useState } from 'react'
import {
  api,
  STATUS_LABEL,
  statusCount,
  type Home,
  type Me,
  type MyNotes,
  type MyThread,
  type RoundWork,
  type Status,
  type Transfer,
  type Version,
  errorText,
} from './api'
import { TransferDecision, TransferLine } from './Transfers'
import type { Page } from './App'
import PayKeyCopy from './PayKeyCopy'
import SetupSteps from './SetupSteps'
import RoundPrep from './RoundPrep'
import { DATE_LOCALE, LOCALE } from './locale'

// The start page (ADR 0021): a greeting, the user's open tasks (transfers to accept, note tasks),
// the cost centers they plan in each open round with the sheets to fill in, their own
// transfers, and the notes that mention them or that they started.

export type Sheet = RoundWork['cost_centers'][number]['sheets'][number]
export type HomeTarget = 'status' | 'setup' | 'capex' | 'goals' | 'forwarding' | 'responsibilities'

const WHEN = new Intl.DateTimeFormat(DATE_LOCALE, { dateStyle: 'medium', timeStyle: 'short' })
const TODAY = new Intl.DateTimeFormat(DATE_LOCALE, { weekday: 'long', day: 'numeric', month: 'long' })
const DAY = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
const SHEET_LABEL: Record<Sheet, string> = { capacity: t`Capacity`, workforce: t`Workforce`, personnel: t`Pay`, planning: t`Costs` }
// The round's bar and its legend fill from the left with what is done: approved first.
const ORDER: Status[] = ['approved', 'submitted', 'in_progress', 'not_started']

function greeting(hour: number): string {
  if (hour < 5) return t`Good evening`
  if (hour < 12) return t`Good morning`
  if (hour < 18) return t`Good afternoon`
  return t`Good evening`
}

function daysLeft(deadline: string, today: Date): number {
  const [y, m, d] = deadline.split('-').map(Number)
  const start = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())
  return Math.round((Date.UTC(y, m - 1, d) - start) / 86_400_000)
}

function deadlineText(days: number): { tone: string; text: string } {
  const n = Math.abs(days)
  if (days < 0) return { tone: 'overdue', text: plural(n, { one: 'Overdue by # day', other: 'Overdue by # days' }) }
  if (days === 0) return { tone: 'in_progress', text: t`Due today` }
  return { tone: days <= 14 ? 'in_progress' : 'neutral', text: plural(n, { one: '# day left', other: '# days left' }) }
}

/** A scheduled job that needs someone. */
function jobTitle(j: { job: 'sync' | 'backup' | 'check'; outcome?: string | null }): string {
  const failed = j.outcome === 'failed'
  switch (j.job) {
    case 'check':
      return failed ? t`Scheduled checks failed` : t`Scheduled checks found problems`
    case 'backup':
      return failed ? t`Scheduled backup failed` : t`Scheduled backup stopped`
    case 'sync':
      return failed ? t`Scheduled sync failed` : t`Scheduled sync stopped`
  }
}

/** What of last year's investments and goals waits for a decision in a round. */
function settleTitle(w: RoundWork): string {
  const values = { year: w.round.fiscal_year - 1, round: w.round.name }
  const investments = w.to_settle ?? 0
  const goals = w.goals_to_settle ?? 0
  const items = [
    investments ? plural(investments, { one: '# investment', other: '# investments' }) : '',
    goals ? plural(goals, { one: '# goal', other: '# goals' }) : '',
  ].filter(Boolean)
  return t({
    message: `${{ items: new Intl.ListFormat(LOCALE).format(items) }} from ${{ year: values.year }} in ${{ round: values.round }}`,
    comment: 'items: "2 investments and 1 goal"; year: the year before',
  })
}

export default function HomePage({
  me,
  onOpenThread,
  onOpenSheet,
  onGo,
  onOpenSales,
  onOpenSalesStatus,
  onOpenJob,
  onOpenTab,
  onChanged,
  rounds,
  onRoundsChanged,
}: {
  me: Me
  /** Every round: Home lists the controller's rounds in setup. */
  rounds: Version[]
  onRoundsChanged: () => void
  onOpenThread: (thread: MyThread) => void
  onOpenSheet: (round: string, costCenter: string, sheet: Sheet) => void
  onGo: (round: string, page: HomeTarget, tab?: string) => void
  /** Sales (ADR 0043): an entity's sales sheet, and Status for sales. */
  onOpenSales: (round: string, entity: string) => void
  onOpenSalesStatus: (round: string) => void
  onOpenJob: (job: 'sync' | 'backup' | 'check') => void
  onOpenTab: (page: Page, tab: string | null) => void
  onChanged: (tasks: number) => void
}) {
  const [home, setHome] = useState<Home | null>(null)
  const [notes, setNotes] = useState<MyNotes | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [now] = useState(() => new Date())
  const readsNotes = me.is_controller || me.is_viewer || me.reads_cost_centers

  const load = useCallback(() => {
    const failed = (e: unknown) => setError(errorText(e))
    api.home().then((h) => {
      setHome(h)
      onChanged(h.tasks)
    }, failed)
    if (readsNotes) api.myNotes().then(setNotes, failed)
  }, [readsNotes, onChanged])
  useEffect(load, [load])

  async function decide(x: Transfer, accept: boolean, reason?: string) {
    setBusy(true)
    setError(null)
    try {
      await api.decideTransfer(x.transfer_id, accept, reason)
      setMessage(
        accept
          ? x.starts
            ? t`${{ position: x.person_name ?? x.title }} now plans with ${{ cost_center: x.to_code }} from ${{ date: DAY.format(new Date(x.starts)) }}.`
            : t`${{ position: x.person_name ?? x.title }} now plans with ${{ cost_center: x.to_code }}.`
          : t`Transfer of ${{ person_name: x.person_name ?? x.title }} declined; it stays with ${{ from_code: x.from_code }}.`,
      )
      load()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  async function withdraw(x: Transfer) {
    setBusy(true)
    try {
      await api.cancelTransfer(x.transfer_id)
      setMessage(t`Transfer of ${{ person_name: x.person_name ?? x.title }} to ${{ to_code: x.to_code }} withdrawn.`)
      load()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const first = me.display_name.split(' ')[0]
  const transfers = home?.transfers ?? []
  const toDecide = transfers.filter((x) => x.status === 'proposed' && x.can_decide)
  const mine = transfers.filter((x) => !(x.status === 'proposed' && x.can_decide))
  const threads = notes?.threads ?? []
  const assigned = threads.filter((x) => x.reason === 'assigned')
  const approvals = (home?.rounds ?? []).filter((w) => w.to_approve > 0)
  const salesApprovals = (home?.rounds ?? []).filter((w) => (w.sales_to_approve ?? 0) > 0)
  // HR (ADR 0022): small groups to charge elsewhere, and submitted pay to review.
  const payTasks = (home?.rounds ?? []).filter((w) => w.small_groups.length > 0 || w.to_review.length > 0 || w.pay_step)
  // Capex (ADR 0028): open investments to confirm.
  const confirms = (home?.rounds ?? []).filter((w) => (w.to_confirm ?? 0) > 0)
  // Controllers (ADR 0044): investments and goals of the year before not settled yet.
  const settles = (home?.rounds ?? []).filter((w) => (w.to_settle ?? 0) > 0 || (w.goals_to_settle ?? 0) > 0)
  // Scheduled jobs (ADR 0039) whose latest run stopped or failed.
  const jobs = home?.jobs ?? []
  // Admins: the installation's open setup steps; HR: a copy of the pay key to keep (ADR 0029).
  const setup = home?.setup ?? null
  const keyCopy = home?.pay_key_copy ?? false
  // Controllers: only the default investment type so far, in a round that plans investments.
  const capexTypes = home?.capex_types ?? null
  const listed =
    toDecide.length +
    assigned.length +
    approvals.length +
    salesApprovals.length +
    payTasks.length +
    confirms.length +
    settles.length +
    jobs.length +
    (capexTypes ? 1 : 0)
  const taskCount = listed + (setup ? 1 : 0) + (keyCopy ? 1 : 0)
  const loaded = home !== null && (notes !== null || !readsNotes)
  const preparing = rounds.filter((r) => r.status === 'setup')

  return (
    <div className="su hm">
      <div className="hm-hero">
        <div className="su-eyebrow">{TODAY.format(now)}</div>
        <h2 className="hm-greeting">
          {greeting(now.getHours())}, {first}
        </h2>
        {loaded && (
          <p className="hm-lead">
            {taskCount === 0
              ? t`Nothing is waiting for you right now.`
              : plural(taskCount, { one: '# thing is waiting for you.', other: '# things are waiting for you.' })}
          </p>
        )}
      </div>
      {error && <div className="su-note error">{error}</div>}
      {message && <div className="su-note ok">{message}</div>}

      {loaded && setup && <SetupSteps steps={setup} onOpen={onOpenTab} onChanged={load} />}
      {loaded && keyCopy && <PayKeyCopy onDone={load} />}

      {loaded && listed > 0 && (
        <section className="su-card hm-section hm-tasks">
          <h3>
            {t({ message: 'Open tasks', comment: 'heading: the tasks still to do' })} <span className="hm-count">{listed}</span>
          </h3>
          <ul className="hm-list">
            {jobs.map((j) => (
              <li key={`j${j.job}`} className="hm-task">
                <span className="hm-kind job">{t`Schedule`}</span>
                <span className="tr-line">
                  <strong>{jobTitle(j)}</strong>
                  <span className="ink-3">{j.message}</span>
                </span>
                <span className="tr-actions">
                  <button type="button" className="su-btn sm" onClick={() => onOpenJob(j.job)}>
                    {j.job === 'sync' ? t`Open sync` : j.job === 'check' ? t`Open checks` : t`Open schedules`}
                  </button>
                </span>
              </li>
            ))}
            {capexTypes && (
              <li className="hm-task">
                <span className="hm-kind setup">{t`Setup`}</span>
                <span className="tr-line">
                  <strong>{t`Set up investment types`}</strong>
                  <span className="ink-3">{t`Only the default type exists. Add the types your company plans investments by.`}</span>
                </span>
                <span className="tr-actions">
                  <button type="button" className="su-btn sm" onClick={() => onGo(capexTypes, 'capex', 'types')}>
                    {t`Open types`}
                  </button>
                </span>
              </li>
            )}
            {toDecide.map((x) => (
              <li key={`t${x.transfer_id}`} className="hm-task">
                <span className="hm-kind transfer">{t`Transfer to accept`}</span>
                <TransferLine transfer={x} />
                <TransferDecision transfer={x} busy={busy} onDecide={(x, accept, reason) => void decide(x, accept, reason)} />
              </li>
            ))}
            {approvals.map((w) => (
              <li key={`a${w.round.code}`} className="hm-task">
                <span className="hm-kind approve">{t`To approve`}</span>
                <span className="tr-line">
                  <strong>
                    {plural(
                      { count: w.to_approve ?? 0 },
                      {
                        one: `# cost center submitted in ${{ round: w.round.name }}`,
                        other: `# cost centers submitted in ${{ round: w.round.name }}`,
                      },
                    )}
                  </strong>
                  <span className="ink-3">{t`Waiting for your approval`}</span>
                </span>
                <span className="tr-actions">
                  <button type="button" className="su-btn sm" onClick={() => onGo(w.round.code, 'status')}>
                    {t`Open status`}
                  </button>
                </span>
              </li>
            ))}
            {salesApprovals.map((w) => (
              <li key={`s${w.round.code}`} className="hm-task">
                <span className="hm-kind approve">{t`To approve`}</span>
                <span className="tr-line">
                  <strong>
                    {plural(
                      { count: w.sales_to_approve ?? 0 },
                      {
                        one: `Sales of # entity submitted in ${{ round: w.round.name }}`,
                        other: `Sales of # entities submitted in ${{ round: w.round.name }}`,
                      },
                    )}
                  </strong>
                  <span className="ink-3">{t`Waiting for your approval`}</span>
                </span>
                <span className="tr-actions">
                  <button type="button" className="su-btn sm" onClick={() => onOpenSalesStatus(w.round.code)}>
                    {t`Open status`}
                  </button>
                </span>
              </li>
            ))}
            {confirms.map((w) => (
              <li key={`c${w.round.code}`} className="hm-task">
                <span className="hm-kind approve">{t`To confirm`}</span>
                <span className="tr-line">
                  <strong>
                    {plural(
                      { count: w.to_confirm ?? 0 },
                      { one: `# investment open in ${{ round: w.round.name }}`, other: `# investments open in ${{ round: w.round.name }}` },
                    )}
                  </strong>
                  <span className="ink-3">{t`Waiting for your confirmation`}</span>
                </span>
                <span className="tr-actions">
                  <button type="button" className="su-btn sm" onClick={() => onGo(w.round.code, 'capex')}>
                    {t`Open investments`}
                  </button>
                </span>
              </li>
            ))}
            {settles.map((w) => (
              <li key={`to${w.round.code}`} className="hm-task">
                <span className="hm-kind approve">
                  {t({ message: 'To settle', comment: 'last year’s investments and goals: to decide whether each goes on' })}
                </span>
                <span className="tr-line">
                  <strong>{settleTitle(w)}</strong>
                  <span className="ink-3">{t`Not in the round until kept`}</span>
                </span>
                <span className="tr-actions">
                  {!!w.to_settle && (
                    <button type="button" className="su-btn sm" onClick={() => onGo(w.round.code, 'capex')}>
                      {t`Open investments`}
                    </button>
                  )}
                  {!!w.goals_to_settle && (
                    <button type="button" className="su-btn sm" onClick={() => onGo(w.round.code, 'goals')}>
                      {t`Open goals`}
                    </button>
                  )}
                </span>
              </li>
            ))}
            {payTasks.map((w) => (
              <li key={`p${w.round.code}`} className="hm-task">
                <span className="hm-kind pay">{t`Pay`}</span>
                <span className="tr-line">
                  <strong>
                    {[
                      w.pay_step === 'release' ? t`Release access control` : '',
                      w.pay_step === 'hand_over'
                        ? plural(
                            { count: w.to_hand_over.length },
                            { one: 'Hand over pay of # cost center', other: 'Hand over pay of # cost centers' },
                          )
                        : '',
                      w.to_review.length
                        ? plural({ count: w.to_review.length }, { one: '# cost center to review', other: '# cost centers to review' })
                        : '',
                      w.small_groups.length
                        ? plural(
                            { count: w.small_groups.length },
                            { one: '# with small groups to charge elsewhere', other: '# with small groups to charge elsewhere' },
                          )
                        : '',
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                    {' · '}
                    {w.round.name}
                  </strong>
                  <span className="ink-3">
                    {w.pay_step === 'release'
                      ? t`The round is open: check who has access, then release it.`
                      : [...new Set([...w.to_hand_over, ...w.to_review, ...w.small_groups])].slice(0, 8).join(', ')}
                  </span>
                </span>
                <span className="tr-actions">
                  <button
                    type="button"
                    className="su-btn sm"
                    onClick={() => onOpenSheet(w.round.code, w.to_hand_over[0] ?? w.small_groups[0] ?? w.to_review[0] ?? '', 'personnel')}
                  >
                    {t`Open personnel costs`}
                  </button>
                </span>
              </li>
            ))}
            {assigned.map((x) => (
              <li key={`n${x.thread_id}`} className="hm-task">
                <span className="hm-kind note">{t({ message: 'Note task', comment: 'a task someone was given in a note' })}</span>
                <ThreadLine thread={x} />
                <span className="tr-actions">
                  <button type="button" className="su-btn sm" onClick={() => onOpenThread(x)}>
                    {t`Open`}
                  </button>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {loaded && (
        <section className="hm-section">
          <div className="hm-head">
            <h3>{t`Your planning`}</h3>
          </div>
          {me.is_controller &&
            preparing.map((r) => (
              <RoundPrep
                key={r.code}
                round={r}
                onGo={onGo}
                onOpened={() => {
                  onRoundsChanged()
                  load()
                }}
              />
            ))}
          {home.rounds.length === 0 ? (
            !(me.is_controller && preparing.length > 0) && (
              <div className="su-card hm-empty">
                <p className="su-hint">
                  {t`No round is open for planning.`}{' '}
                  {me.is_controller ? t`Create the next one under Setup.` : t`Your controller opens the next one.`}
                </p>
              </div>
            )
          ) : (
            <div className="hm-rounds">
              {home.rounds.map((w) => (
                <RoundCard key={w.round.code} work={w} now={now} onOpenSheet={onOpenSheet} onOpenSales={onOpenSales} onGo={onGo} />
              ))}
            </div>
          )}
        </section>
      )}

      {mine.length > 0 && (
        <section className="su-card hm-section">
          <h3>
            {t`Your transfers`} <span className="ink-3">{mine.length}</span>
          </h3>
          <ul className="hm-list">
            {mine.map((x) => (
              <li key={x.transfer_id} className="hm-task">
                <span className={`su-pill ${x.status === 'proposed' ? 'submitted' : x.status === 'accepted' ? 'approved' : 'neutral'}`}>
                  {x.status === 'proposed'
                    ? t`Waiting`
                    : x.status === 'accepted'
                      ? t`Accepted`
                      : x.status === 'declined'
                        ? t`Declined`
                        : t`Withdrawn`}
                </span>
                <span className="tr-line">
                  <TransferLine transfer={x} />
                  {x.decided_by && x.status !== 'cancelled' && (
                    <span className="ink-3">
                      {x.status === 'accepted' ? t`Accepted by ${{ name: x.decided_by }}` : t`Declined by ${{ name: x.decided_by }}`}
                      {x.decided_at ? `, ${WHEN.format(new Date(x.decided_at))}` : ''}
                      {x.reason ? `: “${x.reason}”` : ''}
                    </span>
                  )}
                </span>
                {x.status === 'proposed' && x.can_cancel && (
                  <span className="tr-actions">
                    <button type="button" className="su-btn ghost sm" disabled={busy} onClick={() => void withdraw(x)}>
                      {t`Withdraw`}
                    </button>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {readsNotes &&
        notes &&
        (
          [
            ['mentioned', t`Notes mentioning me`],
            ['started', t`My notes`],
          ] as const
        ).map(([reasonKey, title]) => {
          const list = threads.filter((x) => x.reason === reasonKey)
          if (list.length === 0) return null
          return (
            <section key={reasonKey} className="su-card mn-section">
              <h3>
                {title} <span className="ink-3">{list.length}</span>
              </h3>
              <ul className="mn-list">
                {list.map((x) => (
                  <li key={x.thread_id}>
                    <button type="button" className="mn-item" onClick={() => onOpenThread(x)}>
                      <ThreadLine thread={x} />
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )
        })}
    </div>
  )
}

function ThreadLine({ thread }: { thread: MyThread }) {
  return (
    <span className="tr-line">
      <span className="mn-line">
        <span className="pl-code">{thread.cost_center_code}</span>
        {thread.cost_center_name}
        <span className="ink-3"> · </span>
        <span className="pl-code">{thread.line_code}</span>
        {thread.line_name}
        {thread.module === 'capacity' && <span className="su-pill neutral">{t`Capacity`}</span>}
        {thread.module === 'capex' && <span className="su-pill neutral">{t`Investment`}</span>}
        <span
          className="su-pill neutral mn-round"
          title={t`The note belongs to round ${{ round_code: thread.round_code }} and opens there`}
        >
          {thread.round_code}
        </span>
      </span>
      <span className="mn-first">{thread.first}</span>
      <span className="mn-meta ink-3">
        {plural({ count: thread.notes }, { one: '# note', other: '# notes' })} · {t`last by ${{ name: thread.last_author }}`},{' '}
        {WHEN.format(new Date(thread.last_at))}
        {thread.assignee && thread.reason !== 'assigned' && ` · ${t`task for ${{ name: thread.assignee }}`}`}
      </span>
    </span>
  )
}

function RoundCard({
  work,
  now,
  onOpenSheet,
  onOpenSales,
  onGo,
}: {
  work: RoundWork
  now: Date
  onOpenSheet: (round: string, costCenter: string, sheet: Sheet) => void
  onOpenSales: (round: string, entity: string) => void
  onGo: (round: string, page: HomeTarget, tab?: string) => void
}) {
  const entities = work.entities ?? []
  const r = work.round
  const due = r.deadline ? deadlineText(daysLeft(r.deadline, now)) : null
  const ccs = work.cost_centers
  const done = ccs.filter((c) => c.status === 'submitted' || c.status === 'approved').length
  const counts = work.counts
  const total = counts ? ORDER.reduce((a, s) => a + counts[s], 0) : 0
  return (
    <article className="su-card hm-round">
      <header className="hm-round-head">
        <div>
          <div className="su-eyebrow">
            {r.kind === 'forecast' ? t`Forecast` : t`Budget`} · {t`FY ${{ year: r.fiscal_year }}`}
          </div>
          <h4>{r.name}</h4>
        </div>
        {due && (
          <span className={`su-pill ${due.tone}`} title={t`Deadline ${{ date: r.deadline ?? '' }}`}>
            {due.text}
          </span>
        )}
      </header>

      {ccs.length > 0 && (
        <>
          <div className="hm-progress" aria-label={t`${done} of ${{ total: ccs.length }} submitted`}>
            <i style={{ width: `${(100 * done) / ccs.length}%` }} />
          </div>
          <div className="hm-progress-text ink-3">
            {plural({ total: ccs.length }, { one: `${done} of # cost center submitted`, other: `${done} of # cost centers submitted` })}
          </div>
          <ul className="hm-ccs">
            {ccs.map((c) => (
              <li key={c.code}>
                <span className="hm-cc">
                  <span className="pl-code">{c.code}</span>
                  <span className="hm-cc-name">{c.name}</span>
                </span>
                <span className="hm-state">
                  <span className={`su-pill ${c.overdue ? 'overdue' : c.status}`}>{c.overdue ? t`Overdue` : STATUS_LABEL[c.status]}</span>
                  {c.returned && (
                    <span className="su-pill overdue" title={`${c.returned.by}: “${c.returned.comment}”`}>
                      {c.returned.how === 'rejected' ? t`Rejected` : t`Reopened`}
                    </span>
                  )}
                </span>
                <span className="hm-sheets">
                  {c.sheets.map((s) => {
                    // Pay waits for HR to release the round to its readers (ADR 0023).
                    const waiting = s === 'personnel' && work.pay_released === false
                    return (
                      <button
                        key={s}
                        type="button"
                        className="su-btn ghost sm"
                        disabled={waiting}
                        title={waiting ? t`HR hasn’t released pay for this round yet` : undefined}
                        onClick={() => onOpenSheet(r.code, c.code, s)}
                      >
                        {SHEET_LABEL[s]}
                      </button>
                    )
                  })}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}

      {entities.length > 0 && (
        <>
          <div className="hm-progress-text ink-3">{t`Sales`}</div>
          <ul className="hm-ccs">
            {entities.map((e) => (
              <li key={e.code}>
                <span className="hm-cc">
                  <span className="pl-code">{e.code}</span>
                  <span className="hm-cc-name">{e.name}</span>
                </span>
                <span className="hm-state">
                  <span className={`su-pill ${e.overdue ? 'overdue' : e.status}`}>{e.overdue ? t`Overdue` : STATUS_LABEL[e.status]}</span>
                  {e.returned && (
                    <span className="su-pill overdue" title={`${e.returned.by}: “${e.returned.comment}”`}>
                      {e.returned.how === 'rejected' ? t`Rejected` : t`Reopened`}
                    </span>
                  )}
                </span>
                <span className="hm-sheets">
                  <button type="button" className="su-btn ghost sm" onClick={() => onOpenSales(r.code, e.code)}>
                    {t`Sales`}
                  </button>
                </span>
              </li>
            ))}
          </ul>
        </>
      )}

      {counts && total > 0 && (
        <div className="hm-overview">
          <div className="hm-stack" role="img" aria-label={t`Cost centers by status`}>
            {ORDER.map((s) =>
              counts[s] ? <i key={s} className={s} style={{ flex: counts[s] }} title={`${counts[s]} ${STATUS_LABEL[s]}`} /> : null,
            )}
          </div>
          <div className="hm-legend">
            {ORDER.map((s) => (
              <span key={s}>
                <i className={s} /> {statusCount(s, counts[s])}
              </span>
            ))}
          </div>
          <button type="button" className="su-btn sm" onClick={() => onGo(r.code, 'status')}>
            {t`Open status`}
          </button>
        </div>
      )}

      {ccs.length === 0 && entities.length === 0 && !counts && <p className="su-hint">{t`Nothing for you to plan in this round.`}</p>}
    </article>
  )
}

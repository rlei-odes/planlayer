import { useCallback, useEffect, useState } from 'react'
import { leave } from './unsaved'
import { useLatest } from './latest'
import { detail, display, format, parse, sum } from './amounts'
import { api, STATUS_LABEL, type Me, type PayIn, type PayPage, type PayPosition, type PayUnit, errorText } from './api'
import PageHeader from './PageHeader'
import PayAccess from './PayAccess'
import PayBreakdown from './PayBreakdown'
import PayRules from './PayRules'
import SalaryUpload from './SalaryUpload'
import Select from './Select'
import { LIMIT } from './limits'
import { useCloseGuard } from './closeGuard'

// Personnel costs (ADR 0022). Pay is read by HR and by the cost center's owner as the source
// names them; nobody else. The page shows a cost center's positions with HR's salary next to the
// planned one, and the totals the rules write to its personnel accounts. HR confirms the pay,
// charges positions of small groups to other cost centers, and keeps the rules with controllers.

const MONTH = new Intl.DateTimeFormat('en', { month: 'short', timeZone: 'UTC' })
const DAY = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })

type Tab = 'pay' | 'access' | 'upload' | 'rules'
type Message = { kind: 'error' | 'ok'; text: string }

const money = (v: string | null) => detail(v)

export default function PersonnelPage({
  version,
  unit: chosen,
  onUnit,
  me,
}: {
  version: string
  unit: string
  onUnit: (code: string) => void
  me: Me
}) {
  const [tab, setTab] = useState<Tab>(me.reads_pay ? 'pay' : 'rules')
  const [units, setUnits] = useState<PayUnit[] | null>(null)
  const [released, setReleased] = useState(true)
  const [loaded, setPage] = useState<PayPage | null>(null)
  const [missing, setMissing] = useState(false)
  const [message, setMessage] = useState<Message | null>(null)
  const [editing, setEditing] = useState<PayPosition | null>(null)
  const [busy, setBusy] = useState(false)
  const unit = units?.some((u) => u.code === chosen) ? chosen : (units?.[0]?.code ?? '')
  // Only the selected cost center's: another's stays out of view while the next one loads.
  const page = loaded?.cost_center_code === unit ? loaded : null
  const latest = useLatest()
  const showError = useCallback((e: unknown) => setMessage({ kind: 'error', text: errorText(e) }), [])

  const loadUnits = useCallback(() => {
    if (!me.reads_pay) return
    api.payUnits(version).then(
      (u) => {
        setUnits(u.units)
        setReleased(u.released)
        setMissing(false)
      },
      (e: unknown) => {
        if (errorText(e).includes('no personnel costs')) setMissing(true)
        else showError(e)
      },
    )
  }, [version, me.reads_pay, showError])
  useEffect(loadUnits, [loadUnits])

  useEffect(() => {
    if (unit && unit !== chosen) onUnit(unit)
  }, [unit, chosen, onUnit])

  const load = useCallback(() => {
    if (!unit || tab !== 'pay') return
    latest(api.payPage(version, unit)).then(setPage, showError)
  }, [version, unit, tab, showError, latest])
  useEffect(load, [load])

  async function handOver(on: boolean) {
    if (!page) return
    setBusy(true)
    try {
      setPage(await api.handOverPay(version, page.cost_center_code, on))
      setMessage({
        kind: 'ok',
        text: on ? `Pay of ${page.cost_center_code} handed over: its people can edit it now.` : 'Handover taken back.',
      })
      loadUnits()
    } catch (e) {
      showError(e)
    } finally {
      setBusy(false)
    }
  }

  async function review(confirmed: boolean) {
    if (!page) return
    setBusy(true)
    try {
      setPage(await api.reviewPay(version, page.cost_center_code, confirmed))
      setMessage({ kind: 'ok', text: confirmed ? `Pay of ${page.cost_center_code} confirmed.` : 'Confirmation taken back.' })
      loadUnits()
    } catch (e) {
      showError(e)
    } finally {
      setBusy(false)
    }
  }

  // Views: pay (HR, readers), who reads it (HR), the rules (HR, controllers). The switch shows
  // only to those who have more than one; everyone else sees their one view without it.
  const views: [Tab, string][] = [
    ...(me.reads_pay ? ([['pay', 'Pay']] as [Tab, string][]) : []),
    ...(me.is_hr
      ? ([
          ['access', 'Access control'],
          ['upload', 'Upload'],
        ] as [Tab, string][])
      : []),
    ...(me.is_hr || me.is_controller ? ([['rules', 'Rules']] as [Tab, string][]) : []),
  ]
  const tabs =
    views.length > 1 ? (
      <div className="seg" role="tablist" aria-label="Personnel costs">
        {views.map(([value, label]) => (
          <button key={value} type="button" role="tab" aria-selected={tab === value} onClick={() => leave(() => setTab(value))}>
            {label}
          </button>
        ))}
      </div>
    ) : null

  if (tab === 'access') {
    return (
      <div className="su pc">
        <PageHeader
          eyebrow="Personnel costs"
          title="Access control"
          sub="Per cost center and round, set by HR. Nobody but HR reads pay until HR releases the round."
          tabs={tabs}
        />
        <PayAccess version={version} onChanged={loadUnits} />
      </div>
    )
  }

  if (tab === 'upload') {
    return (
      <div className="su pc">
        <PageHeader
          eyebrow="Personnel costs"
          title="Upload"
          sub="Salaries and bonuses from a file. Checked before anything is saved."
          tabs={tabs}
        />
        <SalaryUpload version={version} onApplied={loadUnits} />
      </div>
    )
  }

  if (tab === 'rules') {
    return (
      <div className="su pc">
        <PageHeader
          eyebrow="Personnel costs"
          title="Rules"
          sub="Accounts, yearly extras, raises, awards and contributions. They hold no one’s pay."
          tabs={tabs}
        />
        <PayRules version={version} me={me} onSaved={() => loadUnits()} />
      </div>
    )
  }

  if (missing) {
    return (
      <div className="su pc">
        {tabs}
        <div className="su-card empty-state">
          <h3>No personnel costs in this round</h3>
          <p className="su-hint">
            They come from positions: the controller turns them on in the round’s Setup, step 6, together with workforce planning by
            positions.
          </p>
        </div>
      </div>
    )
  }
  if (units === null) return message ? <div className="su-note error">{message.text}</div> : null
  if (units.length === 0) {
    return (
      <div className="su pc">
        {tabs}
        <div className="su-card empty-state">
          {released ? (
            <>
              <h3>No pay to show</h3>
              <p className="su-hint">HR decides who reads the pay of each cost center in this round.</p>
            </>
          ) : (
            <>
              <h3>Pay isn’t released yet</h3>
              <p className="su-hint">
                HR checks who reads pay in this round before anyone but HR sees it. Your cost centers appear here once HR releases the
                round.
              </p>
            </>
          )}
        </div>
      </div>
    )
  }

  const current = units.find((u) => u.code === unit)
  const months = page?.periods.map((p) => MONTH.format(new Date(p))) ?? []
  const smallCount = page?.accounts.filter((a) => a.small !== null).length ?? 0
  const total = page ? sum(page.accounts.flatMap((a) => a.months)) : null

  return (
    <div className="su pc">
      <PageHeader
        eyebrow={`Personnel costs${page ? ` · ${page.round_name}` : ''}`}
        title={
          <Select
            variant="title"
            label="Cost center"
            value={unit}
            onChange={(code) => {
              onUnit(code)
              setMessage(null)
            }}
            searchable
            menuWidth={420}
            options={units.map((u) => ({
              value: u.code,
              label: `${u.code} ${u.name}`,
              // Kept short beside the name: the status is the dot; pay still with HR is said,
              // pay handed over to the cost center's people is the usual case.
              hint: [
                String(u.positions),
                u.small_groups ? `${u.small_groups} small` : '',
                u.handed_over ? '' : 'with HR',
                u.confirmed ? 'confirmed' : '',
              ]
                .filter(Boolean)
                .join(' · '),
              dot: u.status,
            }))}
          />
        }
        sub={
          <>
            Pay per position and the totals on the personnel accounts · fiscal year {page?.fiscal_year ?? ''}
            {busy && <span className="pg-saving"> · Saving…</span>}
          </>
        }
        tabs={tabs}
        actions={current && <span className={`su-pill ${current.status}`}>{STATUS_LABEL[current.status]}</span>}
      />

      {message && <div className={`su-note ${message.kind === 'error' ? 'error' : 'ok'}`}>{message.text}</div>}
      {me.is_hr && !released && (
        <div className="su-note warn">
          Pay isn’t released in this round: only HR reads it. Release it under <em>Access control</em> once the access list is right.
        </div>
      )}
      {page?.lock_reason && <div className="su-note">{lockText(page)}</div>}

      {page && <PayStep page={page} hr={me.is_hr} busy={busy} onHandOver={handOver} onReview={review} />}

      {page && smallCount > 0 && (
        <div className="su-note pc-small">
          <strong>
            {smallCount} small group{smallCount === 1 ? '' : 's'}:
          </strong>{' '}
          fewer than {page.min_group} positions write to {smallCount === 1 ? 'an account' : 'accounts'} here, so the total would show
          someone’s pay. Others who read this cost center don’t see {smallCount === 1 ? 'it' : 'them'}, and the round can’t be closed or
          published until HR charges the positions to another cost center.
        </div>
      )}

      {page && (
        <section className="su-card">
          <div className="fw-card-head">
            <h3>Positions</h3>
            <span className="su-hint">The HR salary is the default. Enter a planned salary only to override it.</span>
          </div>
          {page.positions.length === 0 ? (
            <p className="su-hint wf-empty">No positions on this cost center yet. They are listed on the Workforce page.</p>
          ) : (
            <div className="tbl-scroll">
              <table className="tbl pc-table">
                <thead>
                  <tr>
                    <th>Position</th>
                    <th>Name</th>
                    <th>Type · category</th>
                    <th>Dates</th>
                    <th className="num">HR salary / month</th>
                    <th className="num">Planned salary / month</th>
                    <th className="num">Bonus / year</th>
                    <th>Charged to</th>
                    <th className="num">Cost {page.fiscal_year}</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {page.positions.map((p) => (
                    <tr key={p.position_id}>
                      <td>
                        <span className="wf-pos">
                          <span className="code">{p.code}</span>
                          <strong>{p.title}</strong>
                          {p.is_plan && <span className="su-pill in_progress">Plan</span>}
                          {p.typed && (
                            <span className="su-pill neutral" title="Its amount is typed: no extras, raises or contributions">
                              Amount
                            </span>
                          )}
                          {p.typed === null && (
                            <span className="su-pill warn" title="Its staff type has no account in the rules: not costed">
                              Not costed
                            </span>
                          )}
                        </span>
                      </td>
                      <td className={p.person_name ? undefined : 'muted'}>{p.person_name ?? 'vacant'}</td>
                      <td>
                        <span className="pc-kind" title={`${p.staff_type} · ${p.staff_category}`}>
                          {p.staff_type}
                          <small>{p.staff_category}</small>
                        </span>
                      </td>
                      <td className="wf-date">
                        <span className="pc-kind">
                          {p.entry_date ? DAY.format(new Date(p.entry_date)) : <span className="muted">before the year</span>}
                          <small>{p.leave_date ? `to ${DAY.format(new Date(p.leave_date))}` : 'stays'}</small>
                        </span>
                      </td>
                      <td className="num muted">{money(p.hr_salary) || '–'}</td>
                      <td className="num">
                        {p.salary !== null ? <strong>{money(p.salary)}</strong> : <span className="muted">as HR</span>}
                      </td>
                      <td className="num">{money(p.bonus) || <span className="muted">–</span>}</td>
                      <td>
                        {p.charged_to ? <span className="su-pill neutral">{p.charged_to}</span> : <span className="muted">here</span>}
                      </td>
                      <td className="num">{money(p.year_cost)}</td>
                      <td className="right">
                        <button type="button" className="su-btn ghost sm" onClick={() => setEditing(p)}>
                          {page.lock_reason || p.transferred_to ? 'View' : 'Edit'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {page && (
        <section className="su-card">
          <div className="fw-card-head">
            <h3>Totals</h3>
            <span className="su-hint">
              Written to the cost center’s sheet, read only, by the round’s rules · {display(total ?? '0')} for the year
            </span>
          </div>
          {page.accounts.length === 0 ? (
            <p className="su-hint wf-empty">Nothing is charged to this cost center yet.</p>
          ) : (
            <div className="tbl-scroll">
              <table className="tbl wf-months pc-totals">
                <thead>
                  <tr>
                    <th>Account</th>
                    {months.map((m, i) => (
                      <th key={i} className={`num${i < page.closed_months ? ' muted' : ''}`}>
                        {m}
                      </th>
                    ))}
                    <th className="num">Year</th>
                  </tr>
                </thead>
                <tbody>
                  {page.accounts.map((a) => (
                    <tr key={a.code} className={a.small !== null ? 'pc-small-row' : undefined}>
                      <td title={`${a.code} ${a.name}`}>
                        <span className="pl-code">{a.code}</span> {a.name}
                        {a.small !== null && (
                          <span
                            className="su-pill warn"
                            title={`Only ${a.small} position${a.small === 1 ? '' : 's'}; hidden from other readers`}
                          >
                            small group · {a.small}
                          </span>
                        )}
                      </td>
                      {a.months.map((v, i) => (
                        <td key={i} className={`num${v === null ? ' muted' : ''}`}>
                          {v === null ? '·' : display(v)}
                        </td>
                      ))}
                      <td className="num">
                        <strong>{display(sum(a.months))}</strong>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {editing && page && (
        <PayDialog
          page={page}
          position={editing}
          canCharge={page.may_charge}
          isHr={me.is_hr}
          readOnly={!!page.lock_reason || !!editing.transferred_to}
          onClose={() => setEditing(null)}
          onPreview={(pay) => api.previewPay(version, page.cost_center_code, editing.position_id, pay)}
          onSave={async (salary, bonus, charged, hrSalary, excluded) => {
            setBusy(true)
            try {
              const updated = await api.savePay(version, page.cost_center_code, editing.position_id, {
                salary,
                bonus,
                charged_to: charged,
                // Only HR sends HR's salary and the exclusions; left out, they stay as they are.
                ...(hrSalary !== undefined ? { hr_salary: hrSalary } : {}),
                ...(excluded !== undefined ? { excluded_rules: excluded } : {}),
              })
              setPage(updated)
              setEditing(null)
              setMessage({ kind: 'ok', text: `Change to ${editing.code} saved.` })
              loadUnits()
              return null
            } catch (e) {
              return errorText(e)
            } finally {
              setBusy(false)
            }
          }}
        />
      )}
    </div>
  )
}

type Step = { tone: 'todo' | 'wait' | 'done'; title: string; text: string; action?: [string, () => void, boolean?] }

/** The one step of a cost center's pay that is due now (ADR 0024): handover, with the planners,
 * review, confirmed. HR sees the button of that step only. */
function PayStep({
  page,
  hr,
  busy,
  onHandOver,
  onReview,
}: {
  page: PayPage
  hr: boolean
  busy: boolean
  onHandOver: (on: boolean) => void
  onReview: (on: boolean) => void
}) {
  const by = (x: { confirmed_by: string; confirmed_at: string }) => `${x.confirmed_by}, ${DAY.format(new Date(x.confirmed_at))}`
  let step: Step
  if (!page.handover) {
    const ready = page.round_status === 'open' && page.released
    step = {
      tone: 'todo',
      title: 'Handover',
      text: ready
        ? 'The people with access see this pay read only. Hand it over once it is prepared; they edit it from then on.'
        : page.round_status !== 'open'
          ? 'HR prepares the pay. Once the controller opens the round and HR releases access, HR hands it over.'
          : 'Release access control first; then hand each cost center’s pay over.',
      action: ready ? ['Hand over', () => onHandOver(true)] : undefined,
    }
  } else if (!page.review_required) {
    step = {
      tone: 'done',
      title: 'Handed over',
      text: `By ${by(page.handover)}. Edit the pay here; positions are added on the Workforce page. As set for this round, approval needs no HR review.`,
      action: ['Take back', () => onHandOver(false), true],
    }
  } else if (page.review) {
    step = {
      tone: 'done',
      title: 'Confirmed',
      text: `${by(page.review)}. The cost center can be approved.`,
      action: ['Take confirmation back', () => onReview(false), true],
    }
  } else if (page.status === 'submitted') {
    step = {
      tone: 'todo',
      title: 'Review',
      text: 'Submitted by its planners. Approval waits for HR to confirm the pay.',
      action: ['Confirm pay', () => onReview(true)],
    }
  } else {
    step = {
      tone: 'wait',
      title: 'With the planners',
      text: `Handed over (${by(page.handover)}). HR reviews the pay once the cost center is submitted.`,
      action: page.status === 'approved' ? undefined : ['Take back', () => onHandOver(false), true],
    }
  }
  return (
    <section className={`su-card pc-review ${step.tone}`}>
      <div>
        <strong>{step.title}</strong>
        <span className="su-hint">{step.text}</span>
      </div>
      {hr && step.action && (
        <button type="button" className={`su-btn${step.action[2] ? ' ghost' : ' primary'}`} disabled={busy} onClick={step.action[1]}>
          {step.action[0]}
        </button>
      )}
    </section>
  )
}

/** Why the page is read only, in the reader's terms. */
function lockText(page: PayPage): string {
  if (page.round_status === 'setup')
    return 'This round is still being set up. HR prepares pay meanwhile; you can change it once the controller opens the round.'
  if (page.round_status !== 'open') return `This round is ${page.round_status}: pay is shown as it was planned and can’t change.`
  if (!page.handover && page.status !== 'submitted' && page.status !== 'approved')
    return 'HR prepares this cost center’s pay; you can change it once HR hands it over.'
  if (page.status === 'submitted' || page.status === 'approved')
    return `${page.cost_center_code} is ${STATUS_LABEL[page.status].toLowerCase()}: pay can change again once the cost center is reopened.`
  return `Read only: ${page.lock_reason}.`
}

function PayDialog({
  page,
  position: p,
  canCharge,
  isHr,
  readOnly,
  onClose,
  onPreview,
  onSave,
}: {
  page: PayPage
  position: PayPosition
  canCharge: boolean
  isHr: boolean
  readOnly: boolean
  onClose: () => void
  onPreview: (pay: PayIn) => Promise<PayPosition>
  onSave: (
    salary: string | null,
    bonus: string | null,
    charged: string | null,
    hrSalary?: string | null,
    excluded?: number[],
  ) => Promise<string | null>
}) {
  const [salary, setSalary] = useState(p.salary ? format(p.salary) : '')
  const [bonus, setBonus] = useState(p.bonus ? format(p.bonus) : '')
  const [charged, setCharged] = useState(p.charged_to ?? '')
  const [hrSalary, setHrSalary] = useState(p.hr_salary ? format(p.hr_salary) : '')
  const hrValue = parse(hrSalary)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const salaryValue = parse(salary)
  const bonusValue = parse(bonus)
  const valid = salaryValue !== undefined && bonusValue !== undefined && (!isHr || hrValue !== undefined)
  const typed = p.typed === true
  const [excluded, setExcluded] = useState<number[]>(p.excluded_rules)
  const excludedChanged = excluded.join() !== p.excluded_rules.join()
  const dirty =
    !readOnly &&
    (salary !== (p.salary ? format(p.salary) : '') ||
      bonus !== (p.bonus ? format(p.bonus) : '') ||
      charged !== (p.charged_to ?? '') ||
      hrSalary !== (p.hr_salary ? format(p.hr_salary) : '') ||
      excludedChanged)
  const { request: dismiss, keyDown, guard, dialogRef } = useCloseGuard(dirty, onClose)

  // The breakdown follows the values typed here, recalculated by the server as a preview.
  const key = JSON.stringify([salaryValue, bonusValue, hrValue, excluded])
  const [shown, setShown] = useState<{ key: string; row: PayPosition }>({ key, row: p })
  const pending = !readOnly && valid && shown.key !== key
  // Values the server can't calculate: the breakdown stays dimmed, and says why.
  const [failed, setFailed] = useState<string | null>(null)
  useEffect(() => {
    if (readOnly || !valid || shown.key === key) return
    const pay: PayIn = {
      salary: salaryValue,
      bonus: bonusValue,
      ...(isHr ? { hr_salary: hrValue as string | null, excluded_rules: excluded } : {}),
    }
    let current = true
    const timer = window.setTimeout(() => {
      onPreview(pay).then(
        (row) => current && setShown({ key, row }),
        () => current && setFailed(key), // saving reports what is wrong
      )
    }, 250)
    return () => {
      current = false
      window.clearTimeout(timer)
    }
    // ``key`` stands for the values the preview depends on.
  }, [key, readOnly]) // eslint-disable-line react-hooks/exhaustive-deps

  async function submit() {
    if (!valid || readOnly) return
    setBusy(true)
    setError(
      await onSave(
        salaryValue,
        bonusValue,
        charged || null,
        isHr ? (hrValue as string | null) : undefined,
        isHr && excludedChanged ? excluded : undefined,
      ),
    )
    setBusy(false)
  }

  return (
    <>
      <div className="il-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && dismiss()}>
        <form
          className="il-dialog pc-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="pc-title"
          ref={dialogRef}
          tabIndex={-1}
          onKeyDown={keyDown}
          onSubmit={(e) => {
            e.preventDefault()
            void submit()
          }}
        >
          <header className="il-head">
            <div>
              <div className="su-eyebrow">Pay</div>
              <h3 id="pc-title">
                <span className="pl-code">{p.code}</span> {p.title}
                {p.person_name && <span className="ink-3"> · {p.person_name}</span>}
              </h3>
              <div className="ink-3 il-sub">
                {page.cost_center_code} {page.cost_center_name} · {p.staff_type} · {p.staff_category}
                {p.contract_percent && ` · ${Number(p.contract_percent)} %`}
              </div>
            </div>
            <button type="button" className="su-icon" aria-label="Close" title="Close (Esc)" onClick={dismiss}>
              ×
            </button>
          </header>
          {error && <div className="su-note error">{error}</div>}
          <div className="il-body pc-dialog-body">
            <div className="pc-compare">
              {isHr ? (
                <label className="su-field">
                  HR salary / month
                  <input
                    maxLength={LIMIT.number}
                    className={`su-input num${hrValue === undefined ? ' invalid' : ''}`}
                    inputMode="decimal"
                    value={hrSalary}
                    placeholder="none"
                    disabled={readOnly}
                    autoFocus
                    onChange={(e) => setHrSalary(e.target.value)}
                  />
                  <span className="su-hint">What the person earns today: from the staff list, or typed here. Only HR changes it.</span>
                </label>
              ) : (
                <div>
                  <span className="su-eyebrow">HR salary / month</span>
                  <strong>{p.hr_salary ? detail(p.hr_salary) : '–'}</strong>
                  <small>{p.hr_salary ? 'what the person earns today; only HR changes it' : 'none from HR'}</small>
                </div>
              )}
              <label className="su-field">
                {typed ? 'Amount / month' : 'Planned salary / month'}
                <input
                  maxLength={LIMIT.number}
                  className={`su-input num${salaryValue === undefined ? ' invalid' : ''}`}
                  inputMode="decimal"
                  value={salary}
                  placeholder={p.hr_salary ? `${format(p.hr_salary)} (HR salary)` : '0.00'}
                  disabled={readOnly}
                  autoFocus={!isHr}
                  onChange={(e) => setSalary(e.target.value)}
                />
                <span className="su-hint">
                  What the plan uses for the fiscal year, at the contract percentage. Blank: {p.hr_salary ? 'the HR salary' : '0'}.
                </span>
              </label>
            </div>
            {!typed && (
              <label className="su-field">
                Bonus for the year
                <input
                  maxLength={LIMIT.number}
                  className={`su-input num${bonusValue === undefined ? ' invalid' : ''}`}
                  inputMode="decimal"
                  value={bonus}
                  placeholder="none"
                  disabled={readOnly}
                  onChange={(e) => setBonus(e.target.value)}
                />
                <span className="su-hint">Spread over the months the position is worked, on the round’s bonus account.</span>
              </label>
            )}
            {canCharge && !readOnly && (
              <div className="su-field">
                Costs charged to
                <Select
                  label="Costs charged to"
                  value={charged}
                  onChange={setCharged}
                  searchable
                  options={[
                    { value: '', label: `${page.cost_center_code} ${page.cost_center_name} (its own)` },
                    ...page.charge_targets
                      .filter((t) => t.code !== page.cost_center_code)
                      .map((t) => ({ value: t.code, label: `${t.code} ${t.name}` })),
                  ]}
                />
                <span className="su-hint">
                  HR only. Charge a small group’s positions to a larger cost center, e.g. the department’s, so no total shows one person’s
                  pay.
                </span>
              </div>
            )}
            <div className="su-field">
              Calculation
              <span className="su-hint">
                {readOnly ? 'Accounting result for the year.' : 'Full preview of the accounting result.'}
                {isHr && !readOnly && !typed && ' Untick an item to exclude this position from the rule.'}
                {pending && failed === key && ' No preview for these values; saving says what is wrong.'}
              </span>
              <PayBreakdown
                page={page}
                position={shown.row}
                excluded={excluded}
                pending={pending}
                onExclude={
                  isHr && !readOnly
                    ? (rule, off) => setExcluded((xs) => (off ? [...xs, rule].sort((a, b) => a - b) : xs.filter((x) => x !== rule)))
                    : null
                }
              />
            </div>
          </div>
          <footer className="il-foot">
            {readOnly ? (
              <>
                <span className="su-hint">{lockText(page)}</span>
                <button type="button" className="su-btn" onClick={dismiss}>
                  Close
                </button>
              </>
            ) : (
              <>
                <span className="su-hint">Saving recomputes the totals; a change by anyone but HR withdraws HR’s confirmation.</span>
                <button type="button" className="su-btn ghost" onClick={dismiss}>
                  Cancel
                </button>
                <button type="submit" className="su-btn primary" disabled={!valid || busy}>
                  {busy ? 'Saving…' : 'Save'}
                </button>
              </>
            )}
          </footer>
        </form>
      </div>
      {guard}
    </>
  )
}

import { plural, t } from '@lingui/core/macro'
import { useState } from 'react'
import type { Position, PositionIn, Transfer, WorkforceSheet } from './api'
import { parseNumber } from './amounts'
import { span } from './periods'
import Select from './Select'
import Tile from './Tile'
import { FIELD, LIMIT } from './limits'
import { defaultStaffType } from './staffTypes'
import { useCloseGuard } from './closeGuard'
import { useUnsaved } from './unsaved'
import { DATE_LOCALE, LOCALE } from './locale'

// The positions of a cost center in a positions round (ADR 0020): the build-up of heads over the
// year, and the list of positions with their editor, transfers (ADR 0021) and removal.

const MONTH = new Intl.DateTimeFormat(LOCALE, { month: 'short', timeZone: 'UTC' })
const MONTH_YEAR = new Intl.DateTimeFormat(LOCALE, { month: 'short', year: 'numeric', timeZone: 'UTC' })
const DAY = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })

type Draft = {
  title: string
  person_name: string
  staff_type_code: string
  staff_category_code: string
  entry_date: string
  leave_date: string
  contract_percent: string
  is_plan: boolean
  is_replacement: boolean
  description: string
}

/** A contract % to start with: full time for internal staff, none for external staff (e.g.
 * freelancers, whose capacity is typed in hours, ADR 0027). */
const startingPercent = (external: boolean) => (external ? '' : '100')

function draftOf(p: Position | null, sheet: WorkforceSheet): Draft {
  const type = p?.staff_type_code ?? defaultStaffType(sheet)
  return {
    title: p?.title ?? '',
    person_name: p?.person_name ?? '',
    staff_type_code: type,
    staff_category_code: p?.staff_category_code ?? sheet.staff_categories[0]?.code ?? '',
    entry_date: p?.entry_date ?? '',
    leave_date: p?.leave_date ?? '',
    contract_percent: p?.contract_percent
      ? String(Number(p.contract_percent))
      : p
        ? ''
        : startingPercent(sheet.staff_types.find((x) => x.code === type)?.external ?? false),
    is_plan: p?.is_plan ?? true,
    is_replacement: p?.is_replacement ?? false,
    description: p?.description ?? '',
  }
}

function positionIn(d: Draft): PositionIn {
  const blank = (s: string) => (s.trim() ? s.trim() : null)
  return {
    title: d.title.trim(),
    person_name: blank(d.person_name),
    staff_type_code: d.staff_type_code,
    staff_category_code: d.staff_category_code,
    entry_date: blank(d.entry_date),
    leave_date: blank(d.leave_date),
    contract_percent: d.contract_percent.trim() ? (parseNumber(d.contract_percent) ?? d.contract_percent.trim()) : null,
    is_plan: d.is_plan,
    is_replacement: d.is_plan && d.is_replacement,
    description: blank(d.description),
  }
}

export default function Positions({
  sheet,
  open,
  saving,
  onTakeHr,
  onSave,
  onDelete,
  onTransfer,
  onWithdraw,
}: {
  sheet: WorkforceSheet
  open: boolean
  saving: boolean
  onTakeHr: () => Promise<boolean>
  onSave: (p: PositionIn, id: number | null) => Promise<boolean>
  onDelete: (p: Position) => Promise<boolean>
  onTransfer: (p: Position) => void
  onWithdraw: (x: Transfer) => void
}) {
  // The position being edited: its id, or "new"; null while none is.
  const [editing, setEditing] = useState<number | 'new' | null>(null)
  const [draft, setDraft] = useState<Draft>(() => draftOf(null, sheet))
  const [opened, setOpened] = useState<Draft>(draft) // the draft as the dialog opened
  const [filter, setFilter] = useState<'all' | 'plan' | 'staff'>('all')
  const [confirm, setConfirm] = useState<number | null>(null)
  const types = Object.fromEntries(sheet.staff_types.map((x) => [x.code, x]))
  const categories = Object.fromEntries(sheet.staff_categories.map((c) => [c.code, c.name]))
  const b = sheet.build_up
  const months = sheet.periods.map((p) => MONTH.format(new Date(p)))
  const shown = sheet.positions.filter((p) => filter === 'all' || (filter === 'plan') === p.is_plan)
  const external = types[draft.staff_type_code]?.external ?? false
  const percent = draft.contract_percent.trim()
  const valid = draft.title.trim() && draft.staff_type_code && draft.staff_category_code && (external || percent)

  const current = typeof editing === 'number' ? sheet.positions.find((p) => p.position_id === editing) : undefined
  const fromHr = current?.origin === 'hr'

  const dirty = editing !== null && JSON.stringify(draft) !== JSON.stringify(opened)
  useUnsaved(dirty)
  const { request: dismiss, keyDown, guard, dialogRef } = useCloseGuard(dirty, () => setEditing(null))

  function edit(p: Position | null) {
    const d = draftOf(p, sheet)
    setDraft(d)
    setOpened(d)
    setEditing(p ? p.position_id : 'new')
  }

  const plan = sheet.positions.filter((p) => p.is_plan)
  const total = (xs: number[] | undefined) => (xs ?? []).reduce((a, n) => a + n, 0)
  const end = sheet.periods.length ? MONTH_YEAR.format(new Date(sheet.periods[11])) : ''
  const entering = total(b?.entering)
  const newCount = total(b?.new)
  const replacements = total(b?.replacements)
  const movingIn = total(b?.moving_in)
  const movingOut = total(b?.moving_out)
  const others = entering - newCount - replacements - movingIn
  // Heads, not positions listed: start + entering − leaving = end.
  const tiles: { label: string; value: string; hint: string; tone?: string }[] = [
    { label: t`Start of the year`, value: String(b?.start ?? 0), hint: t`heads at the end of the year before` },
    {
      label: t({ message: 'Entering', comment: 'people joining in the year' }),
      value: `+${entering}`,
      hint: [
        plural(newCount, { one: '# new', other: '# new' }),
        plural(replacements, { one: '# replacement', other: '# replacements' }),
        movingIn ? plural(movingIn, { one: '# transferred in', other: '# transferred in' }) : '',
        others ? plural(others, { one: '# hired already', other: '# hired already' }) : '',
      ]
        .filter(Boolean)
        .join(' · '),
      tone: 'up',
    },
    {
      label: t({ message: 'Leaving', comment: 'people leaving in the year' }),
      value: `−${total(b?.leaving)}`,
      hint: movingOut
        ? `${t`no longer counted`} · ${plural(movingOut, { one: '# transferred out', other: '# transferred out' })}`
        : t`no longer counted`,
      tone: 'down',
    },
    { label: t`End of the year`, value: String(b?.end ?? 0), hint: t`heads at the end of ${end}` },
  ]

  return (
    <>
      <section className="su-card wf-buildup">
        <div className="fw-card-head">
          <h3>{t`Build-up`}</h3>
          <span className="su-hint">
            {plural(
              { count: plan.length },
              {
                one: '# plan position · headcount changes month to month by entering minus leaving',
                other: '# plan positions · headcount changes month to month by entering minus leaving',
              },
            )}
          </span>
        </div>
        <div className="tiles wf-tiles">
          {tiles.map((x) => (
            <Tile key={x.label} value={x.value} label={x.label} hint={x.hint} tone={x.tone} />
          ))}
        </div>
        {b && (
          <div className="tbl-scroll">
            <table className="tbl wf-months">
              <thead>
                <tr>
                  <th />
                  {months.map((m, i) => (
                    <th key={i} className="num">
                      {m}
                    </th>
                  ))}
                  <th className="num">{t`Year`}</th>
                </tr>
              </thead>
              <tbody>
                {(
                  [
                    [t({ message: 'Entering', comment: 'people joining in the year' }), b.entering, 'add', false],
                    [t`of them new`, b.new, 'add', true],
                    [t`of them replacements`, b.replacements, 'add', true],
                    [t`of them transferred in`, b.moving_in, 'add', true],
                    [t({ message: 'Leaving', comment: 'people leaving in the year' }), b.leaving, 'rem', false],
                    [t`of them transferred out`, b.moving_out, 'rem', true],
                  ] as const
                ).map(([label, values, tone, part], row) => {
                  // Leaving lowers the headcount: shown negative, as on its tile.
                  const signed = (n: number) => (tone === 'rem' ? `−${n}` : String(n))
                  const year = values.reduce((a, n) => a + n, 0)
                  return (
                    <tr key={row} className={part ? 'wf-sub' : undefined}>
                      <td>{label}</td>
                      {values.map((n, i) => (
                        <td key={i} className={n ? `num ${tone}` : 'num muted'}>
                          {n ? signed(n) : '·'}
                        </td>
                      ))}
                      <td className={year ? `num ${tone}` : 'num muted'}>
                        <strong>{year ? signed(year) : '·'}</strong>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="su-card wf-positions">
        <div className="fw-card-head">
          <h3>{t`Positions`}</h3>
          <div className="seg" role="group" aria-label={t`Show`}>
            {(
              [
                ['all', t`All`, sheet.positions.length],
                ['staff', t`Staff`, sheet.positions.length - plan.length],
                ['plan', t`Plan positions`, plan.length],
              ] as const
            ).map(([value, label, count]) => (
              <button key={value} type="button" aria-pressed={filter === value} onClick={() => setFilter(value)}>
                {label} <span className="count">{count}</span>
              </button>
            ))}
          </div>
          <span className="cp-grow" />
          {open && sheet.hr_available > 0 && (
            <button type="button" className="su-btn" disabled={saving} onClick={() => void onTakeHr()}>
              {t`Add staff from HR (${{ hr_available: sheet.hr_available }})`}
            </button>
          )}
          {open && (
            <button type="button" className="su-btn primary" onClick={() => edit(null)}>
              <span className="pl-plus">+</span> {t`Add position`}
            </button>
          )}
        </div>

        {editing !== null && (
          <div className="il-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && dismiss()}>
            <form
              className="il-dialog wf-dialog"
              role="dialog"
              aria-modal="true"
              aria-labelledby="wf-edit-title"
              ref={dialogRef}
              tabIndex={-1}
              onKeyDown={keyDown}
              onSubmit={(e) => {
                e.preventDefault()
                if (!valid) return
                void onSave(positionIn(draft), editing === 'new' ? null : editing).then((ok) => ok && setEditing(null))
              }}
            >
              <header className="il-head">
                <div>
                  <div className="su-eyebrow">{editing === 'new' ? t`New position` : t`Edit position`}</div>
                  <h3 id="wf-edit-title">
                    {current && <span className="pl-code">{current.code}</span>} {draft.title.trim() || t`Untitled position`}
                  </h3>
                  <div className="ink-3 il-sub">
                    {sheet.cost_center_code} {sheet.cost_center_name}
                  </div>
                </div>
                <button type="button" className="su-icon" aria-label={t`Close`} title={t`Close (Esc)`} onClick={dismiss}>
                  ×
                </button>
              </header>
              <div className="il-body wf-editor">
                <div className="wf-grid">
                  <label className="su-field wf-title">
                    {t`Position (title)`}
                    <input
                      maxLength={FIELD.title}
                      className="su-input"
                      value={draft.title}
                      onChange={(e) => setDraft({ ...draft, title: e.target.value })}
                      required
                      autoFocus
                    />
                  </label>
                  <label className="su-field">
                    {t`Name`}
                    <input
                      maxLength={FIELD.person}
                      className="su-input"
                      value={draft.person_name}
                      placeholder={draft.is_plan ? t`vacant` : ''}
                      disabled={fromHr}
                      onChange={(e) => setDraft({ ...draft, person_name: e.target.value })}
                    />
                  </label>
                  <label className="su-field wf-code">
                    {t`Number`}
                    <input maxLength={LIMIT.code} className="su-input" value={current?.code ?? t`given on saving`} disabled />
                  </label>
                  <div className="su-field">
                    {t`Staff type`}
                    <Select
                      label={t`Staff type`}
                      value={draft.staff_type_code}
                      onChange={(v) => {
                        // A contract % still at the starting value follows the staff type.
                        const starting = draft.contract_percent === startingPercent(external)
                        const next = types[v]?.external ?? false
                        setDraft({
                          ...draft,
                          staff_type_code: v,
                          contract_percent: starting ? startingPercent(next) : draft.contract_percent,
                        })
                      }}
                      options={sheet.staff_types.map((x) => ({ value: x.code, label: x.name, hint: x.external ? t`external` : undefined }))}
                    />
                  </div>
                  <div className="su-field">
                    {t`Category`}
                    <Select
                      label={t`Category`}
                      value={draft.staff_category_code}
                      searchable
                      onChange={(v) => setDraft({ ...draft, staff_category_code: v })}
                      options={sheet.staff_categories.map((c) => ({ value: c.code, label: c.name }))}
                    />
                  </div>
                  <label className="su-field wf-pct">
                    {external ? t`Contract % (optional)` : t`Contract %`}
                    <input
                      maxLength={LIMIT.number}
                      className="su-input"
                      inputMode="decimal"
                      value={draft.contract_percent}
                      onChange={(e) => setDraft({ ...draft, contract_percent: e.target.value })}
                      required={!external}
                    />
                  </label>
                  <label className="su-field">
                    {t`Entry date`}
                    <input
                      className="su-input"
                      type="date"
                      value={draft.entry_date}
                      disabled={fromHr}
                      onChange={(e) => setDraft({ ...draft, entry_date: e.target.value })}
                    />
                  </label>
                  <label className="su-field">
                    {t`Leave date`}
                    <input
                      className="su-input"
                      type="date"
                      value={draft.leave_date}
                      onChange={(e) => setDraft({ ...draft, leave_date: e.target.value })}
                    />
                  </label>
                  <div className="su-field wf-flags">
                    <label className={`md-check${fromHr ? ' wf-off' : ''}`}>
                      <input
                        type="checkbox"
                        checked={draft.is_plan}
                        disabled={fromHr}
                        onChange={(e) =>
                          setDraft({ ...draft, is_plan: e.target.checked, is_replacement: e.target.checked && draft.is_replacement })
                        }
                      />
                      {t`Plan position (still to fill)`}
                    </label>
                    <label className={`md-check${draft.is_plan ? '' : ' wf-off'}`}>
                      <input
                        type="checkbox"
                        disabled={!draft.is_plan}
                        checked={draft.is_plan && draft.is_replacement}
                        onChange={(e) => setDraft({ ...draft, is_replacement: e.target.checked })}
                      />
                      {t`Replaces a leaver`}
                    </label>
                  </div>
                  <label className="su-field wf-desc">
                    {t`Description`}
                    <textarea
                      maxLength={FIELD.text}
                      className="su-input"
                      rows={2}
                      value={draft.description}
                      onChange={(e) => setDraft({ ...draft, description: e.target.value })}
                    />
                  </label>
                </div>
              </div>
              <footer className="il-foot">
                <span className="su-hint">
                  {fromHr
                    ? t`Taken from HR: number, name and entry date are HR’s. Plan its leaving with the leave date.`
                    : t`Blank dates mean “before the year” and “stays”. A position counts in a month when active on its last day.`}
                </span>
                <button type="button" className="su-btn ghost" onClick={dismiss}>
                  {t`Cancel`}
                </button>
                <button type="submit" className="su-btn primary" disabled={!valid || saving}>
                  {editing === 'new' ? t`Add position` : t`Save position`}
                </button>
              </footer>
            </form>
          </div>
        )}
        {guard}

        {sheet.positions.length === 0 ? (
          <p className="su-hint wf-empty">
            {t`No positions yet.`}{' '}
            {open && (sheet.hr_available > 0 ? t`Start from HR’s staff list, or add them one by one.` : t`Add them one by one.`)}
          </p>
        ) : (
          <div className="tbl-scroll">
            <table className="tbl wf-table">
              <thead>
                <tr>
                  <th>{t`Position`}</th>
                  <th>{t`Name`}</th>
                  <th>{t`Type · category`}</th>
                  <th>{t`Entry`}</th>
                  <th>{t`Leave`}</th>
                  <th className="num">{t`Contract`}</th>
                  <th>{t({ message: 'Counted', comment: 'the months a position counts in the headcount' })}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {shown.map((p) => (
                  <tr key={p.position_id} className={editing === p.position_id ? 'fw-current' : undefined}>
                    <td>
                      <span className="wf-pos">
                        <span className="code">{p.code}</span>
                        <strong>{p.title}</strong>
                        {p.is_plan && (
                          <span className={`su-pill ${p.is_replacement ? 'submitted' : 'in_progress'}`}>
                            {p.is_replacement ? t`Replacement` : t`New`}
                          </span>
                        )}
                        {p.transferred_from && (
                          <span className="su-pill neutral" title={t`Transferred here from ${{ transferred_from: p.transferred_from }}`}>
                            {t`from ${{ transferred_from: p.transferred_from }}`}
                          </span>
                        )}
                        {p.transferred_to && (
                          <span
                            className="su-pill approved"
                            title={t`Transferred to ${{ transferred_to: p.transferred_to }}; it stays as it was transferred`}
                          >
                            {t`Transferred to ${{ transferred_to: p.transferred_to }}`}
                          </span>
                        )}
                      </span>
                      {p.transfer && (
                        <span className="tr-pending">
                          <span className="su-pill submitted">{t`Transfer pending`}</span>
                          {p.transfer.starts
                            ? t`to ${{ cost_center: p.transfer.to_code }} from ${{ date: DAY.format(new Date(p.transfer.starts)) }}`
                            : t`to ${{ cost_center: p.transfer.to_code }}, whole year`}{' '}
                          · {t`waits for ${{ cost_center: p.transfer.to_code }} to accept`}
                          {p.transfer.can_cancel && (
                            <button type="button" className="tr-link" onClick={() => onWithdraw(p.transfer!)}>
                              {t`Withdraw`}
                            </button>
                          )}
                        </span>
                      )}
                      {p.description && <span className="wf-note">{p.description}</span>}
                    </td>
                    <td className={p.person_name ? undefined : 'muted'}>{p.person_name ?? t`vacant`}</td>
                    <td>
                      {types[p.staff_type_code]?.name ?? p.staff_type_code}
                      <span className="muted"> · {categories[p.staff_category_code] ?? p.staff_category_code}</span>
                    </td>
                    <td className="wf-date">
                      {p.entry_date ? (
                        DAY.format(new Date(p.entry_date))
                      ) : (
                        <span className="muted">{t({ message: 'before', comment: 'employed since before the year' })}</span>
                      )}
                    </td>
                    <td className="wf-date">
                      {p.leave_date ? DAY.format(new Date(p.leave_date)) : <span className="muted">{t`stays`}</span>}
                    </td>
                    <td className="num">{p.contract_percent ? `${Number(p.contract_percent)} %` : <span className="muted">–</span>}</td>
                    <td>
                      <span
                        className="wf-dots"
                        aria-label={
                          p.counted.every(Boolean)
                            ? t`All year`
                            : plural({ count: p.counted.filter(Boolean).length }, { one: '# month', other: '# months' })
                        }
                        title={[
                          p.counted.some(Boolean)
                            ? p.counted.every(Boolean)
                              ? t`Counted all year`
                              : t`Counted here ${{ months: runOf(p.counted, sheet.periods) }}`
                            : t`Not counted in this year`,
                          p.elsewhere.some(Boolean)
                            ? t`at ${{ cost_center: p.transferred_to ?? p.transferred_from ?? '' }} ${{ months: runOf(p.elsewhere, sheet.periods) }} (hatched)`
                            : '',
                        ]
                          .filter(Boolean)
                          .join(', ')}
                      >
                        {p.counted.map((c, i) => (
                          <i key={i} className={c ? 'on' : p.elsewhere[i] ? 'moved' : undefined} />
                        ))}
                      </span>
                    </td>
                    <td className="right">
                      {open && (
                        <span className="btn-row">
                          {!p.transferred_to && (
                            <button type="button" className="su-btn ghost sm" onClick={() => edit(p)}>
                              {t`Edit`}
                            </button>
                          )}
                          {p.transferable && (
                            <button type="button" className="su-btn ghost sm" onClick={() => onTransfer(p)}>
                              {t`Transfer`}
                            </button>
                          )}
                          {p.transferred_to ? null : !p.removable ? (
                            <span
                              className="wf-hr"
                              title={t`Taken from HR: only a controller removes it. Plan its leaving with the leave date.`}
                            >
                              {t`HR`}
                            </span>
                          ) : confirm === p.position_id ? (
                            <button
                              type="button"
                              className="su-btn sm danger"
                              onClick={() => void onDelete(p).then(() => setConfirm(null))}
                              onBlur={() => setConfirm(null)}
                            >
                              {t`Delete?`}
                            </button>
                          ) : (
                            <button type="button" className="su-btn ghost sm danger" onClick={() => setConfirm(p.position_id)}>
                              {t`Delete`}
                            </button>
                          )}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  )
}

/** "Mar–Dec 2026": the months a position counts in, first to last. */
function runOf(counted: boolean[], periods: string[]): string {
  const first = counted.indexOf(true)
  const lastMonth = counted.lastIndexOf(true)
  return span(periods, first, lastMonth)
}

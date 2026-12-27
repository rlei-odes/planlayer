import { plural, t } from '@lingui/core/macro'
import { useCallback, useEffect, useRef, useState } from 'react'
import { detail, format, number, parseNumber, sum } from './amounts'
import { api, type LineRef, type Staff, type StaffPosition, errorText } from './api'
import Select, { type Option } from './Select'
import { LIMIT } from './limits'

// The capacity page's workforce tab (ADR 0027): the productive hours of a cost center's
// positions and the line each one's go to. The server computes the hours and writes them to
// the lines on every change.

type Message = { kind: 'error' | 'ok'; text: string }

/** A percentage without trailing zeros: "80.00" is "80", "62.50" is "62.5". */
function pct(value: string | null): string {
  return value === null ? '' : number(Number(value), 2)
}

const lineKey = (wc: string | null, at: string | null) => (wc && at ? `${wc}|${at}` : '')

function lineOf(key: string): LineRef | null {
  if (!key) return null
  const [work_center_code, activity_type_code] = key.split('|')
  return { work_center_code, activity_type_code }
}

/** Moves the focus to the entry field of another row of the positions table. */
function focusRow(row: number) {
  const next = document.querySelector<HTMLInputElement>(`input[data-entry-row="${row}"]`)
  next?.focus()
  next?.select()
}

/** A number typed into a form or table: saved when it changed, on leaving the field. In the
 * positions table (``row``), Enter and arrow down go to the next row, arrow up to the one above. */
function NumberInput({
  value,
  unit,
  placeholder,
  label,
  disabled,
  row,
  onSave,
}: {
  value: string | null
  unit: string
  placeholder?: string
  label: string
  disabled: boolean
  row?: number
  onSave: (value: string | null) => void
}) {
  const shown = pct(value)
  function commit(raw: string) {
    const next = raw.trim()
    if (next === shown) return
    // Read in the user's format: "1,600" is shown with a group separator. Text that is not a
    // number goes as typed, for the server to refuse with its message.
    const parsed = parseNumber(next)
    onSave(parsed === undefined ? next : parsed)
  }
  return (
    <span className="cw-pct">
      <input
        maxLength={LIMIT.number}
        key={shown}
        className="su-input"
        inputMode="decimal"
        defaultValue={shown}
        placeholder={placeholder}
        aria-label={label}
        disabled={disabled}
        data-entry-row={row}
        onFocus={(e) => e.currentTarget.select()}
        onBlur={(e) => commit(e.target.value)}
        onKeyDown={(e) => {
          const down = e.key === 'Enter' || e.key === 'ArrowDown'
          if (!down && e.key !== 'ArrowUp') return
          e.preventDefault()
          if (row === undefined) e.currentTarget.blur()
          else focusRow(down ? row + 1 : row - 1)
        }}
      />
      <span className="ink-3">{unit}</span>
    </span>
  )
}

export default function CapacityWorkforce({
  version,
  unit,
  onChanged,
}: {
  version: string
  unit: string
  /** Hours changed: the sheet and the cost center's status follow. */
  onChanged: () => void
}) {
  const [view, setView] = useState<Staff | null>(null)
  const [message, setMessage] = useState<Message | null>(null)
  // Saves run one after the other, so that typing down a column keeps its order.
  const queue = useRef<Promise<void>>(Promise.resolve())
  const saved = useRef<Staff | null>(null) // the view as loaded or as the last save returned it

  const load = useCallback(() => {
    api.capacityStaff(version, unit).then(
      (v) => {
        saved.current = v
        setView(v)
      },
      (e: unknown) => setMessage({ kind: 'error', text: errorText(e) }),
    )
  }, [version, unit])
  useEffect(load, [load])

  /** HR's people of the cost center as its positions, as on the Workforce page. */
  async function addFromHr() {
    try {
      const sheet = await api.staffFromHr(version, unit)
      if (sheet.positions.length === 0) setMessage({ kind: 'ok', text: t`HR’s staff list has nobody on ${unit} in the round’s year.` })
      load()
      onChanged()
    } catch (e) {
      setMessage({ kind: 'error', text: errorText(e) })
    }
  }

  function apply(save: (current: Staff | null) => Promise<Staff>) {
    queue.current = queue.current.then(async () => {
      try {
        // The view as the save before left it: a change queued behind another builds on it.
        const next = await save(saved.current)
        saved.current = next
        setView(next)
        setMessage(null)
        onChanged()
      } catch (e) {
        setMessage({ kind: 'error', text: errorText(e) })
        load()
      }
    })
  }

  if (!view) return message ? <div className="su-note error pl-note">{message.text}</div> : null

  const open = view.lock_reason === null
  // A line with work center hours takes no positions: their hours would replace the typed ones.
  const lines: Option[] = view.lines.map((l) => ({
    value: lineKey(l.work_center_code, l.activity_type_code),
    label: `${l.work_center_code} ${l.work_center_name} · ${l.activity_type_name}`,
    hint: l.typed ? t`Has work center hours` : `${l.rate} / h`,
    disabled: l.typed,
  }))
  const fallback = view.lines.find(
    (l) => lineKey(l.work_center_code, l.activity_type_code) === lineKey(view.default_work_center_code, view.default_activity_type_code),
  )
  const defaultLabel = fallback ? `Default · ${fallback.work_center_code} ${fallback.activity_type_name}` : 'Default · none'
  const defaultLine = lineOf(lineKey(view.default_work_center_code, view.default_activity_type_code))

  function saveDefaults(change: { line?: LineRef | null; percent?: string | null }) {
    apply((current) => {
      // What isn't changed is taken as the saves before left it, as for a position.
      const now = current ?? view
      if (now === null) throw new Error(t`the staff view is not loaded`)
      const body = {
        line: change.line !== undefined ? change.line : lineOf(lineKey(now.default_work_center_code, now.default_activity_type_code)),
        percent: change.percent !== undefined ? change.percent : now.default_percent,
      }
      return api.saveStaffDefaults(version, unit, body)
    })
  }
  function savePosition(p: StaffPosition, change: { line?: LineRef | null; percent?: string | null; hours?: string | null }) {
    apply((current) => {
      // What isn't changed is taken from the position as the saves before left it, not as it
      // was drawn: a percentage just typed stays when a line is chosen right after.
      const now = current?.positions.find((x) => x.position_id === p.position_id) ?? p
      const body = {
        line: change.line !== undefined ? change.line : own(now),
        percent: change.percent !== undefined ? change.percent : now.productive_percent,
        hours: change.hours !== undefined ? change.hours : now.typed_hours,
      }
      return api.saveStaffPosition(version, unit, p.position_id, body)
    })
  }
  const own = (p: StaffPosition) => lineOf(lineKey(p.work_center_code, p.activity_type_code))
  const staffed = view.lines.filter((l) => l.hours !== null)
  // Positions that would give hours but have no line, their own or the default: not counted.
  const positive = (v: string | null) => v !== null && Number(v) > 0
  const lineless = (p: StaffPosition) =>
    !own(p) &&
    !defaultLine &&
    (p.contract_percent === null ? positive(p.typed_hours) : positive(p.productive_percent ?? view.default_percent))
  const uncounted = view.positions.filter(lineless).length

  return (
    <>
      {view.lock_reason && (
        <div className="su-note pl-note">
          <strong>{t`Read only:`}</strong> {view.lock_reason}.
        </div>
      )}
      {message && <div className={`su-note ${message.kind} pl-note`}>{message.text}</div>}

      <section className="su-card cw-card">
        <h3>{t`Defaults`}</h3>
        <p className="su-hint">
          {view.fte_hours
            ? t`${{ fte_hours: format(view.fte_hours) }} hours per FTE a year, from the round’s setup.`
            : t`No hours per FTE set in the round’s setup.`}{' '}
          {t`Positions without their own line or share take these.`}
        </p>
        <div className="su-body su-row cw-fields">
          <div className="su-field cw-w-line">
            {t`Line`}
            <Select
              label={t`Default line`}
              value={lineKey(view.default_work_center_code, view.default_activity_type_code)}
              options={[{ value: '', label: t`None` }, ...lines]}
              disabled={!open}
              onChange={(key) => saveDefaults({ line: lineOf(key) })}
            />
          </div>
          <div className="su-field">
            {t`Productive share`}
            <NumberInput
              value={view.default_percent}
              unit="%"
              label={t`Default productive share`}
              disabled={!open}
              onSave={(percent) => saveDefaults({ percent })}
            />
          </div>
        </div>
      </section>

      <section className="su-card cw-card">
        <h3>{t`Positions`}</h3>
        <p className="su-hint">
          {t`Hours = hours per FTE × contract % × productive share, for the days a position is active. Without a contract %: the year’s hours.`}
        </p>
        {uncounted > 0 && (
          <div className="su-note warn">
            {plural(uncounted, {
              one: '# position has a productive share or hours but no line: not counted.',
              other: '# positions have a productive share or hours but no line: not counted.',
            })}{' '}
            {t`Choose a default line or a line per position.`}
          </div>
        )}
        {view.positions.length === 0 ? (
          <div className="su-empty cw-none">
            <span>{t`No positions on ${{ cost_center_code: view.cost_center_code }} yet. Start from HR’s staff list, or add them on the Workforce page.`}</span>
            {!view.lock_reason && (
              <button type="button" className="su-btn sm" onClick={() => void addFromHr()}>
                {t`Add staff from HR`}
              </button>
            )}
          </div>
        ) : (
          <div className="tbl-scroll">
            <table className="tbl cw-table">
              <thead>
                <tr>
                  <th>{t`Number`}</th>
                  <th>{t`Position`}</th>
                  <th>{t`Type`}</th>
                  <th className="num">{t`Contract`}</th>
                  <th>{t`Productive`}</th>
                  <th>{t`Line`}</th>
                  <th className="num">{t`Hours`}</th>
                </tr>
              </thead>
              <tbody>
                {view.positions.map((p, i) => (
                  <tr key={p.position_id}>
                    <td className="pl-code">{p.code}</td>
                    <td>
                      {p.title}
                      {p.person_name && <span className="ink-3"> · {p.person_name}</span>}
                      {(p.entry_date || p.leave_date) && (
                        <div className="su-hint">
                          {p.entry_date && `from ${p.entry_date}`}
                          {p.entry_date && p.leave_date && ' · '}
                          {p.leave_date && `until ${p.leave_date}`}
                        </div>
                      )}
                    </td>
                    <td>{p.staff_type}</td>
                    <td className="num">{p.contract_percent === null ? '' : `${pct(p.contract_percent)} %`}</td>
                    <td>
                      {p.contract_percent === null ? (
                        <NumberInput
                          value={p.typed_hours}
                          unit="h"
                          label={t`Hours of ${{ code: p.code }} a year`}
                          disabled={!open}
                          row={i}
                          onSave={(hours) => savePosition(p, { hours })}
                        />
                      ) : (
                        <NumberInput
                          value={p.productive_percent}
                          unit="%"
                          placeholder={pct(view.default_percent)}
                          label={t`Productive share of ${{ code: p.code }}`}
                          disabled={!open}
                          row={i}
                          onSave={(percent) => savePosition(p, { percent })}
                        />
                      )}
                    </td>
                    <td className="cw-line">
                      <Select
                        variant="compact"
                        label={t`Line of ${{ code: p.code }}`}
                        value={lineKey(p.work_center_code, p.activity_type_code)}
                        options={[{ value: '', label: defaultLabel }, ...lines]}
                        disabled={!open}
                        onChange={(key) => savePosition(p, { line: lineOf(key) })}
                      />
                    </td>
                    <td className="num">{lineless(p) ? <span className="cw-noline">{t`no line`}</span> : detail(p.hours)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <td colSpan={6}>{t`Total`}</td>
                  <td className="num">{detail(sum(view.positions.map((p) => p.hours)))}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </section>

      {staffed.length > 0 && (
        <section className="su-card cw-card">
          <h3>{t`Lines`}</h3>
          <p className="su-hint">{t`Hours from the positions, per line.`}</p>
          <div className="tbl-scroll">
            <table className="tbl cw-table">
              <thead>
                <tr>
                  <th>{t`Line`}</th>
                  <th className="num">{t`Rate / h`}</th>
                  <th className="num">{t`Hours`}</th>
                </tr>
              </thead>
              <tbody>
                {staffed.map((l) => (
                  <tr key={lineKey(l.work_center_code, l.activity_type_code)}>
                    <td>
                      <span className="pl-code">{l.work_center_code}</span> {l.work_center_name} · {l.activity_type_name}
                    </td>
                    <td className="num">{l.rate === null ? '' : format(l.rate)}</td>
                    <td className="num">{detail(l.hours)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  )
}

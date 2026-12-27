import { plural, t } from '@lingui/core/macro'
import { type ReactNode, useState } from 'react'
import { api, type Version, errorText } from './api'
import { type SetupDraft, type WorkforceMode } from './setupTypes'
import { LIMIT } from './limits'

// Workforce planning on the setup page (ADR 0020): the round's mode, staff from HR, and personnel
// costs from the positions (ADR 0022).

const WORKFORCE_MODES: { value: WorkforceMode; label: string; text: string }[] = [
  { value: 'fte', label: t`FTE`, text: t`Full-time equivalents per staff type × category and month.` },
  { value: 'headcount', label: t`Headcount`, text: t`Heads per staff type × category and month.` },
  { value: 'both', label: t`FTE and headcount`, text: t`Both, side by side on one sheet.` },
  {
    value: 'positions',
    label: t`Positions`,
    text: t`Planners list each position: who, from when to when, at what contract %. FTE and headcount roll up from them.`,
  },
]

/** Workforce planning (ADR 0020): the round's mode, and HR's staff as a start for positions. Off
 * is the module's switch on the step. */
export function Workforce({
  draft,
  setDraft,
  saved,
  savedPersonnel,
  round,
  onNote,
  was,
}: {
  draft: SetupDraft
  setDraft: (d: SetupDraft) => void
  saved: WorkforceMode | null
  savedPersonnel: boolean
  round: Version
  onNote: (n: { kind: 'ok' | 'error' | 'warn'; text: string }) => void
  was?: ReactNode
}) {
  const [taking, setTaking] = useState(false)
  const mode = draft.workforce_mode ?? ''
  const changing = saved !== null && (draft.workforce_mode ?? null) !== saved

  async function takeAll() {
    setTaking(true)
    try {
      const { added } = await api.workforceFromHr(round.code)
      onNote({
        kind: 'ok',
        text: added
          ? plural(added, {
              one: '# person from HR’s staff list added as a position of their cost center.',
              other: '# people from HR’s staff list added as positions of their cost centers.',
            })
          : t`Every person in HR’s staff list is a position already, or their cost center can’t be changed.`,
      })
    } catch (e) {
      onNote({ kind: 'error', text: errorText(e) })
    } finally {
      setTaking(false)
    }
  }

  return (
    <section className="su-card">
      <h3>
        {t`Mode`} {was}
      </h3>
      <p className="su-hint">{t`How planners plan their workforce.`}</p>
      <div className="su-body wf-modes" role="radiogroup" aria-label={t`Workforce mode`}>
        {WORKFORCE_MODES.map((m) => (
          <label key={m.value} className={`wf-mode${mode === m.value ? ' on' : ''}`}>
            <input
              type="radio"
              name="workforce-mode"
              checked={mode === m.value}
              onChange={() =>
                setDraft({
                  ...draft,
                  workforce_mode: m.value,
                  // Personnel costs and hours from the workforce come from positions: another mode
                  // turns them off.
                  personnel_costs: m.value === 'positions' && !!draft.personnel_costs,
                  capacity_workforce: m.value === 'positions' ? draft.capacity_workforce : [],
                })
              }
            />
            <span>
              <strong>{m.label}</strong>
              <span className="su-hint">{m.text}</span>
            </span>
          </label>
        ))}
      </div>
      {changing && (
        <div className="su-note warn">
          {round.status === 'setup'
            ? t`Saving clears the workforce values, lines and positions this round has so far.`
            : t`An open round with workforce values or positions keeps its mode; the save is refused while there are any.`}
        </div>
      )}
      {mode === 'positions' && (
        <div className="su-body">
          <label className={`wf-mode wf-personnel${draft.personnel_costs ? ' on' : ''}`}>
            <input
              type="checkbox"
              checked={!!draft.personnel_costs}
              onChange={(e) => setDraft({ ...draft, personnel_costs: e.target.checked })}
            />
            <span>
              <strong>{t`Personnel costs from the positions`}</strong>
              <span className="su-hint">
                {t`Pay per position with the round’s rules, written to the personnel accounts. Read by HR and the cost center’s owner only.`}
                {savedPersonnel &&
                  !draft.personnel_costs &&
                  (round.status === 'setup'
                    ? ` ${t`Saving clears the rules, the pay and the values they wrote.`}`
                    : ` ${t`An open round with personnel cost values keeps them; the save is refused.`}`)}
              </span>
            </span>
          </label>
          <label className="su-field wf-fte-hours">
            {t`Hours per FTE a year`}
            <input
              maxLength={LIMIT.number}
              className="su-input"
              inputMode="decimal"
              value={draft.fte_hours ?? ''}
              placeholder="e.g. 1800"
              onChange={(e) => setDraft({ ...draft, fte_hours: e.target.value.trim() === '' ? null : e.target.value })}
            />
            <span className="su-hint">{t`Worked by a full-time position; the base of capacity from the workforce.`}</span>
          </label>
        </div>
      )}
      {saved === 'positions' && !changing && (
        <div className="su-body su-row">
          <button type="button" className="su-btn" disabled={taking || round.status === 'closed'} onClick={() => void takeAll()}>
            {taking ? t`Adding…` : t`Add staff from HR`}
          </button>
          <span className="su-hint">
            {t`For every planned cost center: the people in HR’s staff list active in ${{ fiscal_year: round.fiscal_year }} who aren’t positions yet. Planners can do the same on their sheet.`}
          </span>
        </div>
      )}
    </section>
  )
}

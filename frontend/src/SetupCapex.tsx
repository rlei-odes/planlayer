import { t } from '@lingui/core/macro'
import type { ReactNode } from 'react'
import { type Version } from './api'
import { type SetupDraft } from './setupTypes'
import { LIMIT } from './limits'
import { formatNumber } from './amounts'

// Capex planning on the setup page (ADR 0028): the threshold above which an investment is better
// planned as a large project, and whether planners schedule cash out. On or off is the module's
// switch on the step.

export function Capex({
  draft,
  setDraft,
  round,
  was,
}: {
  draft: SetupDraft
  setDraft: (d: SetupDraft) => void
  round: Version
  was?: ReactNode
}) {
  const capex = draft.capex ?? null
  if (!capex) return null
  return (
    <section className="su-card">
      <h3>
        {t`Options`} {was}
      </h3>
      <p className="su-hint">
        {t`Name, type, cost center, priority, start and amount per investment; large projects group lines with their own dates.`}
      </p>
      <div className="su-body cx-setup">
        <label className="su-field">
          {t`Large project from`}
          <input
            maxLength={LIMIT.number}
            className="su-input"
            inputMode="decimal"
            value={capex.project_threshold ?? ''}
            placeholder={t`e.g. ${{ amount: formatNumber('1000000') }}`}
            onChange={(e) =>
              setDraft({ ...draft, capex: { ...capex, project_threshold: e.target.value.trim() === '' ? null : e.target.value } })
            }
          />
          <span className="su-hint">{t`A single investment above it is flagged for a breakdown into a large project.`}</span>
        </label>
        <label className={`wf-mode${capex.cash_out ? ' on' : ''}`}>
          <input
            type="checkbox"
            checked={!!capex.cash_out}
            onChange={(e) => setDraft({ ...draft, capex: { ...capex, cash_out: e.target.checked } })}
          />
          <span>
            <strong>{t`Cash-out schedule`}</strong>
            <span className="su-hint">
              {round.grain === 'quarter'
                ? t`Planners spread each investment’s amount over the quarters of ${{ year: round.fiscal_year }}, and ${{ next: round.fiscal_year + 1 }} as one period.`
                : t`Planners spread each investment’s amount over the months of ${{ year: round.fiscal_year }}, and ${{ next: round.fiscal_year + 1 }} as one period.`}
            </span>
          </span>
        </label>
      </div>
    </section>
  )
}

import { t } from '@lingui/core/macro'
import { Switch } from './ScopeTabs'
import { type Context, type ModuleId, moduleOn, summary } from './setupGuide'
import type { SetupDraft } from './setupTypes'

// The modules a round plans (ADR 0013, 0020, 0028, 0038): one card each, on or off, with what the
// draft sets up and what the previous round had. A module's settings are in its own step.

const MODULES: { id: ModuleId; title: string; hint: string }[] = [
  {
    id: 'cost_center_planning',
    title: t`Cost center planning`,
    hint: t`Costs per cost center and account, next to their comparison columns. Every round plans them.`,
  },
  {
    id: 'workforce',
    title: t`Workforce`,
    hint: t`FTE and headcount per cost center, entered or from positions; personnel costs from the positions.`,
  },
  { id: 'capacity', title: t`Capacity`, hint: t`Hours of productive cost centers, credited to the activity accounts.` },
  { id: 'capex', title: t`Capex`, hint: t`Investments per cost center, confirmed by approvers and controllers.` },
  { id: 'sales', title: t`Sales`, hint: t`Sales and order intake per entity, on lines by business line, customer, product or country.` },
]

export function Modules({
  draft,
  saved,
  ctx,
  reference,
  onToggle,
  onOpen,
}: {
  draft: SetupDraft
  saved: SetupDraft
  ctx: Context
  reference: { name: string; setup: SetupDraft; ctx: Context } | null
  onToggle: (m: ModuleId, on: boolean) => void
  onOpen: (m: ModuleId) => void
}) {
  return (
    <div className="sg-modules">
      {MODULES.map((m) => {
        const on = moduleOn(draft, m.id)
        const turnedOff = !on && moduleOn(saved, m.id)
        const refOn = reference ? moduleOn(reference.setup, m.id) : null
        return (
          <section key={m.id} className={`su-card sg-module${on ? ' on' : ''}`}>
            <div className="sg-module-head">
              <h3>{m.title}</h3>
              {m.id === 'cost_center_planning' ? (
                <span className="ink-3">{t`Always on`}</span>
              ) : (
                <Switch on={on} label={t`${{ title: m.title }} in this round`} onChange={(next) => onToggle(m.id, next)} />
              )}
            </div>
            <p className="su-hint">{m.hint}</p>
            <div className="sg-module-now">{on ? summary(m.id, draft, ctx) : t`Off`}</div>
            {reference && (
              <div className="sg-module-ref">
                {reference.name}: {refOn ? summary(m.id, reference.setup, reference.ctx) : t`Off`}
              </div>
            )}
            {turnedOff && (
              <div className="su-note warn">
                {t`Saving removes what this round has planned in it; an open round refuses while there is any.`}
              </div>
            )}
            {on && (
              <button type="button" className="su-btn sm" onClick={() => onOpen(m.id)}>
                {t`Set up`}
              </button>
            )}
          </section>
        )
      })}
    </div>
  )
}

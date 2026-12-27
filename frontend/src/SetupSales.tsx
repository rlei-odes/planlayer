import { t } from '@lingui/core/macro'
import { useEffect, useId, useState, type ReactNode } from 'react'
import { api, errorText } from './api'
import Select from './Select'
import { DIMENSION_LABEL } from './setupGuide'
import { type Profile, type SetupDraft } from './setupTypes'
import { LIMIT } from './limits'
import { Profiles } from './SetupProfiles'
import { Comparisons } from './SetupForms'
import type { Version } from './api'

// Sales planning on the setup page (ADR 0043): what the sales sheet's lines are made of, the
// figures planned, what a typed total spreads by, and the entities whose sales the round plans.
// On or off is the module's switch on the step.

type Sales = NonNullable<SetupDraft['sales']>
type Dimension = Sales['outer']
type Figure = Sales['figures'][number]

const DIMENSIONS = Object.keys(DIMENSION_LABEL) as Dimension[]
const NONE = 'none'

type Rule = Sales['detail_rule']
const RULES: { rule: NonNullable<Rule>; label: string; hint: string; unit?: string; start?: string }[] = [
  {
    rule: 'share',
    label: t({
      message: 'The largest making',
      comment: 'the largest customers that together make a share of sales; a number and % follow',
    }),
    hint: t`of last year’s sales, the largest customers first.`,
    unit: '%',
    start: '80',
  },
  {
    rule: 'top',
    label: t({ message: 'The largest', comment: 'the largest customers; a number and the word customers follow' }),
    hint: t`customers by last year’s sales.`,
    unit: t`customers`,
    start: '20',
  },
  { rule: 'all', label: t`Every customer`, hint: t`Each customer with sales on its own line.` },
]

const FIGURES: { figure: Figure; label: string; hint: string }[] = [
  { figure: 'sales', label: t`Sales`, hint: t`Invoiced sales, by invoice month.` },
  { figure: 'order_intake', label: t`Order intake`, hint: t`Orders received, by order month, on the same lines.` },
]

type Spread = NonNullable<Sales['spread']>
const SPREADS: { spread: Spread; label: string; hint: string }[] = [
  { spread: 'even', label: t`Evenly`, hint: t`The same amount in every month.` },
  { spread: 'actuals', label: t`Like last year`, hint: t`Like the line’s actuals of last year; evenly where it has none.` },
  { spread: 'profile', label: t`By a profile`, hint: t`By a seasonality profile, e.g. working days.` },
]

export function SalesSetup({
  draft,
  setDraft,
  was,
  profiles,
  periods,
  fiscalYear,
  onProfilesChanged,
  comparisons,
}: {
  draft: SetupDraft
  setDraft: (d: SetupDraft) => void
  was?: ReactNode
  profiles: Profile[]
  periods: string[]
  fiscalYear: number
  onProfilesChanged: () => void
  /** What the comparison columns offer: other rounds, and actuals once they are mapped. */
  comparisons: { rounds: Version[]; current: string; actuals: boolean; latest: string | null; was?: ReactNode }
}) {
  const id = useId()
  const sales = draft.sales ?? null
  const [entities, setEntities] = useState<{ code: string; name: string }[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api.members('entities').then(
      (rows) => setEntities(rows.filter((r) => !r.is_group && r.code !== '-').map((r) => ({ code: r.code, name: r.name }))),
      (e: unknown) => setError(errorText(e)),
    )
  }, [])
  if (!sales) return null
  const set = (next: Partial<Sales>) => setDraft({ ...draft, sales: { ...sales, ...next } })
  const chosen = new Set(sales.entities)
  const toggleFigure = (f: Figure, on: boolean) => {
    const figures = FIGURES.map((x) => x.figure).filter((x) => (x === f ? on : sales.figures.includes(x)))
    if (figures.length > 0) set({ figures })
  }

  return (
    <>
      <section className="su-card">
        <h3>
          {t`Lines`} {was}
        </h3>
        <p className="su-hint">{t`What each line of the sales sheet is. The outer dimension groups the lines when there are two.`}</p>
        <div className="su-body sl-dims">
          <label className="su-field">
            {t`Outer`}
            <Select
              label={t`Outer dimension`}
              value={sales.outer}
              options={DIMENSIONS.map((d) => ({ value: d, label: DIMENSION_LABEL[d] }))}
              onChange={(d) => set({ outer: d, inner: sales.inner === d ? null : sales.inner })}
            />
          </label>
          <label className="su-field">
            {t`Inner`}
            <Select
              label={t`Inner dimension`}
              value={sales.inner ?? NONE}
              options={[
                { value: NONE, label: t`None` },
                ...DIMENSIONS.filter((d) => d !== sales.outer).map((d) => ({ value: d, label: DIMENSION_LABEL[d] })),
              ]}
              onChange={(d) => set({ inner: d === NONE ? null : (d as Dimension) })}
            />
          </label>
        </div>
        <div className="su-body">
          {FIGURES.map((f) => (
            <label key={f.figure} className={`wf-mode${sales.figures.includes(f.figure) ? ' on' : ''}`}>
              <input
                type="checkbox"
                checked={sales.figures.includes(f.figure)}
                onChange={(e) => toggleFigure(f.figure, e.target.checked)}
              />
              <span>
                <strong>{f.label}</strong>
                <span className="su-hint">{f.hint}</span>
              </span>
            </label>
          ))}
        </div>
      </section>
      {(sales.outer === 'customer' || sales.inner === 'customer') && (
        <section className="su-card">
          <h3>{t`Customers in detail`}</h3>
          <p className="su-hint">{t`Customers planned one by one. The rest are planned in sum.`}</p>
          <div className="su-body">
            {RULES.map((r) => {
              const on = (sales.detail_rule ?? 'share') === r.rule
              const ruleId = `${id}-rule-${r.rule}`
              return (
                <div key={r.rule} className={`wf-mode${on ? ' on' : ''}`}>
                  <input
                    id={ruleId}
                    type="radio"
                    name="detail-rule"
                    checked={on}
                    onChange={() => set({ detail_rule: r.rule, detail_value: r.start ?? null })}
                  />
                  <span>
                    <strong>
                      <label htmlFor={ruleId}>{r.label}</label>
                      {r.unit && on && (
                        <input
                          className="su-input sl-detail"
                          maxLength={LIMIT.number}
                          inputMode="decimal"
                          aria-label={`${r.label} (${r.unit})`}
                          value={sales.detail_value ?? ''}
                          onChange={(e) => set({ detail_value: e.target.value.trim() === '' ? null : e.target.value })}
                        />
                      )}
                      {r.unit && on && ` ${r.unit}`}
                    </strong>
                    <label htmlFor={ruleId} className="su-hint">
                      {r.hint}
                    </label>
                  </span>
                </div>
              )
            })}
          </div>
        </section>
      )}
      <section className="su-card">
        <h3>{t`Spread`}</h3>
        <p className="su-hint">{t`How year and quarter totals spread over the months.`}</p>
        <div className="su-body">
          {SPREADS.map((x) => {
            const on = (sales.spread ?? 'even') === x.spread
            const spreadId = `${id}-spread-${x.spread}`
            return (
              <div key={x.spread} className={`wf-mode${on ? ' on' : ''}`}>
                <input
                  id={spreadId}
                  type="radio"
                  name="sales-spread"
                  checked={on}
                  onChange={() => set({ spread: x.spread, profile_code: x.spread === 'profile' ? (profiles[0]?.code ?? null) : null })}
                />
                <span>
                  <label htmlFor={spreadId}>
                    <strong>{x.label}</strong>
                  </label>
                  <label htmlFor={spreadId} className="su-hint">
                    {x.hint}
                  </label>
                  {x.spread === 'profile' && on && (
                    <Select
                      label={t`Seasonality profile`}
                      placeholder={t`Profile`}
                      value={sales.profile_code ?? ''}
                      options={profiles.map((p) => ({ value: p.code, label: p.name }))}
                      onChange={(code) => set({ profile_code: code })}
                    />
                  )}
                </span>
              </div>
            )
          })}
        </div>
      </section>
      <Comparisons
        columns={sales.comparisons ?? []}
        onChange={(columns) => set({ comparisons: columns })}
        actualsThrough={draft.actuals_through}
        projection={false}

        periods={periods}
        {...comparisons}
      />
      {sales.spread === 'profile' && (
        <Profiles profiles={profiles} periods={periods} fiscalYear={fiscalYear} onChanged={onProfilesChanged} />
      )}
      <section className="su-card">
        <h3>{t`Entities`}</h3>
        <p className="su-hint">{t`Entities with a sales sheet in this round.`}</p>
        {error && <div className="su-note error">{error}</div>}
        <div className="su-body sl-entities">
          {(entities ?? []).map((e) => (
            <label key={e.code} className="su-check">
              <input
                type="checkbox"
                checked={chosen.has(e.code)}
                onChange={(ev) =>
                  set({ entities: ev.target.checked ? [...sales.entities, e.code].sort() : sales.entities.filter((c) => c !== e.code) })
                }
              />
              <span className="pl-code">{e.code}</span> {e.name}
            </label>
          ))}
        </div>
      </section>
    </>
  )
}

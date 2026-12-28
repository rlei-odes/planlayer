import { plural, t } from '@lingui/core/macro'
import { useState } from 'react'
import { belowNodes, filterTree, plannedOf, type ScopeRow } from './scope'
import { thousands } from './amounts'
import { FIELD } from './limits'
import { Name, NodeSwitch, Switch, type Props } from './ScopeTabs'

// Capacity in the round (ADR 0013, ADR 0027): which cost centers are productive, with productive
// hours planned by work center, from the capacity of the workforce, or both. Either makes a cost
// center productive: it gets a capacity sheet, and lines can be added there. Only work centers
// let planners enter hours on the lines; the workforce's hours are computed onto a line chosen on
// the sheet.

type Filter = 'all' | 'productive'

export function CapacityTab({ draft, setDraft, rows, fiscalYear, sourceName, onOpenWorkforce }: Props & { onOpenWorkforce: () => void }) {
  const [query, setQuery] = useState('')
  const [show, setShow] = useState<Filter>('all')
  const planned = plannedOf(draft, rows)
  const byWorkCenter = new Set(draft.capacity_work_centers ?? [])
  const byWorkforce = new Set(draft.capacity_workforce ?? [])
  const productive = (code: string) => byWorkCenter.has(code) || byWorkforce.has(code)
  const positions = draft.workforce_mode === 'positions'
  const fteHours = !!draft.fte_hours?.trim()
  const leaves = rows.filter((r) => !r.is_group)
  const below = belowNodes(rows)
  const q = query.trim().toLowerCase()
  const matches = (r: ScopeRow) =>
    !r.is_group &&
    (planned.has(r.code) || productive(r.code)) &&
    (!q || `${r.code} ${r.name}`.toLowerCase().includes(q)) &&
    (show === 'all' || productive(r.code))
  const shown = filterTree(rows, matches)

  // Capacity only for planned cost centers; workforce capacity only with positions and the hours
  // per FTE it is computed from. One already on can still be turned off.
  const block = (code: string, workforce: boolean): string | null =>
    workforce && !positions
      ? t`Needs workforce planning by positions (Workforce step)`
      : workforce && !fteHours
        ? t`Needs the hours per FTE (Workforce step)`
        : planned.has(code)
          ? null
          : t`Not planned in this round`

  function setSource(key: 'capacity_work_centers' | 'capacity_workforce', codes: string[], on: boolean) {
    const next = new Set(key === 'capacity_work_centers' ? byWorkCenter : byWorkforce)
    for (const c of codes) {
      if (on) next.add(c)
      else next.delete(c)
    }
    setDraft({ ...draft, [key]: [...next].sort() })
  }

  const column = (r: ScopeRow, key: 'capacity_work_centers' | 'capacity_workforce') => {
    const workforce = key === 'capacity_workforce'
    const on = workforce ? byWorkforce : byWorkCenter
    const what = workforce ? t`workforce positions` : t`work centers`
    if (r.is_group)
      return (
        <NodeSwitch
          row={r}
          below={below}
          on={on}
          what={what}
          set={(codes, next) => setSource(key, codes, next)}
          block={(c) => block(c, workforce)}
        />
      )
    const blocked = block(r.code, workforce)
    return (
      <Switch
        on={on.has(r.code)}
        label={`${r.code}: ${what}`}
        disabled={blocked !== null && !on.has(r.code)}
        title={blocked ?? (workforce ? t`Productive hours from the capacity of the workforce` : t`Productive hours planned by work center`)}
        onChange={(next) => setSource(key, [r.code], next)}
      />
    )
  }

  const count = leaves.filter((r) => productive(r.code)).length
  const workforceWithoutWc = leaves.filter((r) => byWorkforce.has(r.code) && !r.work_centers)
  // Why no cost center can take hours from the workforce yet.
  const workforceBlocked = !draft.workforce_mode
    ? t`Workforce positions need the Workforce module, planned by positions, with the hours per FTE.`
    : !positions
      ? t`Workforce positions need workforce planning by positions, with the hours per FTE.`
      : !fteHours
        ? t`Workforce positions need the hours per FTE.`
        : null
  return (
    <section className="su-card sc-card">
      <div className="sc-head">
        <div>
          <h3>{t`Productive cost centers`}</h3>
          <p className="su-hint">{t`Cost centers that plan productive hours and credit them to the activity accounts.`}</p>
        </div>
        <div className="sc-tools">
          <div className="seg" role="group" aria-label={t`Show`}>
            <button type="button" aria-pressed={show === 'all'} onClick={() => setShow('all')}>
              {t`Planned`} <span className="ink-3">{planned.size}</span>
            </button>
            <button type="button" aria-pressed={show === 'productive'} onClick={() => setShow('productive')}>
              {t`Productive`} <span className="ink-3">{count}</span>
            </button>
          </div>
          <input
            maxLength={FIELD.search}
            className="su-input sc-filter"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t`Filter`}
            aria-label={t`Filter cost centers`}
          />
        </div>
      </div>
      {workforceBlocked && (
        <div className="su-note sc-blocked">
          <span>{workforceBlocked}</span>
          <button type="button" className="su-btn sm" onClick={onOpenWorkforce}>
            {t`Open Workforce`}
          </button>
        </div>
      )}
      {workforceWithoutWc.length > 0 && (
        <div className="su-note sc-blocked">
          <span>
            {plural(workforceWithoutWc.length, {
              one: '# cost center set to workforce positions has no work center yet; add a line on its Capacity sheet and choose it as the default so its positions’ hours count.',
              other:
                '# cost centers set to workforce positions have no work centers yet; add a line on each Capacity sheet and choose it as the default so their positions’ hours count.',
            })}
          </span>
        </div>
      )}
      <div className="tbl-scroll">
        <table className="tbl sc-table">
          <thead>
            <tr>
              <th rowSpan={2}>{t`Cost center`}</th>
              <th colSpan={2} className="sc-group-col">
                {t`Productive hours`}
              </th>
              <th rowSpan={2} className="num">
                {t`Actual ${{ year: fiscalYear - 1 }}`}
              </th>
              {sourceName && (
                <th rowSpan={2} className="num">
                  {sourceName}
                </th>
              )}
            </tr>
            <tr>
              <th className="sc-switch-col" title={t`Productive hours planned by work center`}>
                {t`Work centers`}
              </th>
              <th className="sc-switch-col" title={t`Productive hours from the capacity of the workforce`}>
                {t`Workforce positions`}
              </th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.code} className={`${r.is_group ? 'node' : ''}${!r.is_group && !planned.has(r.code) ? ' sc-off' : ''}`}>
                <td>
                  <Name
                    row={r}
                    sourceName={sourceName}
                    extra={
                      !r.is_group && !r.work_centers ? (
                        <span
                          className={`sc-flag ${productive(r.code) ? 'warn' : 'muted'}`}
                          title={
                            byWorkforce.has(r.code)
                              ? t`No work center in master data yet. Add a work center line on the Capacity sheet and choose it as the default so its positions’ hours count.`
                              : t`No work center in master data yet. A line can still be added on the Capacity sheet.`
                          }
                        >
                          {t`no work center`}
                        </span>
                      ) : null
                    }
                  />
                </td>
                <td className="sc-switch-col">{column(r, 'capacity_work_centers')}</td>
                <td className="sc-switch-col">{column(r, 'capacity_workforce')}</td>
                <td className="num">{thousands(r.prior_actuals)}</td>
                {sourceName && <td className="num">{thousands(r.source_plan)}</td>}
              </tr>
            ))}
            {shown.length === 0 && (
              <tr>
                <td colSpan={sourceName ? 5 : 4} className="su-empty">
                  {t`No cost center matches.`}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="su-hint sc-foot">{t`Planned cost centers, and productive ones no longer planned. Figures in thousands.`}</p>
    </section>
  )
}

import { useState } from 'react'
import { belowNodes, filterTree, plannedOf, type ScopeRow } from './scope'
import { thousands } from './amounts'
import { FIELD } from './limits'
import { Name, NodeSwitch, Switch, type Props } from './ScopeTabs'

// Capacity in the round (ADR 0013, ADR 0027): which cost centers are productive, with hours typed
// per work center line, hours from their positions, or both.

type Filter = 'all' | 'productive'

export function CapacityTab({ draft, setDraft, rows, fiscalYear, sourceName }: Props) {
  const [query, setQuery] = useState('')
  const [show, setShow] = useState<Filter>('all')
  const planned = plannedOf(draft, rows)
  const typed = new Set(draft.capacity_work_centers ?? [])
  const staffed = new Set(draft.capacity_workforce ?? [])
  const productive = (code: string) => typed.has(code) || staffed.has(code)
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
      ? 'Needs workforce planning by positions'
      : workforce && !fteHours
        ? 'Needs the hours per FTE a year (Workforce step)'
        : planned.has(code)
          ? null
          : 'Not planned'

  function setSource(key: 'capacity_work_centers' | 'capacity_workforce', codes: string[], on: boolean) {
    const next = new Set(key === 'capacity_work_centers' ? typed : staffed)
    for (const c of codes) {
      if (on) next.add(c)
      else next.delete(c)
    }
    setDraft({ ...draft, [key]: [...next].sort() })
  }

  const column = (r: ScopeRow, key: 'capacity_work_centers' | 'capacity_workforce') => {
    const workforce = key === 'capacity_workforce'
    const on = workforce ? staffed : typed
    const what = workforce ? 'workforce capacity' : 'work center capacity'
    if (r.is_group)
      return <NodeSwitch row={r} below={below} on={on} what={what} set={(codes, next) => setSource(key, codes, next)} block={(c) => block(c, workforce)} />
    const blocked = block(r.code, workforce)
    return (
      <Switch
        on={on.has(r.code)}
        label={`${r.code}: ${what}`}
        disabled={blocked !== null && !on.has(r.code)}
        title={blocked ?? undefined}
        onChange={(next) => setSource(key, [r.code], next)}
      />
    )
  }

  const count = leaves.filter((r) => productive(r.code)).length
  return (
    <section className="su-card sc-card">
      <div className="sc-head">
        <div>
          <h3>Productive cost centers</h3>
          <p className="su-hint">
            Cost centers that plan hours and credit them to the activity accounts. Work centers: hours typed per work
            center line. Workforce: hours from the positions, at the hours per FTE.
          </p>
        </div>
        <div className="sc-tools">
          <div className="seg" role="group" aria-label="Show">
            <button type="button" aria-pressed={show === 'all'} onClick={() => setShow('all')}>
              Planned <span className="ink-3">{planned.size}</span>
            </button>
            <button type="button" aria-pressed={show === 'productive'} onClick={() => setShow('productive')}>
              Productive <span className="ink-3">{count}</span>
            </button>
          </div>
          <input maxLength={FIELD.search} className="su-input sc-filter" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Filter" aria-label="Filter cost centers" />
        </div>
      </div>
      <div className="tbl-scroll">
        <table className="tbl sc-table">
          <thead>
            <tr>
              <th>Cost center</th>
              <th className="sc-switch-col" title="Hours typed per work center line">
                Work centers
              </th>
              <th className="sc-switch-col" title="Hours from the positions">
                Workforce
              </th>
              <th className="num">Actual {fiscalYear - 1}</th>
              {sourceName && <th className="num">{sourceName}</th>}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.code} className={`${r.is_group ? 'node' : ''}${!r.is_group && !planned.has(r.code) ? ' sc-off' : ''}`}>
                <td>
                  <Name row={r} sourceName={sourceName} />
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
                  No cost center matches.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="su-hint sc-foot">Planned cost centers, and productive ones no longer planned. Figures in thousands.</p>
    </section>
  )
}

import { type ReactNode, useState } from 'react'
import { belowNodes, covers, filterTree, inSet, nearest, plannedOf, type AccountSet, type ScopeRow } from './scope'
import { thousands } from './amounts'
import Select from './Select'
import type { SetupDraft } from './setupTypes'
import { FIELD } from './limits'
import { PLACEMENT_LABEL, type Placement } from './totals'

// The setup page's scope tables (ADR 0014, ADR 0038): the cost centers a round plans and the
// accounts cost center planning plans, with last year's figures beside them, and the tree helpers
// the other cost center tables share. They edit the same draft as the rest of the setup page,
// saved all or nothing.

export type Props = {
  draft: SetupDraft
  setDraft: (d: SetupDraft) => void
  rows: ScopeRow[]
  fiscalYear: number
  sourceName: string | null
  /** The previous round's values where they differ, beside the title. */
  was?: ReactNode
}

/** A switch; mixed (a node whose cost centers differ) shows grey with the knob halfway and turns
 * them all off. */
export function Switch({
  on,
  label,
  onChange,
  disabled,
  title,
  mixed,
}: {
  on: boolean
  label: string
  onChange: (on: boolean) => void
  disabled?: boolean
  title?: string
  mixed?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on && !mixed}
      aria-label={label}
      className={`pc-switch${mixed ? ' mixed' : ''}`}
      disabled={disabled}
      title={title}
      onClick={() => onChange(mixed ? false : !on)}
    >
      <i />
    </button>
  )
}

export function Name({ row, sourceName }: { row: ScopeRow; sourceName: string | null }) {
  // Leaves lead with their code, as on the sheets; nodes lead with their name and show the code
  // after it, since inherited account sets name the node by its code.
  return (
    <span className="sc-name" style={{ paddingLeft: row.depth * 18 }}>
      {!row.is_group && <span className="pl-code">{row.code}</span>}
      <span className={row.is_group ? 'sc-group' : undefined}>{row.name}</span>
      {row.is_group && <span className="sc-node-code">{row.code}</span>}
      {row.new && (
        <span
          className="sc-flag new"
          title={
            sourceName
              ? `Not in ${sourceName}: first time in a planning round, without plan values to start from.`
              : 'First time in a planning round, without plan values to start from.'
          }
        >
          new
        </span>
      )}
      {row.missing && (
        <span className="sc-flag gone" title="The source no longer delivers it; its values are kept.">
          no longer delivered
        </span>
      )}
    </span>
  )
}

/** A node's switch for one column, below the top level: on when it is on for all the cost centers
 * below that may have it. On turns those on; off turns every one below off. */
export function NodeSwitch({
  row,
  below,
  on,
  what,
  set,
  block = () => null,
}: {
  row: ScopeRow
  below: Map<string, string[]>
  on: Set<string>
  what: string
  set: (codes: string[], on: boolean) => void
  block?: (code: string) => string | null
}) {
  const codes = below.get(row.code) ?? []
  if (!row.parent || codes.length === 0) return null
  const targets = codes.filter((c) => block(c) === null)
  const count = targets.filter((c) => on.has(c)).length
  const anyOn = codes.some((c) => on.has(c))
  const all = targets.length > 0 && count === targets.length
  const disabled = targets.length === 0 && !anyOn
  return (
    <Switch
      on={all}
      mixed={anyOn && !all}
      label={`${row.code}: ${what} for all cost centers below`}
      title={disabled ? (block(codes[0]) ?? undefined) : `${what}: ${count} of ${targets.length}`}
      disabled={disabled}
      onChange={(next) => (next ? set(targets, true) : set(codes, false))}
    />
  )
}

type CostCenterFilter = 'all' | 'new' | 'not_planned' | 'missing'

export function CostCentersTab({ draft, setDraft, rows, fiscalYear, sourceName }: Props) {
  const [query, setQuery] = useState('')
  const [show, setShow] = useState<CostCenterFilter>('all')
  const planned = plannedOf(draft, rows)
  const leaves = rows.filter((r) => !r.is_group)
  const below = belowNodes(rows)
  const q = query.trim().toLowerCase()
  const counts: Record<CostCenterFilter, number> = {
    all: leaves.length,
    new: leaves.filter((r) => r.new).length,
    not_planned: leaves.filter((r) => !planned.has(r.code)).length,
    missing: leaves.filter((r) => r.missing).length,
  }
  const matches = (r: ScopeRow) =>
    !r.is_group &&
    (!q || `${r.code} ${r.name}`.toLowerCase().includes(q)) &&
    (show === 'all' ||
      (show === 'new' && r.new) ||
      (show === 'not_planned' && !planned.has(r.code)) ||
      (show === 'missing' && r.missing))
  const shown = filterTree(rows, matches)

  function setPlanned(codes: string[], on: boolean) {
    const next = new Set(planned)
    for (const c of codes) {
      if (on) next.add(c)
      else next.delete(c)
    }
    setDraft({ ...draft, planned_cost_centers: [...next].sort() })
  }

  const labels: Record<CostCenterFilter, string> = {
    all: 'All',
    new: 'New',
    not_planned: 'Not planned',
    missing: 'No longer delivered',
  }
  return (
    <section className="su-card sc-card">
      <div className="sc-head">
        <div>
          <h3>Cost centers</h3>
          <p className="su-hint">
            The cost centers this round plans, in every module. {planned.size} of {leaves.length} planned.
          </p>
        </div>
        <div className="sc-tools">
          <div className="seg" role="group" aria-label="Show">
            {(Object.keys(labels) as CostCenterFilter[]).map((f) => (
              <button key={f} type="button" aria-pressed={show === f} onClick={() => setShow(f)}>
                {labels[f]} <span className="ink-3">{counts[f]}</span>
              </button>
            ))}
          </div>
          <input maxLength={FIELD.search} className="su-input sc-filter" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Filter" aria-label="Filter cost centers" />
        </div>
      </div>
      <div className="tbl-scroll">
        <table className="tbl sc-table">
          <thead>
            <tr>
              <th>Cost center</th>
              <th className="sc-switch-col">Planned</th>
              <th className="num">Actual {fiscalYear - 1}</th>
              {sourceName && <th className="num">{sourceName}</th>}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => {
              const off = !r.is_group && !planned.has(r.code)
              return (
                <tr key={r.code} className={`${r.is_group ? 'node' : ''}${off ? ' sc-off' : ''}`}>
                  <td>
                    <Name row={r} sourceName={sourceName} />
                  </td>
                  <td className="sc-switch-col">
                    {r.is_group ? (
                      <NodeSwitch row={r} below={below} on={planned} what="planned" set={setPlanned} />
                    ) : (
                      <Switch on={!off} label={`${r.code} planned`} onChange={(on) => setPlanned([r.code], on)} />
                    )}
                  </td>
                  <td className="num">{thousands(r.prior_actuals)}</td>
                  {sourceName && <td className="num">{thousands(r.source_plan)}</td>}
                </tr>
              )
            })}
            {shown.length === 0 && (
              <tr>
                <td colSpan={sourceName ? 4 : 3} className="su-empty">
                  No cost center matches.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="su-hint sc-foot">Figures in thousands.</p>
    </section>
  )
}

const BY_USE = 'by_use'

export function AccountsTab({ draft, setDraft, rows, fiscalYear, sourceName, was }: Props) {
  const [query, setQuery] = useState('')
  const sets = draft.account_sets ?? []
  const excluded = new Set(draft.not_planned_accounts)
  const groups = draft.module_accounts ?? []
  const lines = new Map((draft.total_lines ?? []).map((t) => [t.account_code, t.line]))
  const q = query.trim().toLowerCase()
  const shown = filterTree(rows, (r) => !q || `${r.code} ${r.name}`.toLowerCase().includes(q))

  function setPlanned(code: string, on: boolean) {
    const next = on ? draft.not_planned_accounts.filter((c) => c !== code) : [...draft.not_planned_accounts, code]
    setDraft({ ...draft, not_planned_accounts: next.sort() })
  }
  function toggle(set: AccountSet, code: string) {
    const accounts = set.accounts.includes(code) ? set.accounts.filter((c) => c !== code) : [...set.accounts, code].sort()
    setDraft({ ...draft, account_sets: sets.map((s) => (s.name === set.name ? { ...s, accounts } : s)) })
  }
  function toggleModule(code: string) {
    const next = groups.includes(code) ? groups.filter((c) => c !== code) : [...groups, code].sort()
    setDraft({ ...draft, module_accounts: next })
  }
  function setLine(code: string, value: string) {
    const rest = (draft.total_lines ?? []).filter((t) => t.account_code !== code)
    const total_lines = value === BY_USE ? rest : [...rest, { account_code: code, line: value as Placement }]
    setDraft({ ...draft, total_lines: total_lines.sort((a, b) => a.account_code.localeCompare(b.account_code)) })
  }
  /** What a row without a setting of its own falls back to: the nearest group's, or use. */
  function inherited(code: string): string {
    const from = nearest(rows, code, (node) => lines.has(node))
    const line = from ? lines.get(from) : undefined
    return line ? `${PLACEMENT_LABEL[line]} (${from})` : 'By use'
  }

  return (
    <section className="su-card sc-card">
      <div className="sc-head">
        <div>
          <h3>Accounts {was}</h3>
          <p className="su-hint">
            Cost centers: the account groups cost center planning plans; with none ticked, every account. Total line: where
            the sheet's totals count an account when its use and type don't say. An account not planned takes no plan
            values. A set's column lists its accounts; sets are named and assigned under Account sets.
          </p>
        </div>
        <div className="sc-tools">
          <input maxLength={FIELD.search} className="su-input sc-filter" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Filter" aria-label="Filter accounts" />
        </div>
      </div>
      <div className="tbl-scroll">
        <table className="tbl sc-table">
          <thead>
            <tr>
              <th>Account</th>
              <th className="sc-check-col" title="Planned by cost center planning">
                Cost centers
              </th>
              <th className="sc-line-col">Total line</th>
              <th className="sc-switch-col">Planned</th>
              {sets.map((s) => (
                <th key={s.name} className="sc-check-col" title={s.name}>
                  {s.name}
                </th>
              ))}
              <th className="num">Actual {fiscalYear - 1}</th>
              {sourceName && <th className="num">{sourceName}</th>}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => {
              const inModule = covers(groups, rows, r.code)
              const off = (!r.is_group && excluded.has(r.code)) || (groups.length > 0 && inModule === null)
              const own = lines.get(r.code)
              return (
                <tr key={r.code} className={`${r.is_group ? 'node' : ''}${off ? ' sc-off' : ''}`}>
                  <td>
                    <Name row={r} sourceName={sourceName} />
                  </td>
                  <td className="sc-check-col">
                    <input
                      type="checkbox"
                      aria-label={`${r.code} planned by cost center planning`}
                      checked={inModule !== null}
                      disabled={inModule === 'group'}
                      title={inModule === 'group' ? 'Included through its group' : undefined}
                      onChange={() => toggleModule(r.code)}
                    />
                  </td>
                  <td className="sc-line-col">
                    <Select
                      variant="compact"
                      label={`${r.code} total line`}
                      value={own ?? ''}
                      placeholder={inherited(r.code)}
                      options={[
                        { value: BY_USE, label: 'No setting', hint: inherited(r.code) },
                        ...Object.entries(PLACEMENT_LABEL).map(([value, label]) => ({ value, label })),
                      ]}
                      onChange={(v) => setLine(r.code, v)}
                    />
                  </td>
                  <td className="sc-switch-col">
                    {!r.is_group && <Switch on={!off} label={`${r.code} planned`} onChange={(on) => setPlanned(r.code, on)} />}
                  </td>
                  {sets.map((s) => {
                    const how = inSet(s, rows, r.code)
                    return (
                      <td key={s.name} className="sc-check-col">
                        <input
                          type="checkbox"
                          aria-label={`${r.code} in ${s.name}`}
                          checked={how !== null}
                          disabled={how === 'group'}
                          title={how === 'group' ? 'Included through its group' : undefined}
                          onChange={() => toggle(s, r.code)}
                        />
                      </td>
                    )
                  })}
                  <td className="num">{thousands(r.prior_actuals)}</td>
                  {sourceName && <td className="num">{thousands(r.source_plan)}</td>}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="su-hint sc-foot">Figures in thousands, summed over all cost centers.</p>
    </section>
  )
}

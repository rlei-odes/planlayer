import { t } from '@lingui/core/macro'
import { type ReactNode, useState } from 'react'
import { belowNodes, covers, filterTree, listedState, nearest, plannedOf, setListed, type AccountSet, type ScopeRow } from './scope'
import { thousands } from './amounts'
import Select from './Select'
import type { SetupDraft } from './setupTypes'
import { FIELD } from './limits'
import { PLACEMENT_HINT, PLACEMENT_LABEL, type Placement } from './totals'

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

/** A switch; mixed (a node whose rows below differ) shows grey with the knob halfway and turns
 * them all on, as a half-ticked checkbox does. */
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
      onClick={() => onChange(mixed ? true : !on)}
    >
      <i />
    </button>
  )
}

export function Name({ row, sourceName, extra }: { row: ScopeRow; sourceName: string | null; extra?: ReactNode }) {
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
              ? t`Not in ${sourceName}: first time in a planning round, without plan values to start from.`
              : t`First time in a planning round, without plan values to start from.`
          }
        >
          {t`new`}
        </span>
      )}
      {row.missing && (
        <span className="sc-flag gone" title={t`The source no longer delivers it; its values are kept.`}>
          {t`no longer delivered`}
        </span>
      )}
      {extra}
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
      label={t`${{ code: row.code }}: ${what} for all cost centers below`}
      title={disabled ? (block(codes[0]) ?? undefined) : t`${what}: ${count} of ${{ total: targets.length }}`}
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
    (show === 'all' || (show === 'new' && r.new) || (show === 'not_planned' && !planned.has(r.code)) || (show === 'missing' && r.missing))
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
    all: t`All`,
    new: t`New`,
    not_planned: t`Not planned`,
    missing: t`No longer delivered`,
  }
  return (
    <section className="su-card sc-card">
      <div className="sc-head">
        <div>
          <h3>{t`Cost centers`}</h3>
          <p className="su-hint">
            {t`The cost centers this round plans, in every module. ${{ count: planned.size }} of ${{ total: leaves.length }} planned.`}
          </p>
        </div>
        <div className="sc-tools">
          <div className="seg" role="group" aria-label={t`Show`}>
            {(Object.keys(labels) as CostCenterFilter[]).map((f) => (
              <button key={f} type="button" aria-pressed={show === f} onClick={() => setShow(f)}>
                {labels[f]} <span className="ink-3">{counts[f]}</span>
              </button>
            ))}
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
      <div className="tbl-scroll">
        <table className="tbl sc-table">
          <thead>
            <tr>
              <th>{t`Cost center`}</th>
              <th className="sc-switch-col">{t`Planned`}</th>
              <th className="num">{t`Actual ${{ year: fiscalYear - 1 }}`}</th>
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
                      <Switch on={!off} label={t`${{ code: r.code }} planned`} onChange={(on) => setPlanned([r.code], on)} />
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
                  {t`No cost center matches.`}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="su-hint sc-foot">{t`Figures in thousands.`}</p>
    </section>
  )
}

const BY_USE = 'by_use'

export function AccountsTab({ draft, setDraft, rows, fiscalYear, sourceName, was }: Props) {
  const [query, setQuery] = useState('')
  const sets = draft.account_sets ?? []
  const excluded = new Set(draft.not_planned_accounts)
  const groups = draft.module_accounts ?? []
  // Chosen groups, or the whole chart: none chosen plans the whole chart.
  const [choosing, setChoosing] = useState(groups.length > 0)
  const chosen = choosing || groups.length > 0
  const lines = new Map((draft.total_lines ?? []).map((x) => [x.account_code, x.line]))
  const q = query.trim().toLowerCase()
  const shown = filterTree(rows, (r) => !q || `${r.code} ${r.name}`.toLowerCase().includes(q))

  function setPlanned(code: string, on: boolean) {
    const next = on ? draft.not_planned_accounts.filter((c) => c !== code) : [...draft.not_planned_accounts, code]
    setDraft({ ...draft, not_planned_accounts: next.sort() })
  }
  const below = belowNodes(rows)
  function toggle(set: AccountSet, code: string, on: boolean) {
    const accounts = setListed(set.accounts, rows, code, on)
    setDraft({ ...draft, account_sets: sets.map((s) => (s.name === set.name ? { ...s, accounts } : s)) })
  }
  function toggleModule(code: string, on: boolean) {
    setDraft({ ...draft, module_accounts: setListed(groups, rows, code, on) })
  }
  /** A row's switch in a list of accounts and groups, as the Cost centers tab's: none on the top
   * node, mixed on a node only partly on. */
  function listSwitch(r: ScopeRow, listed: string[], label: string, set: (on: boolean) => void) {
    if (!r.parent) return null
    const state = listedState(listed, rows, below, r.code)
    return <Switch on={state === 'on'} mixed={state === 'mixed'} label={label} onChange={set} />
  }
  function wholeChart() {
    setChoosing(false)
    setDraft({ ...draft, module_accounts: [] })
  }
  function setLine(code: string, value: string) {
    const rest = (draft.total_lines ?? []).filter((x) => x.account_code !== code)
    const total_lines = value === BY_USE ? rest : [...rest, { account_code: code, line: value as Placement }]
    setDraft({ ...draft, total_lines: total_lines.sort((a, b) => a.account_code.localeCompare(b.account_code)) })
  }
  /** What a row without a setting of its own falls back to: the nearest group's, or automatic. */
  function inherited(code: string): string {
    const from = nearest(rows, code, (node) => lines.has(node))
    const line = from ? lines.get(from) : undefined
    return line ? `${PLACEMENT_LABEL[line]} (from ${from})` : t`Automatic`
  }

  return (
    <section className="su-card sc-card">
      <div className="sc-head">
        <div>
          <h3>
            {t`Accounts`} {was}
          </h3>
          <p className="su-hint">{t`The accounts cost center planning plans, and which total line of the sheet each counts in.`}</p>
        </div>
        <div className="sc-tools">
          <span className="ink-3">{t`Included`}</span>
          <div className="seg" role="group" aria-label={t`Included`}>
            <button type="button" aria-pressed={!chosen} onClick={wholeChart}>
              {t`Whole chart`}
            </button>
            <button type="button" aria-pressed={chosen} onClick={() => setChoosing(true)}>
              {t`Chosen groups`} {groups.length > 0 && <span className="ink-3">{groups.length}</span>}
            </button>
          </div>
          <input
            maxLength={FIELD.search}
            className="su-input sc-filter"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t`Filter`}
            aria-label={t`Filter accounts`}
          />
        </div>
      </div>
      <dl className="sc-legend">
        <div>
          <dt>{t`Included`}</dt>
          <dd>
            {t`The groups or accounts the cost center module plans: the whole chart, or the groups chosen. Accounts outside aren’t on the sheet.`}
            {chosen && groups.length === 0 && ` ${t`None chosen yet: the whole chart.`}`}
          </dd>
        </div>
        <div>
          <dt>{t`Planned`}</dt>
          <dd>
            {t`Account planned or not in this round. All are, unless switched off. Off: on the sheet with its actuals, read only, without plan values.`}
          </dd>
        </div>
        <div>
          <dt>{t`Counts in`}</dt>
          <dd>
            {t`The total line at the bottom of the sheet the account counts in; it stays in its group. Automatic: credit and forwarding accounts by their use, accounts of type revenue in Revenue, all others in Primary costs. Set one where the chart books otherwise; a group passes it down.`}
          </dd>
        </div>
        {sets.length > 0 && (
          <div>
            <dt>{t`Account sets`}</dt>
            <dd>{t`The accounts of each set. Sets are named and assigned to cost centers under Account sets.`}</dd>
          </div>
        )}
      </dl>
      <div className="tbl-scroll">
        <table className="tbl sc-table">
          <thead>
            <tr>
              <th rowSpan={2}>{t`Account`}</th>
              <th colSpan={chosen ? 3 : 2} className="sc-group-col">
                {t`Cost center planning`}
              </th>
              {sets.length > 0 && (
                <th colSpan={sets.length} className="sc-group-col">
                  {t`Account sets`}
                </th>
              )}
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
              {chosen && (
                <th className="sc-switch-col" title={t`The groups or accounts the cost center module plans`}>
                  {t`Included`}
                </th>
              )}
              <th className="sc-switch-col" title={t`Account planned or not in this round`}>
                {t`Planned`}
              </th>
              <th className="sc-line-col">{t`Counts in`}</th>
              {sets.map((s) => (
                <th key={s.name} className="sc-check-col" title={s.name}>
                  {s.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => {
              const inModule = covers(groups, rows, r.code)
              // A group partly included isn't outside.
              const outside = groups.length > 0 && (r.is_group ? listedState(groups, rows, below, r.code) === 'off' : inModule === null)
              const off = (!r.is_group && excluded.has(r.code)) || outside
              const own = lines.get(r.code)
              return (
                <tr key={r.code} className={`${r.is_group ? 'node' : ''}${off ? ' sc-off' : ''}`}>
                  <td>
                    <Name row={r} sourceName={sourceName} />
                  </td>
                  {chosen && (
                    <td className="sc-switch-col">
                      {listSwitch(r, groups, t`${{ code: r.code }} included in cost center planning`, (on) => toggleModule(r.code, on))}
                    </td>
                  )}
                  <td className="sc-switch-col">
                    {!r.is_group && (
                      <Switch
                        on={!excluded.has(r.code) && !outside}
                        label={t`${{ code: r.code }} planned`}
                        disabled={outside}
                        title={outside ? t`Not included in cost center planning` : undefined}
                        onChange={(on) => setPlanned(r.code, on)}
                      />
                    )}
                  </td>
                  <td className="sc-line-col">
                    <Select
                      variant="compact"
                      label={t`${{ code: r.code }} counts in`}
                      menuWidth={460}
                      value={own ?? ''}
                      placeholder={inherited(r.code)}
                      options={[
                        { value: BY_USE, label: t`No setting`, hint: inherited(r.code) },
                        ...(Object.keys(PLACEMENT_LABEL) as Placement[]).map((value) => ({
                          value,
                          label: PLACEMENT_LABEL[value],
                          hint: PLACEMENT_HINT[value],
                        })),
                      ]}
                      onChange={(v) => setLine(r.code, v)}
                    />
                  </td>
                  {sets.map((s) => {
                    return (
                      <td key={s.name} className="sc-check-col">
                        {listSwitch(r, s.accounts, t`${{ code: r.code }} in ${{ name: s.name }}`, (on) => toggle(s, r.code, on))}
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
      <p className="su-hint sc-foot">{t`Figures in thousands, summed over all cost centers.`}</p>
    </section>
  )
}

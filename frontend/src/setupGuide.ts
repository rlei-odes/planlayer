import { i18n } from '@lingui/core'
import { plural, t } from '@lingui/core/macro'
import { formatNumber, parseNumber } from './amounts'
import type { Version } from './api'
import { monthName } from './periods'
import type { ComparisonColumn, SetupDraft } from './setupTypes'
import { formsFor } from './setupShared'

// The guided round setup (ADR 0014): its steps, what each one says in the step list, what needs
// attention, and how a draft differs from another setup: the saved one, or the previous round's.
// Pure functions over drafts; the page and its steps render them.

export type StepId = 'round' | 'cost_centers' | 'modules' | 'cost_center_planning' | 'capacity' | 'workforce' | 'capex' | 'sales' | 'review'

/** A module a round plans or not. Cost center planning is always on. */
export type ModuleId = 'cost_center_planning' | 'capacity' | 'workforce' | 'capex' | 'sales'

export const STEPS: { id: StepId; label: string; module?: ModuleId }[] = [
  { id: 'round', label: t`Round` },
  { id: 'cost_centers', label: t`Cost centers` },
  { id: 'modules', label: t`Modules` },
  { id: 'cost_center_planning', label: t`Cost center planning`, module: 'cost_center_planning' },
  // Workforce before capacity: capacity from the workforce needs its positions and hours per FTE.
  { id: 'workforce', label: t`Workforce`, module: 'workforce' },
  { id: 'capacity', label: t`Capacity`, module: 'capacity' },
  { id: 'capex', label: t`Capex`, module: 'capex' },
  { id: 'sales', label: t`Sales`, module: 'sales' },
  { id: 'review', label: t`Review & save` },
]

export type Context = {
  rounds: Version[]
  /** Cost centers planned when the draft lists none (planned_cost_centers null: unchanged). */
  plannedBefore: number
  actualsAvailable: boolean
  /** Seasonality profile names by code. */
  profileNames?: Record<string, string>
}

const MODES: Record<NonNullable<SetupDraft['workforce_mode']>, string> = {
  fte: t`FTE`,
  headcount: t`Headcount`,
  both: t`FTE and headcount`,
  positions: t`Positions`,
}

export function moduleOn(d: SetupDraft, m: ModuleId): boolean {
  switch (m) {
    case 'cost_center_planning':
      return true
    case 'capacity':
      return !!d.capacity || (d.capacity_work_centers ?? []).length > 0 || (d.capacity_workforce ?? []).length > 0
    case 'workforce':
      return !!d.workforce_mode
    case 'capex':
      return d.capex != null
    case 'sales':
      return d.sales != null
  }
}

export const DIMENSION_LABEL: Record<NonNullable<SetupDraft['sales']>['outer'], string> = {
  business_line: t`Business line`,
  customer: t`Customer`,
  product: t`Product`,
  country: t`Country`,
}
const FIGURE_LABEL: Record<NonNullable<SetupDraft['sales']>['figures'][number], string> = {
  sales: t`Sales`,
  order_intake: t`Order intake`,
}

/** How the sales sheet's lines are made: "Customer › Business line". */
export function salesLines(s: NonNullable<SetupDraft['sales']>): string {
  return [s.outer, s.inner]
    .filter((d) => d != null)
    .map((d) => DIMENSION_LABEL[d])
    .join(' › ')
}

/** Which customers are planned one by one, where lines name customers. */
function detailText(s: NonNullable<SetupDraft['sales']>): string | null {
  if (s.outer !== 'customer' && s.inner !== 'customer') return null
  const parsed = s.detail_value ? parseNumber(s.detail_value) : null
  const shown = parsed ? formatNumber(parsed) : s.detail_value?.trim() || '–'
  switch (s.detail_rule ?? 'share') {
    case 'all':
      return t`every customer in detail`
    case 'top':
      return t`top ${shown} customers`
    default:
      return t({ message: `customers making ${shown} %`, comment: 'the largest customers that together make this share of sales' })
  }
}

/** What a typed sales total spreads by. */
function spreadText(s: NonNullable<SetupDraft['sales']>, profileNames?: Record<string, string>): string {
  switch (s.spread ?? 'even') {
    case 'actuals':
      return t`spread like last year`
    case 'profile':
      if (!s.profile_code) return t`spread by a profile`
      return t`spread by ${{ profile: profileNames?.[s.profile_code] ?? s.profile_code }}`
    default:
      return t`spread evenly`
  }
}

function salesText(d: SetupDraft, profileNames?: Record<string, string>): string {
  if (!d.sales) return t`Off`
  return [
    salesLines(d.sales),
    detailText(d.sales),
    new Intl.ListFormat(i18n.locale).format(d.sales.figures.map((f) => FIGURE_LABEL[f])),
    spreadText(d.sales, profileNames),
    entities(d.sales.entities.length),
  ]
    .filter(Boolean)
    .join(' · ')
}

/** The round a setup is compared with: the one it was created from, else the latest earlier round
 * of the same kind (a forecast without an earlier forecast: its year's budget). Rounds come
 * newest first. */
export function referenceRound(rounds: Version[], current: Version, copiedFrom: string | null): Version | null {
  const from = copiedFrom ? rounds.find((r) => r.code === copiedFrom) : undefined
  if (from) return from
  const older = rounds.slice(rounds.findIndex((r) => r.code === current.code) + 1)
  return (
    older.find((r) => r.kind === current.kind) ??
    (current.kind === 'forecast' ? older.find((r) => r.kind === 'budget' && r.fiscal_year === current.fiscal_year) : undefined) ??
    null
  )
}

const entities = (count: number) => plural(count, { one: '# entity', other: '# entities' })
const costCenters = (count: number) => plural(count, { one: '# cost center', other: '# cost centers' })

function planned(d: SetupDraft, ctx: Context): number {
  return d.planned_cost_centers ? d.planned_cost_centers.length : ctx.plannedBefore
}

function formLabel(d: SetupDraft, form: SetupDraft['default_form']): string {
  return formsFor(d.grain).find((f) => f.form === form)?.label ?? form
}

export function comparisonLabel(c: ComparisonColumn, rounds: Version[]): string {
  switch (c.kind) {
    case 'prior_year_actuals':
      return t`Prior-year actuals`
    case 'actuals':
      return t`Actuals to date`
    case 'projection':
      return t`Projection`
    default:
      return rounds.find((r) => r.code === c.version_code)?.name ?? c.version_code ?? t`Version`
  }
}

/** The default form, with the spread it names where it names one. */
function defaultText(d: SetupDraft, ctx: Context): string {
  const spread = d.default_profile_code
    ? (ctx.profileNames?.[d.default_profile_code] ?? d.default_profile_code)
    : d.default_reference_version_code
      ? t`like ${{ round: ctx.rounds.find((r) => r.code === d.default_reference_version_code)?.name ?? d.default_reference_version_code }}`
      : d.default_even
        ? t({ message: 'even', comment: 'a year total spread evenly over the months' })
        : null
  return [formLabel(d, d.default_form), spread].filter(Boolean).join(' · ')
}

function capexText(d: SetupDraft): string {
  if (!d.capex) return t`Off`
  const parts = [
    d.capex.project_threshold
      ? t`projects from ${{ amount: Number(d.capex.project_threshold).toLocaleString('en') }}`
      : t`no project threshold`,
  ]
  if (d.capex.cash_out) parts.push(t`cash out`)
  return parts.join(' · ')
}

function workforceText(d: SetupDraft): string {
  if (!d.workforce_mode) return t`Off`
  return [MODES[d.workforce_mode], d.personnel_costs ? t`personnel costs` : null].filter(Boolean).join(' · ')
}

/** The one line a step shows in the step list. */
export function summary(step: StepId, d: SetupDraft, ctx: Context): string {
  switch (step) {
    case 'round':
      return [
        d.grain === 'quarter' ? t`By quarter` : t`By month`,
        d.actuals_through ? t`actuals through ${{ month: monthName(d.actuals_through) }}` : null,
        d.deadline ? t`due ${{ date: d.deadline }}` : t`no deadline`,
      ]
        .filter(Boolean)
        .join(' · ')
    case 'cost_centers':
      return t({ message: plural({ count: planned(d, ctx) }, { one: '# planned', other: '# planned' }), comment: 'number of cost centers' })
    case 'modules': {
      const ids: ModuleId[] = ['cost_center_planning', 'workforce', 'capacity', 'capex', 'sales']
      return t({
        message: plural(
          { count: ids.filter((m) => moduleOn(d, m)).length },
          { one: `# of ${{ total: ids.length }} on`, other: `# of ${{ total: ids.length }} on` },
        ),
        comment: 'how many modules are switched on',
      })
    }
    case 'cost_center_planning':
      return `${formLabel(d, d.default_form)} · ${plural({ count: d.comparisons.length }, { one: '# column', other: '# columns' })}`
    case 'capacity': {
      if (!moduleOn(d, 'capacity')) return t`Off`
      const productive = new Set([...(d.capacity_work_centers ?? []), ...(d.capacity_workforce ?? [])])
      return t({
        message: plural({ count: productive.size }, { one: '# productive', other: '# productive' }),
        comment: 'number of cost centers',
      })
    }
    case 'workforce':
      return workforceText(d)
    case 'capex':
      return d.capex ? (d.capex.cash_out ? t`On · cash out` : t`On`) : t`Off`
    case 'sales':
      return d.sales ? `${salesLines(d.sales)} · ${entities(d.sales.entities.length)}` : t`Off`
    case 'review':
      return ''
  }
}

/** What needs the controller's attention before saving; ``how`` says what to do about it, on its
 * step only. */
export type Warning = { step: StepId; text: string; how?: string }

export function warnings(d: SetupDraft, ctx: Context): Warning[] {
  const out: Warning[] = []
  if (planned(d, ctx) === 0) out.push({ step: 'cost_centers', text: t`No cost center is planned.` })
  if (d.default_form === 'annual_profile' && !d.default_profile_code)
    out.push({ step: 'cost_center_planning', text: t`The default entry form spreads by season without a profile.` })
  if (d.entry_forms.some((r) => r.form === 'annual_profile' && !r.profile_code))
    out.push({ step: 'cost_center_planning', text: t`An exception spreads by season without a profile.` })
  if (!ctx.actualsAvailable && d.comparisons.some((c) => c.kind !== 'version'))
    out.push({ step: 'cost_center_planning', text: t`Actuals columns, but no actuals are mapped yet.` })
  const productive = (d.capacity_work_centers ?? []).length + (d.capacity_workforce ?? []).length
  if (d.capacity && productive === 0)
    out.push({
      step: 'capacity',
      text: t`No productive cost center yet.`,
      how: t`Toggle Work centers and optionally Workforce positions below.`,
    })
  if ((d.capacity_workforce ?? []).length > 0 && (d.workforce_mode !== 'positions' || !d.fte_hours?.trim()))
    out.push({ step: 'capacity', text: t`Capacity from the workforce needs positions and hours per FTE.` })
  if (d.workforce_mode === 'positions' && (d.capacity_workforce ?? []).length > 0 && !d.fte_hours?.trim())
    out.push({ step: 'workforce', text: t`Hours per FTE are missing.` })
  if (d.sales?.spread === 'profile' && !d.sales.profile_code)
    out.push({ step: 'sales', text: t`Sales spread by a profile without one.`, how: t`Pick or add a profile below.` })
  if (d.sales && d.sales.entities.length === 0)
    out.push({ step: 'sales', text: t`No entity’s sales are planned.`, how: t`Tick the entities below.` })
  return out
}

/** A setting that can differ between two setups. */
export type Setting =
  | 'grain'
  | 'actuals_through'
  | 'deadline'
  | 'planned_cost_centers'
  | ModuleId
  | 'default_form'
  | 'entry_forms'
  | 'comparisons'
  | 'module_accounts'
  | 'not_planned_accounts'
  | 'total_lines'
  | 'account_sets'
  | 'work_centers'
  | 'positions'
  | 'mode'
  | 'personnel_costs'
  | 'fte_hours'
  | 'settings'

export type Difference = { step: StepId; setting: Setting; label: string; from: string; to: string }

/** How setup ``to`` differs from setup ``from``, setting by setting, in the steps' words. */
export function differences(from: SetupDraft, to: SetupDraft, ctx: Context, fromCtx: Context = ctx): Difference[] {
  const out: Difference[] = []
  const add = (step: StepId, setting: Setting, label: string, a: string, b: string) => {
    if (a !== b) out.push({ step, setting, label, from: a, to: b })
  }
  const none = t`none`
  const list = (xs: string[], empty = none) => (xs.length ? xs.join(', ') : empty)
  const onOff = (on: boolean) => (on ? t`On` : t`Off`)
  const sets = (d: SetupDraft) =>
    list(
      (d.account_sets ?? []).map(
        (s) =>
          `${s.name} (${plural({ count: s.accounts.length }, { one: '# account', other: '# accounts' })}, ${(s.assigned_to ?? []).length ? t({ message: `on ${{ cost_centers: (s.assigned_to ?? []).join(', ') }}`, comment: 'the cost centers an account set is assigned to' }) : t`not assigned`})`,
      ),
    )
  const rules = (d: SetupDraft) =>
    list(
      d.entry_forms.map(
        (r) =>
          `${r.account_code}: ${formLabel(d, r.form)}${r.even ? ` · ${t({ message: 'even', comment: 'a year total spread evenly over the months' })}` : ''}`,
      ),
    )
  const columns = (d: SetupDraft, c: Context) =>
    list(
      d.comparisons.map((x) => {
        const column = comparisonLabel(x, c.rounds)
        return x.through ? t`${column} through ${{ month: monthName(x.through) }}` : column
      }),
    )

  const grain = (d: SetupDraft) => (d.grain === 'quarter' ? t`Quarter` : t`Month`)
  const through = (d: SetupDraft) => (d.actuals_through ? monthName(d.actuals_through) : none)
  add('round', 'grain', t({ message: 'Planned by', comment: 'the period a round is planned by: Month or Quarter' }), grain(from), grain(to))
  add('round', 'actuals_through', t`Actuals through`, through(from), through(to))
  add('round', 'deadline', t`Deadline`, from.deadline ?? none, to.deadline ?? none)

  const before = new Set(from.planned_cost_centers ?? [])
  const after = new Set(to.planned_cost_centers ?? [])
  if (from.planned_cost_centers && to.planned_cost_centers) {
    const gained = [...after].filter((c) => !before.has(c))
    const lost = [...before].filter((c) => !after.has(c))
    if (gained.length || lost.length)
      out.push({
        step: 'cost_centers',
        setting: 'planned_cost_centers',
        label: t`Cost centers planned`,
        from: String(before.size),
        to: `${after.size}${gained.length ? ` · +${list(gained.slice(0, 5))}${gained.length > 5 ? ' …' : ''}` : ''}${lost.length ? ` · −${list(lost.slice(0, 5))}${lost.length > 5 ? ' …' : ''}` : ''}`,
      })
  } else add('cost_centers', 'planned_cost_centers', t`Cost centers planned`, String(planned(from, fromCtx)), String(planned(to, ctx)))

  // A module's own settings count only where both setups plan it; on or off is the Modules row.
  const both = (m: ModuleId) => moduleOn(from, m) && moduleOn(to, m)
  for (const m of ['workforce', 'capacity', 'capex', 'sales'] as const)
    add('modules', m, STEPS.find((s) => s.id === m)?.label ?? m, onOff(moduleOn(from, m)), onOff(moduleOn(to, m)))

  add('cost_center_planning', 'default_form', t`Default entry form`, defaultText(from, fromCtx), defaultText(to, ctx))
  add('cost_center_planning', 'entry_forms', t`Entry form exceptions`, rules(from), rules(to))
  add('cost_center_planning', 'comparisons', t`Comparison columns`, columns(from, fromCtx), columns(to, ctx))
  add(
    'cost_center_planning',
    'module_accounts',
    t`Account groups planned`,
    list(from.module_accounts ?? [], t`all`),
    list(to.module_accounts ?? [], t`all`),
  )
  add(
    'cost_center_planning',
    'not_planned_accounts',
    t`Accounts not planned`,
    list(from.not_planned_accounts),
    list(to.not_planned_accounts),
  )
  add(
    'cost_center_planning',
    'total_lines',
    t({ message: 'Counts in', comment: 'the total line of the sheet an account is added to' }),
    list((from.total_lines ?? []).map((t) => `${t.account_code}: ${t.line}`)),
    list((to.total_lines ?? []).map((t) => `${t.account_code}: ${t.line}`)),
  )
  add('cost_center_planning', 'account_sets', t`Account sets`, sets(from), sets(to))

  if (both('capacity'))
    add(
      'capacity',
      'work_centers',
      t`Work center capacity`,
      costCenters((from.capacity_work_centers ?? []).length),
      costCenters((to.capacity_work_centers ?? []).length),
    )
  if (both('capacity'))
    add(
      'capacity',
      'positions',
      t`Workforce capacity`,
      costCenters((from.capacity_workforce ?? []).length),
      costCenters((to.capacity_workforce ?? []).length),
    )

  if (both('workforce')) {
    add(
      'workforce',
      'mode',
      t`Mode`,
      from.workforce_mode ? MODES[from.workforce_mode] : t`Off`,
      to.workforce_mode ? MODES[to.workforce_mode] : t`Off`,
    )
    add('workforce', 'personnel_costs', t`Personnel costs`, onOff(!!from.personnel_costs), onOff(!!to.personnel_costs))
    add('workforce', 'fte_hours', t`Hours per FTE`, from.fte_hours?.trim() || none, to.fte_hours?.trim() || none)
  }
  if (both('capex')) add('capex', 'settings', t`Settings`, capexText(from), capexText(to))
  if (both('sales')) {
    add('sales', 'settings', t`Settings`, salesText(from, fromCtx.profileNames), salesText(to, ctx.profileNames))
    const salesColumns = (d: SetupDraft, c: Context) => list((d.sales?.comparisons ?? []).map((x) => comparisonLabel(x, c.rounds)))
    add('sales', 'comparisons', t`Comparison columns`, salesColumns(from, fromCtx), salesColumns(to, ctx))
  }
  return out
}

/** The reference round's value for one setting, when it differs from the draft's: the inline
 * "B2026: …" a step shows beside a setting. */
export function was(diffs: Difference[] | null, step: StepId, setting: Setting): string | null {
  return diffs?.find((d) => d.step === step && d.setting === setting)?.from ?? null
}

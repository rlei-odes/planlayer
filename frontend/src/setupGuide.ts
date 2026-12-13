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
  { id: 'round', label: 'Round' },
  { id: 'cost_centers', label: 'Cost centers' },
  { id: 'modules', label: 'Modules' },
  { id: 'cost_center_planning', label: 'Cost center planning', module: 'cost_center_planning' },
  // Workforce before capacity: capacity from the workforce needs its positions and hours per FTE.
  { id: 'workforce', label: 'Workforce', module: 'workforce' },
  { id: 'capacity', label: 'Capacity', module: 'capacity' },
  { id: 'capex', label: 'Capex', module: 'capex' },
  { id: 'sales', label: 'Sales', module: 'sales' },
  { id: 'review', label: 'Review & save' },
]

export type Context = {
  rounds: Version[]
  /** Cost centers planned when the draft lists none (planned_cost_centers null: unchanged). */
  plannedBefore: number
  actualsAvailable: boolean
  /** Capacity's module is on in the draft though no cost center is productive yet. */
  capacityShown?: boolean
  /** Seasonality profile names by code. */
  profileNames?: Record<string, string>
}

const MODES: Record<NonNullable<SetupDraft['workforce_mode']>, string> = {
  fte: 'FTE',
  headcount: 'Headcount',
  both: 'FTE and headcount',
  positions: 'Positions',
}

export function moduleOn(d: SetupDraft, m: ModuleId, capacityShown = false): boolean {
  switch (m) {
    case 'cost_center_planning':
      return true
    case 'capacity':
      return capacityShown || (d.capacity_work_centers ?? []).length > 0 || (d.capacity_workforce ?? []).length > 0
    case 'workforce':
      return !!d.workforce_mode
    case 'capex':
      return d.capex != null
    case 'sales':
      return d.sales != null
  }
}

export const DIMENSION_LABEL: Record<NonNullable<SetupDraft['sales']>['outer'], string> = {
  business_line: 'Business line',
  customer: 'Customer',
  product: 'Product',
  country: 'Country',
}
const FIGURE_LABEL: Record<NonNullable<SetupDraft['sales']>['figures'][number], string> = {
  sales: 'Sales',
  order_intake: 'Order intake',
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
      return 'every customer in detail'
    case 'top':
      return `top ${shown} customers`
    default:
      return `customers making ${shown} %`
  }
}

/** What a typed sales total spreads by. */
function spreadText(s: NonNullable<SetupDraft['sales']>, profileNames?: Record<string, string>): string {
  switch (s.spread ?? 'even') {
    case 'actuals':
      return 'spread like last year'
    case 'profile':
      return `spread by ${s.profile_code ? (profileNames?.[s.profile_code] ?? s.profile_code) : 'a profile'}`
    default:
      return 'spread evenly'
  }
}

function salesText(d: SetupDraft, profileNames?: Record<string, string>): string {
  if (!d.sales) return 'Off'
  return [
    salesLines(d.sales),
    detailText(d.sales),
    d.sales.figures.map((f) => FIGURE_LABEL[f]).join(' and '),
    spreadText(d.sales, profileNames),
    plural(d.sales.entities.length, 'entity', 'entities'),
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

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

function planned(d: SetupDraft, ctx: Context): number {
  return d.planned_cost_centers ? d.planned_cost_centers.length : ctx.plannedBefore
}

function formLabel(d: SetupDraft, form: SetupDraft['default_form']): string {
  return formsFor(d.grain).find((f) => f.form === form)?.label ?? form
}

export function comparisonLabel(c: ComparisonColumn, rounds: Version[]): string {
  switch (c.kind) {
    case 'prior_year_actuals':
      return 'Prior-year actuals'
    case 'actuals':
      return 'Actuals to date'
    case 'projection':
      return 'Projection'
    default:
      return rounds.find((r) => r.code === c.version_code)?.name ?? c.version_code ?? 'Version'
  }
}

/** The default form, with the spread it names where it names one. */
function defaultText(d: SetupDraft, ctx: Context): string {
  const spread = d.default_profile_code
    ? (ctx.profileNames?.[d.default_profile_code] ?? d.default_profile_code)
    : d.default_reference_version_code
      ? `like ${ctx.rounds.find((r) => r.code === d.default_reference_version_code)?.name ?? d.default_reference_version_code}`
      : d.default_even
        ? 'even'
        : null
  return [formLabel(d, d.default_form), spread].filter(Boolean).join(' · ')
}

function capexText(d: SetupDraft): string {
  if (!d.capex) return 'Off'
  const parts = [
    d.capex.project_threshold ? `projects from ${Number(d.capex.project_threshold).toLocaleString('en')}` : 'no project threshold',
  ]
  if (d.capex.cash_out) parts.push('cash out')
  return parts.join(' · ')
}

function workforceText(d: SetupDraft): string {
  if (!d.workforce_mode) return 'Off'
  return [MODES[d.workforce_mode], d.personnel_costs ? 'personnel costs' : null].filter(Boolean).join(' · ')
}

/** The one line a step shows in the step list. */
export function summary(step: StepId, d: SetupDraft, ctx: Context): string {
  switch (step) {
    case 'round':
      return [
        d.grain === 'quarter' ? 'By quarter' : 'By month',
        d.actuals_through ? `actuals through ${monthName(d.actuals_through)}` : null,
        d.deadline ? `due ${d.deadline}` : 'no deadline',
      ]
        .filter(Boolean)
        .join(' · ')
    case 'cost_centers':
      return `${planned(d, ctx)} planned`
    case 'modules': {
      const ids: ModuleId[] = ['cost_center_planning', 'workforce', 'capacity', 'capex', 'sales']
      return `${ids.filter((m) => moduleOn(d, m, ctx.capacityShown)).length} of ${ids.length} on`
    }
    case 'cost_center_planning':
      return `${formLabel(d, d.default_form)} · ${plural(d.comparisons.length, 'column')}`
    case 'capacity': {
      if (!moduleOn(d, 'capacity', ctx.capacityShown)) return 'Off'
      const productive = new Set([...(d.capacity_work_centers ?? []), ...(d.capacity_workforce ?? [])])
      return `${productive.size} productive`
    }
    case 'workforce':
      return workforceText(d)
    case 'capex':
      return d.capex ? (d.capex.cash_out ? 'On · cash out' : 'On') : 'Off'
    case 'sales':
      return d.sales ? `${salesLines(d.sales)} · ${plural(d.sales.entities.length, 'entity', 'entities')}` : 'Off'
    case 'review':
      return ''
  }
}

/** What needs the controller's attention before saving, per step. */
/** A warning; ``how`` says what to do about it, on its step only. */
export type Warning = { step: StepId; text: string; how?: string }

export function warnings(d: SetupDraft, ctx: Context): Warning[] {
  const out: Warning[] = []
  if (planned(d, ctx) === 0) out.push({ step: 'cost_centers', text: 'No cost center is planned.' })
  if (d.default_form === 'annual_profile' && !d.default_profile_code)
    out.push({ step: 'cost_center_planning', text: 'The default entry form spreads by season without a profile.' })
  if (d.entry_forms.some((r) => r.form === 'annual_profile' && !r.profile_code))
    out.push({ step: 'cost_center_planning', text: 'An exception spreads by season without a profile.' })
  if (!ctx.actualsAvailable && d.comparisons.some((c) => c.kind !== 'version'))
    out.push({ step: 'cost_center_planning', text: 'Actuals columns, but no actuals are mapped yet.' })
  const productive = (d.capacity_work_centers ?? []).length + (d.capacity_workforce ?? []).length
  if (ctx.capacityShown && productive === 0)
    out.push({
      step: 'capacity',
      text: 'No productive cost center yet.',
      how: 'Toggle Work centers and optionally Workforce positions below.',
    })
  if ((d.capacity_workforce ?? []).length > 0 && (d.workforce_mode !== 'positions' || !d.fte_hours?.trim()))
    out.push({ step: 'capacity', text: 'Capacity from the workforce needs positions and hours per FTE.' })
  if (d.workforce_mode === 'positions' && (d.capacity_workforce ?? []).length > 0 && !d.fte_hours?.trim())
    out.push({ step: 'workforce', text: 'Hours per FTE are missing.' })
  if (d.sales?.spread === 'profile' && !d.sales.profile_code)
    out.push({ step: 'sales', text: 'Sales spread by a profile without one.', how: 'Pick or add a profile below.' })
  if (d.sales && d.sales.entities.length === 0)
    out.push({ step: 'sales', text: 'No entity’s sales are planned.', how: 'Tick the entities below.' })
  return out
}

export type Difference = { step: StepId; what: string; from: string; to: string }

/** How setup ``to`` differs from setup ``from``, setting by setting, in the steps' words. */
export function differences(from: SetupDraft, to: SetupDraft, ctx: Context, fromCtx: Context = ctx): Difference[] {
  const out: Difference[] = []
  const add = (step: StepId, what: string, a: string, b: string) => {
    if (a !== b) out.push({ step, what, from: a, to: b })
  }
  const list = (xs: string[]) => (xs.length ? xs.join(', ') : 'none')
  const sets = (d: SetupDraft) =>
    list(
      (d.account_sets ?? []).map(
        (s) =>
          `${s.name} (${plural(s.accounts.length, 'account')}, ${(s.assigned_to ?? []).length ? `on ${(s.assigned_to ?? []).join(', ')}` : 'not assigned'})`,
      ),
    )
  const rules = (d: SetupDraft) => list(d.entry_forms.map((r) => `${r.account_code}: ${formLabel(d, r.form)}${r.even ? ' · even' : ''}`))
  const columns = (d: SetupDraft, c: Context) =>
    list(d.comparisons.map((x) => comparisonLabel(x, c.rounds) + (x.through ? ` through ${monthName(x.through)}` : '')))

  add('round', 'Planned by', from.grain === 'quarter' ? 'Quarter' : 'Month', to.grain === 'quarter' ? 'Quarter' : 'Month')
  add(
    'round',
    'Actuals through',
    from.actuals_through ? monthName(from.actuals_through) : 'none',
    to.actuals_through ? monthName(to.actuals_through) : 'none',
  )
  add('round', 'Deadline', from.deadline ?? 'none', to.deadline ?? 'none')

  const before = new Set(from.planned_cost_centers ?? [])
  const after = new Set(to.planned_cost_centers ?? [])
  if (from.planned_cost_centers && to.planned_cost_centers) {
    const gained = [...after].filter((c) => !before.has(c))
    const lost = [...before].filter((c) => !after.has(c))
    if (gained.length || lost.length)
      out.push({
        step: 'cost_centers',
        what: 'Cost centers planned',
        from: String(before.size),
        to: `${after.size}${gained.length ? ` · +${list(gained.slice(0, 5))}${gained.length > 5 ? ' …' : ''}` : ''}${lost.length ? ` · −${list(lost.slice(0, 5))}${lost.length > 5 ? ' …' : ''}` : ''}`,
      })
  } else add('cost_centers', 'Cost centers planned', String(planned(from, fromCtx)), String(planned(to, ctx)))

  // A module's own settings count only where both setups plan it; on or off is the Modules row.
  const both = (m: ModuleId) => moduleOn(from, m, fromCtx.capacityShown) && moduleOn(to, m, ctx.capacityShown)
  for (const m of ['workforce', 'capacity', 'capex', 'sales'] as const)
    add(
      'modules',
      STEPS.find((s) => s.id === m)?.label ?? m,
      moduleOn(from, m, fromCtx.capacityShown) ? 'On' : 'Off',
      moduleOn(to, m, ctx.capacityShown) ? 'On' : 'Off',
    )

  add('cost_center_planning', 'Default entry form', defaultText(from, fromCtx), defaultText(to, ctx))
  add('cost_center_planning', 'Entry form exceptions', rules(from), rules(to))
  add('cost_center_planning', 'Comparison columns', columns(from, fromCtx), columns(to, ctx))
  add(
    'cost_center_planning',
    'Account groups planned',
    list(from.module_accounts ?? []) === 'none' ? 'all' : list(from.module_accounts ?? []),
    list(to.module_accounts ?? []) === 'none' ? 'all' : list(to.module_accounts ?? []),
  )
  add('cost_center_planning', 'Accounts not planned', list(from.not_planned_accounts), list(to.not_planned_accounts))
  add(
    'cost_center_planning',
    'Counts in',
    list((from.total_lines ?? []).map((t) => `${t.account_code}: ${t.line}`)),
    list((to.total_lines ?? []).map((t) => `${t.account_code}: ${t.line}`)),
  )
  add('cost_center_planning', 'Account sets', sets(from), sets(to))

  if (both('capacity'))
    add(
      'capacity',
      'Work center capacity',
      plural((from.capacity_work_centers ?? []).length, 'cost center'),
      plural((to.capacity_work_centers ?? []).length, 'cost center'),
    )
  if (both('capacity'))
    add(
      'capacity',
      'Workforce capacity',
      plural((from.capacity_workforce ?? []).length, 'cost center'),
      plural((to.capacity_workforce ?? []).length, 'cost center'),
    )

  if (both('workforce')) {
    add('workforce', 'Mode', workforceText(from).split(' · ')[0], workforceText(to).split(' · ')[0])
    add('workforce', 'Personnel costs', from.personnel_costs ? 'On' : 'Off', to.personnel_costs ? 'On' : 'Off')
    add('workforce', 'Hours per FTE', from.fte_hours?.trim() || 'none', to.fte_hours?.trim() || 'none')
  }
  if (both('capex')) add('capex', 'Settings', capexText(from), capexText(to))
  if (both('sales')) {
    add('sales', 'Settings', salesText(from, fromCtx.profileNames), salesText(to, ctx.profileNames))
    const salesColumns = (d: SetupDraft, c: Context) => list((d.sales?.comparisons ?? []).map((x) => comparisonLabel(x, c.rounds)))
    add('sales', 'Comparison columns', salesColumns(from, fromCtx), salesColumns(to, ctx))
  }
  return out
}

/** The reference round's value for one setting, when it differs from the draft's: the inline
 * "B2026: …" a step shows beside a setting. */
export function was(diffs: Difference[] | null, step: StepId, what: string): string | null {
  return diffs?.find((d) => d.step === step && d.what === what)?.from ?? null
}

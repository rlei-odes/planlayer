import { t } from '@lingui/core/macro'
import { formatNumber, parseNumber } from './amounts'
import { checkSession, detailOf, fetchApi, type EntryForm, type MemberRow, type Version } from './api'
import type { ClearingOut, LatestActualsOut } from './schema'
import type { Option } from './Select'
import type { NewRound, Profile, Scope, SetupDraft, SetupView } from './setupTypes'

// Shared by the setup page and its parts (E-03): the setup API, entry forms, account options.

type Form = { form: EntryForm; label: string; explain: string }

// What a planner types on a line of each form, and what the months show. The spread a form names
// is the line's start: on the sheet a planner can choose another for one line (ADR 0007).
const MONTH_FORMS: Form[] = [
  { form: 'monthly', label: t`Monthly`, explain: t`Planners type each month, or a year total that spreads as set here.` },
  { form: 'annual', label: t`Year only`, explain: t`Planners type the year total. Months are hidden and stored evenly.` },
  { form: 'annual_even', label: t`Year · even`, explain: t`Planners type the year total. The months show it spread evenly, read only.` },
  {
    form: 'annual_profile',
    label: t`Year · season`,
    explain: t`Planners type the year total. The months show it spread by a seasonality profile, read only.`,
  },
  {
    form: 'annual_reference',
    label: t`Year · reference`,
    explain: t`Planners type the year total. The months show it spread like last year’s actuals or another round, read only.`,
  },
]

// A round planned by quarter (ADR 0015): a monthly line takes quarter totals, each spread over
// its months; the year forms show their quarters read only. Months are stored either way.
const QUARTER_FORMS: Form[] = [
  {
    form: 'monthly',
    label: t`Quarterly`,
    explain: t`Planners type each quarter, or a year total; both spread over the months as set here.`,
  },
  { form: 'annual', label: t`Year only`, explain: t`Planners type the year total. Quarters are hidden and the months stored evenly.` },
  { form: 'annual_even', label: t`Year · even`, explain: t`Planners type the year total. The quarters show it spread evenly, read only.` },
  {
    form: 'annual_profile',
    label: t`Year · season`,
    explain: t`Planners type the year total. The quarters show it spread by a seasonality profile, read only.`,
  },
  {
    form: 'annual_reference',
    label: t`Year · reference`,
    explain: t`Planners type the year total. The quarters show it spread like last year’s actuals or another round, read only.`,
  },
]

/** The entry forms as a round's grain presents them. */
export function formsFor(grain: SetupDraft['grain']): Form[] {
  return grain === 'quarter' ? QUARTER_FORMS : MONTH_FORMS
}

export function formOptions(grain: SetupDraft['grain']): Option<EntryForm>[] {
  return formsFor(grain).map((f) => ({ value: f.form, label: f.label }))
}

export const PROFILE_FORMS: EntryForm[] = ['monthly', 'annual_profile']

export const REFERENCE_FORMS: EntryForm[] = ['monthly', 'annual_reference']

/** A form's spread as one choice: '' last year's actuals, `even`, `p:` a profile, `v:` a round. */
export type Basis = { profile_code?: string | null; reference_version_code?: string | null; even?: boolean | null }

type BasisFields = { profile_code: string | null; reference_version_code: string | null; even: boolean }

export function basisValue(b: Basis): string {
  return b.profile_code ? `p:${b.profile_code}` : b.reference_version_code ? `v:${b.reference_version_code}` : b.even ? 'even' : ''
}

export function basisOf(value: string): BasisFields {
  return {
    profile_code: value.startsWith('p:') ? value.slice(2) : null,
    reference_version_code: value.startsWith('v:') ? value.slice(2) : null,
    even: value === 'even',
  }
}

/** The spreads a form offers; none for the forms that spread evenly. */
export function basisOptions(form: EntryForm, profiles: Profile[], rounds: Version[], current: string): Option[] {
  const actuals = { value: '', label: 'Like last year’s actuals' }
  const versions = rounds.filter((v) => v.code !== current).map((v) => ({ value: `v:${v.code}`, label: `Like ${v.name}` }))
  const seasons = profiles.map((p) => ({ value: `p:${p.code}`, label: `Season: ${p.name}` }))
  switch (form) {
    case 'monthly':
      return [actuals, { value: 'even', label: 'Evenly' }, ...versions, ...seasons]
    case 'annual_profile':
      return seasons
    case 'annual_reference':
      return [actuals, ...versions]
    default:
      return []
  }
}

/** The spread kept when a form changes, or the form's first. */
export function basisFor(form: EntryForm, b: Basis, profiles: Profile[]): BasisFields {
  return {
    profile_code: PROFILE_FORMS.includes(form)
      ? (b.profile_code ?? (form === 'annual_profile' ? (profiles[0]?.code ?? null) : null))
      : null,
    reference_version_code: REFERENCE_FORMS.includes(form) ? (b.reference_version_code ?? null) : null,
    even: form === 'monthly' && !!b.even,
  }
}

export type ProfilePreset = 'working_days' | 'calendar_days'

/** A save in an open round that clears plan values: what it clears, to confirm (409). */
export class ClearingNeeded extends Error {
  clearing: ClearingOut

  constructor(clearing: ClearingOut) {
    super(clearing.detail)
    this.clearing = clearing
  }
}

// Workflow statuses whose plan values a save may clear; on others they are locked.
const EDITABLE = ['not_started', 'in_progress']

/** The cost centers a clearing must leave alone until they are reopened. */
export function locked(c: ClearingOut): ClearingOut['cost_centers'] {
  return c.cost_centers.filter((cc) => !EDITABLE.includes(cc.status))
}

/** The draft with its typed numbers in plain decimals: they are typed in the user's number
 * format (1800,5 or 1'000'000). A number that doesn't read stays as typed, for the server to
 * refuse. */
function canonical(draft: SetupDraft): SetupDraft {
  const plain = (v: string | null | undefined) => (v ? (parseNumber(v) ?? v) : v)
  return {
    ...draft,
    fte_hours: plain(draft.fte_hours),
    capex: draft.capex && { ...draft.capex, project_threshold: plain(draft.capex.project_threshold) },
    sales: draft.sales && {
      ...draft.sales,
      detail_value: draft.sales.detail_value?.trim() === '' ? null : plain(draft.sales.detail_value),
    },
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetchApi(url, { headers: { 'Content-Type': 'application/json' }, ...init })
  checkSession(response)
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    if (response.status === 409 && Array.isArray(body.cost_centers)) throw new ClearingNeeded(body as ClearingOut)
    throw new Error(detailOf(body, response))
  }
  return (response.status === 204 ? null : response.json()) as Promise<T>
}

export const setupApi = {
  get: (code: string) =>
    request<SetupView>(`/api/rounds/${encodeURIComponent(code)}/setup`).then((v) => ({
      ...v,
      setup: {
        ...v.setup,
        sales: v.setup.sales && {
          ...v.setup.sales,
          detail_value: formatNumber(v.setup.sales.detail_value ?? null) || null,
        },
      },
    })),
  scope: (code: string) => request<Scope>(`/api/rounds/${encodeURIComponent(code)}/scope`),
  save: (code: string, draft: SetupDraft, clearValues = false) =>
    request<null>(`/api/rounds/${encodeURIComponent(code)}/setup${clearValues ? '?clear_values=true' : ''}`, {
      method: 'PUT',
      body: JSON.stringify(canonical(draft)),
    }),
  createRound: (round: NewRound) => request<Version>('/api/rounds', { method: 'POST', body: JSON.stringify(round) }),
  profiles: () => request<Profile[]>('/api/profiles'),
  addProfile: (p: Profile) => request<null>('/api/profiles', { method: 'POST', body: JSON.stringify(p) }),
  updateProfile: (p: Profile) => request<null>(`/api/profiles/${encodeURIComponent(p.code)}`, { method: 'PUT', body: JSON.stringify(p) }),
  deleteProfile: (code: string) => request<null>(`/api/profiles/${encodeURIComponent(code)}`, { method: 'DELETE' }),
  preset: (preset: ProfilePreset, fiscalYear: number) => request<string[]>(`/api/profile-presets/${preset}?fiscal_year=${fiscalYear}`),
  latestActuals: () => request<LatestActualsOut>('/api/actuals/latest'),
}

export type DraftProps = { draft: SetupDraft; setDraft: (d: SetupDraft) => void }

export function accountOptions(accounts: MemberRow[], groupsToo: boolean): Option[] {
  return accounts
    .filter((a) => groupsToo || !a.is_group)
    .map((a) => ({
      value: a.code,
      label: a.is_group ? a.name : `${a.code} ${a.name}`,
      hint: a.is_group ? 'group' : undefined,
      depth: groupsToo ? a.depth : 0,
      strong: a.is_group,
    }))
}

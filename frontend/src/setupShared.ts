import type { EntryForm, MemberRow, Version } from './api'
import type { ClearingOut, LatestActualsOut } from './schema'
import type { Option } from './Select'
import type { NewRound, Profile, Scope, SetupDraft, SetupView } from './setupTypes'

// Shared by the setup page and its parts (E-03): the setup API, entry forms, account options.

type Form = { form: EntryForm; label: string; explain: string }

const MONTH_FORMS: Form[] = [
  { form: 'monthly', label: 'Monthly', explain: 'Planners type each month. A year total they type spreads by last year’s actuals.' },
  { form: 'annual', label: 'Year only', explain: 'Planners type only the year total; months are not shown and are stored evenly.' },
  { form: 'annual_even', label: 'Year · even', explain: 'Planners type the year total; the months show it spread evenly.' },
  { form: 'annual_profile', label: 'Year · season', explain: 'Planners type the year total; it spreads by a seasonality profile.' },
  { form: 'annual_reference', label: 'Year · reference', explain: 'Planners type the year total; it spreads like last year’s actuals or another version.' },
]

// A round planned by quarter (ADR 0015): a monthly line takes quarter totals, each spread over
// its months; the year forms show their quarters read only. Months are stored either way.
const QUARTER_FORMS: Form[] = [
  { form: 'monthly', label: 'Quarterly', explain: 'Planners type each quarter; it spreads over its months by last year’s actuals, as does a year total they type.' },
  { form: 'annual', label: 'Year only', explain: 'Planners type only the year total; quarters are not shown and the months are stored evenly.' },
  { form: 'annual_even', label: 'Year · even', explain: 'Planners type the year total; the quarters show it spread evenly.' },
  { form: 'annual_profile', label: 'Year · season', explain: 'Planners type the year total; it spreads by a seasonality profile, and the quarters show it.' },
  { form: 'annual_reference', label: 'Year · reference', explain: 'Planners type the year total; it spreads like last year’s actuals or another version, and the quarters show it.' },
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

export type Level = 'simple' | 'medium' | 'full'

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

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { headers: { 'Content-Type': 'application/json' }, ...init })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    if (response.status === 409 && Array.isArray(body.cost_centers)) throw new ClearingNeeded(body as ClearingOut)
    throw new Error(typeof body.detail === 'string' ? body.detail : `${response.status} ${response.statusText}`)
  }
  return (response.status === 204 ? null : response.json()) as Promise<T>
}

export const setupApi = {
  get: (code: string) => request<SetupView>(`/api/rounds/${encodeURIComponent(code)}/setup`),
  scope: (code: string) => request<Scope>(`/api/rounds/${encodeURIComponent(code)}/scope`),
  save: (code: string, draft: SetupDraft, clearValues = false) =>
    request<null>(`/api/rounds/${encodeURIComponent(code)}/setup${clearValues ? '?clear_values=true' : ''}`, {
      method: 'PUT',
      body: JSON.stringify(draft),
    }),
  createRound: (round: NewRound) => request<Version>('/api/rounds', { method: 'POST', body: JSON.stringify(round) }),
  profiles: () => request<Profile[]>('/api/profiles'),
  addProfile: (p: Profile) => request<null>('/api/profiles', { method: 'POST', body: JSON.stringify(p) }),
  updateProfile: (p: Profile) =>
    request<null>(`/api/profiles/${encodeURIComponent(p.code)}`, { method: 'PUT', body: JSON.stringify(p) }),
  deleteProfile: (code: string) => request<null>(`/api/profiles/${encodeURIComponent(code)}`, { method: 'DELETE' }),
  preset: (preset: ProfilePreset, fiscalYear: number) =>
    request<string[]>(`/api/profile-presets/${preset}?fiscal_year=${fiscalYear}`),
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


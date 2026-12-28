import { i18n } from '@lingui/core'
import { plural, t } from '@lingui/core/macro'
// API client. The types come from the generated schema.ts (F-04, `npm run gen:api`); the names
// here are the frontend's short names for them.

import type * as S from './schema'

export type RoundStatus = S.Version['status']
export type Status = S.PlanningUnit['status']
export type EntryForm = S.RuleIO['form']
export type Action = S.ActionIn['action']

export type Version = S.Version
export type PlanningUnit = S.PlanningUnit
export type Cell = S.CellOut
export type Row = S.RowOut
export type Grid = S.GridOut
export type Edit = S.EditIn
// Sales planning (ADR 0043).
export type SalesUnit = S.SalesUnitOut
export type SalesGrid = S.SalesGridOut
export type SalesRow = S.SalesRowOut
export type SalesEdit = S.SalesEditIn
export type SalesFigure = SalesGrid['figure']
export type SalesAction = S.SalesActionIn
export type SalesAddable = S.SalesAddableOut
export type SalesResponsibility = S.SalesResponsibilityOut
export type SalesOverview = S.SalesOverviewOut
export type SalesReviewRow = S.SalesReviewRowOut
export type SalesDimension = SalesOverview['by']
/** Which module the Status and Overview pages show (ADR 0043). */
export type ReviewModule = 'cost_center' | 'sales'
export type Conflict = S.ConflictOut
export type Account = S.AccountOut
export type LineSpread = S.LineSpreadIO
export type ProfileRef = S.ProfileIOOutput
export type StatusRow = S.StatusRowOut
export type StatusEvent = S.StatusEventOut
export type Overview = S.OverviewOut
export type Changes = S.ChangesOut
export type ChangeBatch = S.BatchOut
export type ChangeDetail = S.BatchDetailOut
export type ChangeLine = S.LineOut
export type ActionRequest = S.ActionIn
export type NodeOverview = S.NodeOverviewOut
export type Breakdown = S.BreakdownOut
export type Deviations = S.DeviationsOut
export type Deviation = S.DeviationOut
/** What the review pages share: the node and the reference column (ADR 0037). */
export type ReviewAt = { node: string | null; reference: number | null }
export type DeviationQuery = {
  by: 'account' | 'group'
  sort: 'amount' | 'percent'
  min_amount: string
  min_percent: string
  line: string
  group: string
  status: string
}

export type Me = S.Me
export type LoginSettings = S.LoginSettingsIO
export type LoginPage = S.LoginPageOut
export type LoginTest = S.TestOut
export type LoginStep = S.Step
export type LoginEvent = S.LoginEventOut
export type RepeatedFailure = S.RepeatedFailureOut
export type LoginLog = S.LoginLogOut
export type User = S.UserOut
export type Responsibility = S.ResponsibilityOut
export type Responsibilities = S.ResponsibilitiesOut

export type Dataset = S.DatasetOut['dataset']
export type MemberDataset = Exclude<Dataset, 'actuals'>
// The API takes the hierarchy as a plain object and validates it in the sync; these are its forms.
export type Hierarchy = { parent: string } | { levels: { code: string; name: string }[] }
export type Mapping = Omit<S.MappingIO, 'hierarchy'> & { hierarchy: Hierarchy | null }
export type DatasetInfo = Omit<S.DatasetOut, 'mapping'> & { mapping: Mapping | null }
export type Preview = S.QueryPreviewOut
export type SyncPlan = S.PlanOut
export type SyncYears = S.SyncYearsOut
export type MemberRow = S.MemberOut
export type CapacityUnit = S.CapacityUnitOut
export type CapacitySheet = S.CapacitySheetOut
export type CapacityRow = S.CapacityRowOut
export type HoursEdit = S.HoursEditIn
// Capacity from the workforce (ADR 0027).
export type Staff = S.StaffOut
export type StaffPosition = S.StaffPositionOut
export type LineRef = S.LineRefIO
// Workforce planning (ADR 0020).
export type WorkforceSheet = S.WorkforceSheetOut
export type WorkforceRow = S.WorkforceRowOut
export type WorkforceEdit = S.WorkforceEditIn
export type Position = S.PositionOut
export type PositionIn = S.WorkforcePositionIn
export type Transfer = S.TransferOut
export type TransferIn = S.TransferIn
export type TransferTarget = S.TransferTargetOut
export type Home = S.HomeOut
export type RoundWork = S.RoundWorkOut
export type MyCostCenter = S.MyCostCenterOut
// Personnel costs (ADR 0022).
export type PayPage = S.PayPageOut
export type PayPosition = S.PayPositionOut
export type PayUnit = S.PayUnitOut
export type PayUnits = S.PayUnitsOut
export type PayRights = S.PayRightsOut
export type PayRightsRow = S.PayRightsRowOut
export type PayRules = S.PayRulesIO
export type PayRule = S.PayRuleIO
export type PayRulesPage = S.PayRulesPageOut
export type PayRuleRef = S.PayRuleRefOut
export type PayIn = S.PayIn
// HR's salary upload (ADR 0025).
export type SalaryUploadInfo = S.SalaryUploadInfoOut
export type SalaryUpload = S.SalaryUploadOut
export type SalaryUploadRow = S.SalaryUploadRowOut
export type SalaryFormat = 'csv' | 'xlsx' | 'parquet'
// Published signs (ADR 0019).
export type Signs = S.SignsOut
// Cost forwarding (ADR 0018).
export type ForwardingPage = S.ForwardingPageOut
export type Forwarding = S.ForwardingOut
export type ForwardingIn = S.ForwardingIn
export type AccountCheck = S.AccountCheckOut
export type NewMember = S.MemberIn
// Goals and initiatives (ADR 0042).
export type GoalBoard = S.GoalBoardOut
export type Goal = S.GoalOut
export type GoalInitiative = S.InitiativeOut
export type GoalUnit = S.GoalUnitOut
export type GoalInvestment = S.GoalInvestmentOut
export type GoalContribution = S.ContributionIO
export type GoalKeyResult = S.KeyResultIO
export type GoalCheckIn = S.CheckInOut
export type GoalTakenOver = S.TakenOverOut
export type GoalIn = S.GoalIn
export type InitiativeIn = S.InitiativeIn
export type GoalStatus = NonNullable<S.GoalOut['status']>
// Capex planning (ADR 0028).
export type Capex = S.CapexOut
export type CapexItem = S.ItemOut
export type CapexType = S.CapexTypeIO
export type CapexSettings = S.CapexSettingsIO
export type CapexStatus = S.ItemOut['status']
export type CapexNew = S.NewItemIn
export type CapexChange = S.ItemChangeIn
export type CapexOverview = S.CapexOverviewOut
export type CapexSums = S.SumsOut
export type CapexTakenOver = S.CapexTakenOverOut
// Line notes and item lists (ADR 0017).
export type NoteLine = S.NoteLineIn
export type LineNotes = S.LineNotesOut
export type Thread = S.ThreadOut
export type NoteEntry = S.NoteOut
export type Person = S.PersonOut
export type Notepad = S.NotepadOut
export type NotepadRow = S.GridRowIO
export type MyNotes = S.MyNotesOut
export type MyThread = S.MyThreadOut
export type NotesMarker = S.NotesMarkerOut
export type ItemList = S.ItemListOut
export type ListSummary = S.ListSummaryOut
export type ItemRow = S.ItemIO
export type Visibility = S.ListSummaryOut['visibility']
// Invariant checks (F-07).
export type CheckRun = S.CheckRunOut

/** The session is missing or has ended. */
export class UnauthorizedError extends Error {}

export class ConflictError extends Error {
  conflicts: Conflict[]

  constructor(conflicts: Conflict[]) {
    super(plural({ count: conflicts.length }, { one: '# cell was changed by someone else', other: '# cells were changed by someone else' }))
    this.conflicts = conflicts
  }
}

/** A refusal with its HTTP status, for pages that answer one status differently (409: confirm). */
export class HttpError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** No answer from the server: the connection failed before a response arrived. */
export class NetworkError extends Error {}

// Pauses before the retries of a read whose connection failed: a dropped connection or an
// expired TLS session usually works on the next attempt.
const RETRY_MS = [500, 1500]

/** `fetch` for every API request. A read (GET) whose connection fails is retried; a write is
 * not, since it may have reached the server. A failure that remains is a NetworkError with a
 * message for the user, instead of the browser's own wording ("Failed to fetch"). */
export async function fetchApi(url: string, init?: RequestInit): Promise<Response> {
  const method = init?.method ?? 'GET'
  // The server answers in the language the page shows, whatever the browser prefers.
  const headers = new Headers(init?.headers)
  headers.set('Accept-Language', i18n.locale || 'en')
  for (let attempt = 0; ; attempt++) {
    try {
      return await fetch(url, { ...init, headers })
    } catch (e) {
      // fetch rejects with a TypeError when the network fails; anything else (an abort) passes.
      if (!(e instanceof TypeError)) throw e
      if (method === 'GET' && attempt < RETRY_MS.length) {
        await new Promise((resolve) => window.setTimeout(resolve, RETRY_MS[attempt]))
        continue
      }
      console.warn(`${method} ${url}:`, e)
      throw new NetworkError(
        method === 'GET'
          ? t`The server can’t be reached. Check the connection and try again.`
          : t`The server can’t be reached, so this may not be saved. Reload once the connection is back.`,
      )
    }
  }
}

/** What an error says, to show it: its message, or the value itself when it is no Error. */
export function errorText(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

/** A 401 ends the session: the app shows the login again. Every request helper checks it first. */
export function checkSession(response: Response): void {
  if (response.status === 401) {
    window.dispatchEvent(new Event('planlayer:unauthorized'))
    throw new UnauthorizedError(t`not logged in`)
  }
}

/** What an error answer says: the server's message, each refused field of a validation error
 * (422, a list), or the status. */
export function detailOf(body: unknown, response: Response): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length) {
    return detail
      .map((d: { loc?: unknown[]; msg?: unknown }) => {
        const field = Array.isArray(d.loc) ? d.loc.filter((part) => part !== 'body').join('.') : ''
        return `${field ? `${field}: ` : ''}${typeof d.msg === 'string' ? d.msg : 'invalid'}`
      })
      .join('; ')
  }
  return `${response.status} ${response.statusText}`
}

async function json<T>(response: Response): Promise<T> {
  checkSession(response)
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => ({}))
    throw new HttpError(response.status, detailOf(body, response))
  }
  return response.json() as Promise<T>
}

/** Filename from a Content-Disposition header (RFC 6266 filename* or quoted filename). */
function attachmentName(header: string | null, fallback: string): string {
  if (!header) return fallback
  const star = /filename\*\s*=\s*UTF-8''([^;\s]+)/i.exec(header)
  if (star) {
    try {
      return decodeURIComponent(star[1])
    } catch {
      return fallback
    }
  }
  const plain = /filename\s*=\s*"([^"]+)"/i.exec(header)
  return plain ? plain[1] : fallback
}

/** Download an attachment through fetchApi so 401 ends the session and errors surface cleanly. */
export async function downloadFile(url: string, fallbackName: string): Promise<void> {
  const response = await fetchApi(url)
  checkSession(response)
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => ({}))
    throw new HttpError(response.status, detailOf(body, response))
  }
  const blob = await response.blob()
  const objectUrl = URL.createObjectURL(blob)
  try {
    const link = document.createElement('a')
    link.href = objectUrl
    link.download = attachmentName(response.headers.get('Content-Disposition'), fallbackName)
    link.click()
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
  }
}

/** A sheet save's answer: a 409 with the cells changed meanwhile is a ConflictError; any other
 * answer as ``json`` reads it. */
async function saved<T>(response: Response): Promise<T> {
  if (response.status === 409) {
    const body: unknown = await response
      .clone()
      .json()
      .catch(() => null)
    if (Array.isArray(body)) throw new ConflictError(body as Conflict[])
  }
  return json<T>(response)
}

async function loginJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => ({}))
    throw new Error(detailOf(body, response))
  }
  return response.json() as Promise<T>
}

const send = (method: string, url: string, body?: unknown) =>
  fetchApi(url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
const post = (url: string, body: unknown) => send('POST', url, body)
const r = (code: string) => `/api/responsibilities/${encodeURIComponent(code)}`

const v = (version: string) => `/api/versions/${encodeURIComponent(version)}`
const se = (version: string, entity: string) => `${v(version)}/sales/entities/${encodeURIComponent(entity)}`
const cc = (version: string, code: string) => `${v(version)}/cost-centers/${encodeURIComponent(code)}`
const cap = (version: string, code: string) => `${v(version)}/capacity/${encodeURIComponent(code)}`
const wf = (version: string, code: string) => `${v(version)}/workforce/${encodeURIComponent(code)}`
const fw = (version: string) => `${v(version)}/forwarding`
const cx = (round: string) => `/api/rounds/${encodeURIComponent(round)}/capex`
const gl = (round: string) => `/api/rounds/${encodeURIComponent(round)}/goals`

/** A line as query parameters: only the fields it has. */
function lineQuery(version: string, line: NoteLine): string {
  const params: Record<string, string> = { version, module: line.module }
  for (const key of ['cost_center', 'account', 'work_center', 'activity_type', 'investment'] as const) {
    const value = line[key]
    if (value !== null && value !== undefined && value !== '') params[key] = String(value)
  }
  return new URLSearchParams(params).toString()
}

export const api = {
  me: () => fetchApi('/api/me').then((res) => json<Me>(res)),
  setOwnNumberFormat: (own: S.NumberOverrideIO) => send('PUT', '/api/me/number-format', own).then((res) => json<Me>(res)),
  setOwnLanguage: (language: string | null) => send('PUT', '/api/me/language', { language }).then((res) => json<Me>(res)),
  // Logging in (ADR 0030): a refused login answers 401 with its reason, not "logged out".
  loginOptions: () => fetchApi('/api/auth/options').then((res) => loginJson<S.LoginOptions>(res)),
  demoUsers: () => fetchApi('/api/auth/demo-users').then((res) => loginJson<S.DemoUser[]>(res)),
  demoLogin: (login: string) => post('/api/auth/demo-login', { login }).then((res) => loginJson<Me>(res)),
  passwordLogin: (login: string, password: string) => post('/api/auth/login', { login, password }).then((res) => loginJson<Me>(res)),
  setup: (body: S.SetupIn) => post('/api/auth/setup', body).then((res) => loginJson<Me>(res)),
  connections: () => fetchApi('/api/settings/connections').then((res) => json<S.ConnectionOut[]>(res)),
  setupLater: (step: S.SetupStepOut['step'], later: boolean) =>
    send('PUT', `/api/setup/${step}/later`, { later }).then((res) => json<null>(res)),
  payKey: () => fetchApi('/api/settings/pay-key').then((res) => json<S.PayKeyOut>(res)),
  showPayKey: () => post('/api/settings/pay-key/show', {}).then((res) => json<S.PayKeyShownOut>(res)),
  confirmPayKey: (key: string) => post('/api/settings/pay-key/copy', { key }).then((res) => json<S.PayKeyOut>(res)),
  changePassword: (current: string, next: string) => send('PUT', '/api/me/password', { current, new: next }).then((res) => json<null>(res)),
  schedules: () => fetchApi('/api/settings/schedules').then((res) => json<S.SchedulesOut>(res)),
  setSchedule: (job: S.ScheduleOut['job'], body: S.ScheduleIn) =>
    send('PUT', `/api/settings/schedules/${job}`, body).then((res) => json<S.SchedulesOut>(res)),
  release: () => fetchApi('/api/settings/release').then((res) => json<S.ReleaseOut>(res)),
  sourceStatus: () => fetchApi('/api/source/status').then((res) => json<S.SourceStatusOut>(res)),
  sourceTables: () => fetchApi('/api/source/tables').then((res) => json<S.SourceTablesOut>(res)),
  loginSettings: () => fetchApi('/api/settings/login').then((res) => json<LoginPage>(res)),
  saveClientSecret: (secret: string | null) =>
    send('PUT', '/api/settings/login/client-secret', { secret }).then((res) => json<LoginPage>(res)),
  saveLoginSettings: (settings: LoginSettings) => send('PUT', '/api/settings/login', settings).then((res) => json<LoginPage>(res)),
  testLdap: (settings: LoginSettings, login: string, password: string) =>
    post('/api/settings/login/test-ldap', { settings, login, password }).then((res) => json<LoginTest>(res)),
  testOidc: (settings: LoginSettings) => post('/api/settings/login/test-oidc', { settings }).then((res) => json<S.OidcTestOut>(res)),
  oidcTestResult: (state: string) =>
    fetchApi(`/api/settings/login/test-oidc/${encodeURIComponent(state)}`).then((res) => json<LoginTest>(res)),
  logout: () => post('/api/auth/logout', {}).then((res) => json<null>(res)),
  users: () => fetchApi('/api/users').then((res) => json<User[]>(res)),
  loginEvents: (q?: { login?: string; outcome?: string; limit?: number }) => {
    const params = new URLSearchParams()
    if (q?.login) params.set('login', q.login)
    if (q?.outcome) params.set('outcome', q.outcome)
    if (q?.limit) params.set('limit', String(q.limit))
    const query = params.toString()
    return fetchApi(`/api/login-events${query ? `?${query}` : ''}`).then((res) => json<LoginLog>(res))
  },
  createUser: (user: S.UserIn) => post('/api/users', user).then((res) => json<null>(res)),
  setUserPassword: (login: string, password: string) =>
    send('PUT', `/api/users/${encodeURIComponent(login)}/password`, { password }).then((res) => json<null>(res)),
  changeUser: (login: string, change: S.UserChange) =>
    send('PATCH', `/api/users/${encodeURIComponent(login)}`, change).then((res) => json<null>(res)),
  responsibilities: () => fetchApi('/api/responsibilities').then((res) => json<Responsibilities>(res)),
  setOwner: (cc: string, login: string | null) => send('PUT', `${r(cc)}/owner`, { login }).then((res) => json<null>(res)),
  clearOwner: (cc: string) => send('DELETE', `${r(cc)}/owner`).then((res) => json<null>(res)),
  addDeputy: (code: string, login: string) => post(`${r(code)}/deputies`, { login }).then((res) => json<null>(res)),
  removeDeputy: (code: string, login: string) =>
    send('DELETE', `${r(code)}/deputies/${encodeURIComponent(login)}`).then((res) => json<null>(res)),
  addCapacityPlanner: (code: string, login: string) => post(`${r(code)}/capacity-planners`, { login }).then((res) => json<null>(res)),
  removeCapacityPlanner: (code: string, login: string) =>
    send('DELETE', `${r(code)}/capacity-planners/${encodeURIComponent(login)}`).then((res) => json<null>(res)),
  addApprover: (code: string, login: string) => post(`${r(code)}/approvers`, { login }).then((res) => json<null>(res)),
  removeApprover: (code: string, login: string) =>
    send('DELETE', `${r(code)}/approvers/${encodeURIComponent(login)}`).then((res) => json<null>(res)),
  datasets: () => fetchApi('/api/datasets').then((res) => json<DatasetInfo[]>(res)),
  saveMapping: (d: Dataset, m: Mapping) => send('PUT', `/api/datasets/${d}/mapping`, m).then((res) => json<null>(res)),
  deleteMapping: (d: Dataset) => send('DELETE', `/api/datasets/${d}/mapping`).then((res) => json<null>(res)),
  setPayFromSource: (on: boolean) => send('PUT', '/api/datasets/staff/pay-from-source', { on }).then((res) => json<null>(res)),
  preview: (d: Dataset, m: Mapping, mapped: boolean) =>
    post(`/api/datasets/${d}/preview`, { ...m, mapped }).then((res) => json<Preview>(res)),
  syncYears: () => fetchApi('/api/sync/years').then((res) => json<SyncYears>(res)),
  syncPlan: (entity: string | null, years: S.YearsIO | null) =>
    post('/api/sync/plan', { entity, years }).then((res) => json<SyncPlan>(res)),
  syncRun: (entity: string | null, confirm: string[], years: S.YearsIO | null) =>
    post('/api/sync/run', { entity, confirm, years }).then((res) => json<S.SyncRunOut>(res)),
  signs: () => fetchApi('/api/settings/signs').then((res) => json<Signs>(res)),
  setSigns: (convention: Signs['convention']) => send('PUT', '/api/settings/signs', { convention }).then((res) => json<Signs>(res)),
  setDefaultNumberFormat: (f: S.NumberFormatIO) => send('PUT', '/api/settings/number-format', f).then((res) => json<S.NumberFormatIO>(res)),
  setDefaultLanguage: (language: string) => send('PUT', '/api/settings/language', { language }).then((res) => json<S.LanguageIO>(res)),
  forwarding: (version: string) => fetchApi(fw(version)).then((res) => json<ForwardingPage>(res)),
  createForwarding: (version: string, f: ForwardingIn) => post(fw(version), f).then((res) => json<ForwardingPage>(res)),
  changeForwarding: (version: string, code: string, f: ForwardingIn) =>
    send('PUT', `${fw(version)}/${encodeURIComponent(code)}`, f).then((res) => json<ForwardingPage>(res)),
  forwardingAccount: (version: string, code: string, forwarding: string | null) =>
    fetchApi(`${fw(version)}/account?${new URLSearchParams({ code, ...(forwarding ? { forwarding } : {}) })}`).then((res) =>
      json<AccountCheck>(res),
    ),
  deleteForwarding: (version: string, code: string) =>
    send('DELETE', `${fw(version)}/${encodeURIComponent(code)}`).then((res) => json<ForwardingPage>(res)),
  capex: (round: string) => fetchApi(cx(round)).then((res) => json<Capex>(res)),
  capexChanges: (round: string, create: CapexNew[], update: CapexChange[]) =>
    post(`${cx(round)}/changes`, { create, update }).then((res) => json<Capex>(res)),
  capexDelete: (round: string, itemIds: number[]) => post(`${cx(round)}/delete`, { item_ids: itemIds }).then((res) => json<Capex>(res)),
  capexUndo: (round: string, batchId: string) => post(`${cx(round)}/undo`, { batch_id: batchId }).then((res) => json<Capex>(res)),
  capexMakeProject: (round: string, itemId: number) => post(`${cx(round)}/items/${itemId}/project`, {}).then((res) => json<Capex>(res)),
  capexMove: (round: string, itemId: number, projectId: number | null) =>
    send('PUT', `${cx(round)}/items/${itemId}/project`, { project_id: projectId }).then((res) => json<Capex>(res)),
  capexStatus: (round: string, itemIds: number[], status: CapexStatus, comment: string | null) =>
    post(`${cx(round)}/status`, { item_ids: itemIds, status, comment }).then((res) => json<Capex>(res)),
  capexCashOut: (round: string, itemId: number, periods: { period: string; amount: string }[]) =>
    send('PUT', `${cx(round)}/items/${itemId}/cash-out`, { periods }).then((res) => json<Capex>(res)),
  capexOverview: (round: string) => fetchApi(`${cx(round)}/overview`).then((res) => json<CapexOverview>(res)),
  goals: (round: string) => fetchApi(gl(round)).then((res) => json<GoalBoard>(res)),
  addGoal: (round: string, goal: GoalIn) => post(gl(round), goal).then((res) => json<GoalBoard>(res)),
  changeGoal: (round: string, goalId: number, goal: GoalIn) =>
    send('PUT', `${gl(round)}/${goalId}`, goal).then((res) => json<GoalBoard>(res)),
  takeOverGoal: (round: string, goalId: number, keep: boolean) =>
    post(`${gl(round)}/${goalId}/take-over`, { keep }).then((res) => json<GoalBoard>(res)),
  deleteGoal: (round: string, goalId: number) => send('DELETE', `${gl(round)}/${goalId}`).then((res) => json<GoalBoard>(res)),
  linkInvestments: (round: string, goalId: number, itemIds: number[]) =>
    send('PUT', `${gl(round)}/${goalId}/investments`, { item_ids: itemIds }).then((res) => json<GoalBoard>(res)),
  addInitiative: (round: string, initiative: InitiativeIn) =>
    post(`${gl(round)}/initiatives`, initiative).then((res) => json<GoalBoard>(res)),
  changeInitiative: (round: string, id: number, initiative: InitiativeIn) =>
    send('PUT', `${gl(round)}/initiatives/${id}`, initiative).then((res) => json<GoalBoard>(res)),
  deleteInitiative: (round: string, id: number) => send('DELETE', `${gl(round)}/initiatives/${id}`).then((res) => json<GoalBoard>(res)),
  setGoalsOn: (on: boolean) => send('PUT', '/api/settings/goals', { on }).then((res) => json<{ on: boolean }>(res)),
  capexTakenOver: (round: string) => fetchApi(`${cx(round)}/taken-over`).then((res) => json<CapexTakenOver>(res)),
  capexSettle: (round: string, itemId: number, decision: 'kept' | 'realized' | 'obsolete') =>
    post(`${cx(round)}/taken-over/${itemId}`, { decision }).then((res) => json<CapexTakenOver>(res)),
  capexTypes: () => fetchApi('/api/capex-types').then((res) => json<CapexType[]>(res)),
  saveCapexTypes: (types: CapexType[]) => send('PUT', '/api/capex-types', types).then((res) => json<CapexType[]>(res)),
  members: (d: MemberDataset) => fetchApi(`/api/members/${d}`).then((res) => json<MemberRow[]>(res)),
  addMember: (d: MemberDataset, m: NewMember) => post(`/api/members/${d}`, m).then((res) => json<null>(res)),
  changeMember: (d: MemberDataset, code: string, change: Record<string, string | null>) =>
    send('PATCH', `/api/members/${d}/${encodeURIComponent(code)}`, change).then((res) => json<null>(res)),
  resetMember: (d: MemberDataset, code: string) =>
    send('DELETE', `/api/members/${d}/${encodeURIComponent(code)}/override`).then((res) => json<null>(res)),
  deleteMember: (d: MemberDataset, code: string) =>
    send('DELETE', `/api/members/${d}/${encodeURIComponent(code)}`).then((res) => json<null>(res)),
  versions: () => fetchApi('/api/versions').then((r) => json<Version[]>(r)),
  /** Closing with cost centers not approved answers 409 until ``unapprovedOk``. */
  setRoundStatus: (version: string, status: RoundStatus, unapprovedOk = false) =>
    post(`${v(version)}/status`, { status, unapproved_ok: unapprovedOk }).then((r) => json<Version>(r)),
  capacityUnits: (version: string) => fetchApi(`${v(version)}/capacity`).then((r) => json<CapacityUnit[]>(r)),
  capacitySheet: (version: string, code: string) => fetchApi(cap(version, code)).then((r) => json<CapacitySheet>(r)),
  async capacityEdit(version: string, code: string, edits: HoursEdit[]): Promise<CapacitySheet> {
    const response = await post(`${cap(version, code)}/edits`, { edits })
    return saved<CapacitySheet>(response)
  },
  changeLine: (version: string, code: string, workCenter: string, activityType: string, change: S.LineChangeIn) =>
    send('PATCH', `${cap(version, code)}/lines/${encodeURIComponent(workCenter)}/${encodeURIComponent(activityType)}`, change).then((r) =>
      json<CapacitySheet>(r),
    ),
  async capacityUndo(version: string, code: string, batchId: string): Promise<CapacitySheet> {
    const response = await post(`${cap(version, code)}/undo`, { batch_id: batchId })
    return saved<CapacitySheet>(response)
  },
  addLine: (version: string, code: string, line: S.LineIn) => post(`${cap(version, code)}/lines`, line).then((r) => json<CapacitySheet>(r)),
  capacityStaff: (version: string, code: string) => fetchApi(`${cap(version, code)}/workforce`).then((r) => json<Staff>(r)),
  saveStaffDefaults: (version: string, code: string, body: S.StaffDefaultsIn) =>
    send('PUT', `${cap(version, code)}/workforce`, body).then((r) => json<Staff>(r)),
  saveStaffPosition: (version: string, code: string, positionId: number, body: S.StaffPositionIn) =>
    send('PUT', `${cap(version, code)}/workforce/positions/${positionId}`, body).then((r) => json<Staff>(r)),
  workforceSheet: (version: string, code: string) => fetchApi(wf(version, code)).then((r) => json<WorkforceSheet>(r)),
  async workforceEdit(version: string, code: string, edits: WorkforceEdit[]): Promise<WorkforceSheet> {
    const response = await post(`${wf(version, code)}/edits`, { edits })
    return saved<WorkforceSheet>(response)
  },
  async workforceUndo(version: string, code: string, batchId: string): Promise<WorkforceSheet> {
    const response = await post(`${wf(version, code)}/undo`, { batch_id: batchId })
    return saved<WorkforceSheet>(response)
  },
  addWorkforceLine: (version: string, code: string, line: S.WorkforceLineIn) =>
    post(`${wf(version, code)}/lines`, line).then((r) => json<WorkforceSheet>(r)),
  transferTargets: (version: string, code: string) =>
    fetchApi(`${wf(version, code)}/transfer-targets`).then((r) => json<TransferTarget[]>(r)),
  proposeTransfer: (version: string, code: string, positionId: number, t: TransferIn) =>
    post(`${wf(version, code)}/positions/${positionId}/transfer`, t).then((r) => json<WorkforceSheet>(r)),
  decideTransfer: (id: number, accept: boolean, reason?: string) =>
    post(`/api/transfers/${id}/decision`, { accept, reason: reason || null }).then((r) => json<null>(r)),
  cancelTransfer: (id: number) => post(`/api/transfers/${id}/cancel`, {}).then((r) => json<null>(r)),
  home: () => fetchApi('/api/home').then((r) => json<Home>(r)),
  addPosition: (version: string, code: string, p: PositionIn) =>
    post(`${wf(version, code)}/positions`, p).then((r) => json<WorkforceSheet>(r)),
  changePosition: (version: string, code: string, id: number, p: PositionIn) =>
    send('PUT', `${wf(version, code)}/positions/${id}`, p).then((r) => json<WorkforceSheet>(r)),
  deletePosition: (version: string, code: string, id: number) =>
    send('DELETE', `${wf(version, code)}/positions/${id}`).then((r) => json<WorkforceSheet>(r)),
  staffFromHr: (version: string, code: string) => post(`${wf(version, code)}/hr`, {}).then((r) => json<WorkforceSheet>(r)),
  workforceFromHr: (version: string) => post(`${v(version)}/workforce/hr`, {}).then((r) => json<S.HrTakenOut>(r)),
  payUnits: (version: string) => fetchApi(`${v(version)}/personnel`).then((r) => json<PayUnits>(r)),
  payRights: (version: string) => fetchApi(`${v(version)}/personnel/access`).then((r) => json<PayRights>(r)),
  setPayReaders: (version: string, code: string, readers: string[], ownerDecided = false) =>
    send('PUT', `${v(version)}/personnel/access/${encodeURIComponent(code)}`, { readers, owner_decided: ownerDecided }).then((r) =>
      json<PayRights>(r),
    ),
  releasePay: (version: string, released: boolean) =>
    send('PUT', `${v(version)}/personnel/access/release`, { released }).then((r) => json<PayRights>(r)),
  payPage: (version: string, code: string) => fetchApi(`${v(version)}/personnel/${encodeURIComponent(code)}`).then((r) => json<PayPage>(r)),
  savePay: (version: string, code: string, id: number, pay: S.PayIn) =>
    send('PUT', `${v(version)}/personnel/${encodeURIComponent(code)}/positions/${id}`, pay).then((r) => json<PayPage>(r)),
  previewPay: (version: string, code: string, id: number, pay: S.PayIn) =>
    post(`${v(version)}/personnel/${encodeURIComponent(code)}/positions/${id}/preview`, pay).then((r) => json<PayPosition>(r)),
  handOverPay: (version: string, code: string, handedOver: boolean) =>
    send('PUT', `${v(version)}/personnel/${encodeURIComponent(code)}/handover`, { handed_over: handedOver }).then((r) => json<PayPage>(r)),
  reviewPay: (version: string, code: string, confirmed: boolean) =>
    send('PUT', `${v(version)}/personnel/${encodeURIComponent(code)}/review`, { confirmed }).then((r) => json<PayPage>(r)),
  salaryUpload: (version: string) => fetchApi(`${v(version)}/personnel/salaries`).then((r) => json<SalaryUploadInfo>(r)),
  salaryTemplate: (version: string, format: SalaryFormat) => `${v(version)}/personnel/salaries/template.${format}`,
  uploadSalaries: (version: string, file: File, step: 'check' | 'apply') =>
    fetchApi(`${v(version)}/personnel/salaries/${step}?${new URLSearchParams({ filename: file.name })}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: file,
    }).then((r) => json<SalaryUpload>(r)),
  payRules: (version: string) => fetchApi(`${v(version)}/personnel/rules`).then((r) => json<PayRulesPage>(r)),
  savePayRules: (version: string, rules: PayRules) =>
    send('PUT', `${v(version)}/personnel/rules`, rules).then((r) => json<PayRulesPage>(r)),
  costCenters: (version: string) => fetchApi(`${v(version)}/cost-centers`).then((r) => json<PlanningUnit[]>(r)),
  setEnabled: (version: string, code: string, enabled: boolean) =>
    post(`${cc(version, code)}/enabled`, { enabled }).then((r) => json<null>(r)),
  grid: (version: string, code: string) => fetchApi(`${cc(version, code)}/grid`).then((r) => json<Grid>(r)),
  async edit(version: string, code: string, edits: Edit[]): Promise<Grid> {
    const response = await post(`${cc(version, code)}/edits`, { edits })
    return saved<Grid>(response)
  },
  /** Revert one of the user's change batches on the sheet (E-05); the result carries the undo's
   * own batch, which undoes the undo. */
  async undo(version: string, code: string, batchId: string): Promise<Grid> {
    const response = await post(`${cc(version, code)}/undo`, { batch_id: batchId })
    return saved<Grid>(response)
  },
  /** Accounts a planner may add to the cost center's sheet: those it plans. */
  accounts: (version: string, code: string) => fetchApi(`${cc(version, code)}/accounts`).then((r) => json<Account[]>(r)),
  addAccount: (version: string, code: string, account: string) =>
    post(`${cc(version, code)}/accounts`, { account_code: account }).then((r) => json<Grid>(r)),
  /** How one line spreads the year totals typed from now on; null: as the round is set up. */
  setSpread: (version: string, code: string, account: string, spread: LineSpread | null) =>
    send('PUT', `${cc(version, code)}/lines/${encodeURIComponent(account)}/spread`, { spread }).then((r) => json<Grid>(r)),
  profiles: () => fetchApi('/api/profiles').then((r) => json<ProfileRef[]>(r)),
  salesEntities: (version: string) => fetchApi(`${v(version)}/sales/entities`).then((r) => json<SalesUnit[]>(r)),
  salesGrid: (version: string, entity: string, figure?: SalesFigure | null) =>
    fetchApi(`${se(version, entity)}/grid${figure ? `?${new URLSearchParams({ figure })}` : ''}`).then((r) => json<SalesGrid>(r)),
  async salesEdit(version: string, entity: string, figure: SalesFigure, edits: SalesEdit[]): Promise<SalesGrid> {
    return saved<SalesGrid>(await post(`${se(version, entity)}/edits`, { figure, edits }))
  },
  async salesUndo(version: string, entity: string, figure: SalesFigure, batchId: string): Promise<SalesGrid> {
    return saved<SalesGrid>(await post(`${se(version, entity)}/undo`, { figure, batch_id: batchId }))
  },
  salesAddable: (version: string, entity: string) => fetchApi(`${se(version, entity)}/addable`).then((r) => json<SalesAddable>(r)),
  salesAddLine: (version: string, entity: string, figure: SalesFigure, outer: string, inner: string | null) =>
    post(`${se(version, entity)}/lines`, { outer_code: outer, inner_code: inner, figure }).then((r) => json<SalesGrid>(r)),
  salesRemoveLine: (version: string, entity: string, figure: SalesFigure, outer: string, inner: string | null) =>
    post(`${se(version, entity)}/lines/remove`, { outer_code: outer, inner_code: inner, figure }).then((r) => json<SalesGrid>(r)),
  salesProspect: (version: string, entity: string, figure: SalesFigure, name: string, other: string | null) =>
    post(`${se(version, entity)}/prospects`, { name, other_code: other, figure }).then((r) => json<SalesGrid>(r)),
  salesResponsibilities: () => fetchApi('/api/responsibilities/sales').then((r) => json<SalesResponsibility[]>(r)),
  addSalesResponsible: (entity: string, kind: 'planners' | 'approvers', login: string) =>
    post(`/api/responsibilities/sales/${encodeURIComponent(entity)}/${kind}`, { login }).then((r) => json<null>(r)),
  removeSalesResponsible: (entity: string, kind: 'planners' | 'approvers', login: string) =>
    send('DELETE', `/api/responsibilities/sales/${encodeURIComponent(entity)}/${kind}/${encodeURIComponent(login)}`).then((r) =>
      json<null>(r),
    ),
  salesStatus: (version: string) => fetchApi(`${v(version)}/sales/status`).then((r) => json<Overview>(r)),
  salesOverview: (version: string, q: { entity: string | null; figure: SalesFigure | null; by: SalesDimension | null }) =>
    fetchApi(
      `${v(version)}/sales/overview?${new URLSearchParams(Object.entries(q).filter((e): e is [string, string] => e[1] !== null))}`,
    ).then((r) => json<SalesOverview>(r)),
  salesAct: (version: string, request: SalesAction) => post(`${v(version)}/sales/workflow`, request).then((r) => json<string[]>(r)),
  act: (version: string, request: ActionRequest) => post(`${v(version)}/workflow`, request).then((r) => json<string[]>(r)),
  overview: (version: string) => fetchApi(`${v(version)}/overview`).then((r) => json<Overview>(r)),
  nodeOverview: (version: string, at: ReviewAt) =>
    fetchApi(`${v(version)}/review/overview?${reviewParams(at)}`).then((r) => json<NodeOverview>(r)),
  breakdown: (version: string, at: ReviewAt, what: Breakdown['what'], code: string) =>
    fetchApi(`${v(version)}/review/breakdown?${reviewParams(at, { what, code })}`).then((r) => json<Breakdown>(r)),
  deviations: (version: string, at: ReviewAt, q: DeviationQuery) =>
    fetchApi(deviationsUrl(version, at, q)).then((r) => json<Deviations>(r)),
  /** The round's change batches, newest first; filters left null are off. */
  changes: (
    version: string,
    f: { kind: string; sheet: string | null; actor: string | null; cost_center: string | null; cursor: string | null },
  ) => {
    const q = new URLSearchParams(Object.entries(f).filter((e): e is [string, string] => e[1] !== null))
    return fetchApi(`${v(version)}/changes?${q}`).then((r) => json<Changes>(r))
  },
  /** The round's status changes, newest first (controllers). */
  statusChanges: (version: string) => fetchApi(`${v(version)}/status-changes`).then((r) => json<StatusEvent[]>(r)),
  changeBatch: (version: string, batch: string, costCenter: string | null) =>
    fetchApi(
      `${v(version)}/changes/${encodeURIComponent(batch)}${costCenter ? `?cost_center=${encodeURIComponent(costCenter)}` : ''}`,
    ).then((r) => json<ChangeDetail>(r)),
  // Line notes (ADR 0017): written from a round, which they then belong to.
  lineNotes: (version: string, line: NoteLine) => fetchApi(`/api/notes/line?${lineQuery(version, line)}`).then((r) => json<LineNotes>(r)),
  startThread: (version: string, line: NoteLine, body: string, mentions: string[], assign: string | null) =>
    post('/api/notes/threads', { version, line, body, mentions, assign }).then((r) => json<LineNotes>(r)),
  reply: (version: string, thread: number, body: string, mentions: string[], assign: string | null) =>
    post(`/api/notes/threads/${thread}/replies`, { version, body, mentions, assign }).then((r) => json<null>(r)),
  resolveThread: (version: string, thread: number, resolved: boolean) =>
    post(`/api/notes/threads/${thread}/resolved`, { version, resolved }).then((r) => json<null>(r)),
  editNote: (version: string, note: number, body: string, mentions: string[]) =>
    send('PUT', `/api/notes/${note}`, { version, body, mentions }).then((r) => json<null>(r)),
  deleteNote: (note: number) => send('DELETE', `/api/notes/${note}`).then((r) => json<null>(r)),
  saveNotepad: (version: string, line: NoteLine, rows: NotepadRow[]) =>
    send('PUT', '/api/notes/notepad', { version, line, rows }).then((r) => json<LineNotes>(r)),
  people: (costCenter: string, module: NoteLine['module']) =>
    fetchApi(`/api/notes/people?${new URLSearchParams({ cost_center: costCenter, module })}`).then((r) => json<Person[]>(r)),
  myNotes: () => fetchApi('/api/notes/mine').then((r) => json<MyNotes>(r)),
  // Item lists (ADR 0017).
  /** Every list the user can see; with a round, whether each one's line is planned there. */
  itemLists: (round?: string) =>
    fetchApi(`/api/item-lists${round ? `?${new URLSearchParams({ round })}` : ''}`).then((r) => json<ListSummary[]>(r)),
  itemList: (id: number) => fetchApi(`/api/item-lists/${id}`).then((r) => json<ItemList>(r)),
  lineList: (costCenter: string, account: string) =>
    fetchApi(`/api/item-lists/line?${new URLSearchParams({ cost_center: costCenter, account })}`).then((r) => json<ItemList | null>(r)),
  createList: (costCenter: string, account: string, visibility: Visibility, items: ItemRow[]) =>
    post('/api/item-lists', { cost_center: costCenter, account, visibility, items }).then((r) => json<ItemList>(r)),
  saveList: (id: number, visibility: Visibility, items: ItemRow[]) =>
    send('PUT', `/api/item-lists/${id}`, { visibility, items }).then((r) => json<ItemList>(r)),
  deleteList: (id: number) => send('DELETE', `/api/item-lists/${id}`).then((r) => json<null>(r)),
  moveList: (id: number, costCenter: string, account: string) =>
    post(`/api/item-lists/${id}/move`, { cost_center: costCenter, account }).then((r) => json<ItemList>(r)),
  listOwners: (id: number) => fetchApi(`/api/item-lists/${id}/owners`).then((r) => json<{ login: string; name: string }[]>(r)),
  takeOverList: (id: number, login: string) => post(`/api/item-lists/${id}/owner`, { login }).then((r) => json<null>(r)),
  checks: () => fetchApi('/api/checks').then((r) => json<CheckRun | null>(r)),
  runChecks: () => post('/api/checks/run', {}).then((r) => json<CheckRun>(r)),
}

export const EVENT_LABEL: Record<StatusEvent['kind'], string> = {
  start: t`Started`,
  submit: t`Submitted`,
  recall: t`Recalled`,
  approve: t`Approved`,
  reject: t`Rejected`,
  reopen: t`Reopened`,
  other: t`Status changed`,
}

/** A status change's pill colour: the status it leads to; sent back, the overdue tone. */
export const EVENT_TONE: Record<StatusEvent['kind'], string> = {
  start: 'in_progress',
  submit: 'submitted',
  recall: 'neutral',
  approve: 'approved',
  reject: 'overdue-soft',
  reopen: 'overdue-soft',
  other: 'neutral',
}

/** A planning round's status. */
export const ROUND_STATUS: Record<Version['status'], string> = {
  setup: t`in setup`,
  open: t({ message: 'open', context: 'status' }),
  closed: t`closed`,
}

export const STATUS_LABEL: Record<Status, string> = {
  not_started: t`Not started`,
  in_progress: t`In progress`,
  submitted: t`Submitted`,
  approved: t`Approved`,
}

/** A status within a sentence: "DE1010 is submitted". */
export const STATUS_WORD: Record<Status, string> = {
  not_started: t({ message: 'not started', comment: 'status of a cost center, within a sentence: "{code} is not started"' }),
  in_progress: t({ message: 'in progress', comment: 'status of a cost center, within a sentence: "{code} is in progress"' }),
  submitted: t({ message: 'submitted', comment: 'status of a cost center, within a sentence: "{code} is submitted"' }),
  approved: t({ message: 'approved', comment: 'status of a cost center, within a sentence: "{code} is approved"' }),
}

/** How many cost centers or entities have a status: "3 approved", for a bar's legend. */
export function statusCount(status: Status, count: number): string {
  switch (status) {
    case 'not_started':
      return plural(count, { one: '# not started', other: '# not started' })
    case 'in_progress':
      return plural(count, { one: '# in progress', other: '# in progress' })
    case 'submitted':
      return plural(count, { one: '# submitted', other: '# submitted' })
    case 'approved':
      return plural(count, { one: '# approved', other: '# approved' })
  }
}

/** The review pages' query: node and reference, left out when not chosen, and any extras. */
export function reviewParams(at: ReviewAt, extra: Record<string, string> = {}): string {
  const p = new URLSearchParams(extra)
  if (at.node) p.set('node', at.node)
  if (at.reference !== null) p.set('reference', String(at.reference))
  return p.toString()
}

/** The Deviations list, as JSON or (`xlsx`) as the Excel workbook of the same lines. */
export function deviationsUrl(version: string, at: ReviewAt, q: DeviationQuery, xlsx = false): string {
  const extra = Object.fromEntries(Object.entries(q).filter(([, value]) => value !== ''))
  return `${v(version)}/review/deviations${xlsx ? '.xlsx' : ''}?${reviewParams(at, extra)}`
}

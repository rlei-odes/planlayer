import { plural, t } from '@lingui/core/macro'
import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { ROUND_STATUS } from './api'
import { api, fetchApi, type Me, type MyThread, type ReviewAt, type ReviewModule, type Version, errorText } from './api'
import { useLatest } from './latest'
import ModuleSwitch from './ModuleSwitch'
import LeaveDialog from './LeaveDialog'
import { hasUnsaved, leave, setLeaveAsker } from './unsaved'
import { setNumberFormat, type Scale } from './amounts'
import { ScaleContext } from './numberContext'
import HomePage, { type HomeTarget, type Sheet } from './HomePage'
import {
  CapacityIcon,
  CapexIcon,
  GoalsIcon,
  SalesIcon,
  ChecksIcon,
  ForwardingIcon,
  HomeIcon,
  CollapseIcon,
  ItemListIcon,
  LogoMark,
  LogoutIcon,
  MasterDataIcon,
  PersonnelIcon,
  PlanningIcon,
  PublishIcon,
  ResponsibilitiesIcon,
  SetupIcon,
  SettingsIcon,
  StatusIcon,
  LogIcon,
  OverviewIcon,
  DeviationsIcon,
  ThemeDarkIcon,
  ThemeLightIcon,
  ThemeSystemIcon,
  UsersIcon,
  WorkforceIcon,
} from './icons'
import LoginPage from './LoginPage'
import { initials } from './names'
import Select from './Select'
import { applyTheme, resolvedTheme, savedTheme, saveTheme, type ThemeChoice } from './theme'
import { NumberFormatMenu } from './NumberFormat'
import { LanguageMenu } from './Language'
import { follow } from './i18n'
import PasswordMenu from './PasswordMenu'
import UpdateNotice from './UpdateNotice'

// Each page is its own chunk, loaded when first opened: the first screen loads only the shell,
// the login and Home.
const CapacityPage = lazy(() => import('./CapacityPage'))
const CapexPage = lazy(() => import('./CapexPage'))
const GoalsPage = lazy(() => import('./GoalsPage'))
const SalesPage = lazy(() => import('./SalesPage'))
const ForwardingPage = lazy(() => import('./ForwardingPage'))
const ItemListsPage = lazy(() => import('./ItemListsPage'))
const ChecksPage = lazy(() => import('./ChecksPage'))
const MasterDataPage = lazy(() => import('./MasterDataPage'))
const PersonnelPage = lazy(() => import('./PersonnelPage'))
const PlanningPage = lazy(() => import('./PlanningPage'))
const PublishPage = lazy(() => import('./PublishPage'))
const ResponsibilitiesPage = lazy(() => import('./ResponsibilitiesPage'))
const SetupPage = lazy(() => import('./SetupPage'))
const StatusPage = lazy(() => import('./StatusPage'))
const OverviewPage = lazy(() => import('./OverviewPage'))
const SalesOverview = lazy(() => import('./SalesOverview'))
const DeviationsPage = lazy(() => import('./DeviationsPage'))
const ChangeLogPage = lazy(() => import('./ChangeLogPage'))
const SettingsPage = lazy(() => import('./SettingsPage'))
const UsersPage = lazy(() => import('./UsersPage'))
const WorkforcePage = lazy(() => import('./WorkforcePage'))

// The app shell (E-13): a sidebar grouped by role, a top bar with the current round and the user.
// One current round applies to every page that works on a round.

type Health = { status: 'ok' | 'unavailable'; version: string; schema_revision: string | null }
export type Page =
  | 'home'
  | 'capacity'
  | 'workforce'
  | 'personnel'
  | 'planning'
  | 'capex'
  | 'goals'
  | 'sales'
  | 'overview'
  | 'deviations'
  | 'status'
  | 'log'
  | 'lists'
  | 'setup'
  | 'forwarding'
  | 'publish'
  | 'masterdata'
  | 'responsibilities'
  | 'users'
  | 'settings'
  | 'checks'

const NAV: Record<Page, { label: string; icon: () => ReactNode }> = {
  home: { label: t`Home`, icon: HomeIcon },
  capacity: { label: t`Capacity`, icon: CapacityIcon },
  workforce: { label: t`Workforce`, icon: WorkforceIcon },
  personnel: { label: t`Personnel costs`, icon: PersonnelIcon },
  planning: { label: t`Cost center`, icon: PlanningIcon },
  capex: { label: t`Investments`, icon: CapexIcon },
  goals: { label: t`Goals`, icon: GoalsIcon },
  sales: { label: t`Sales`, icon: SalesIcon },
  overview: { label: t`Overview`, icon: OverviewIcon },
  deviations: { label: t`Deviations`, icon: DeviationsIcon },
  status: { label: t`Status`, icon: StatusIcon },
  log: { label: t`Log`, icon: LogIcon },
  lists: { label: t`My item lists`, icon: ItemListIcon },
  setup: { label: t`Setup`, icon: SetupIcon },
  forwarding: { label: t`Forwarding`, icon: ForwardingIcon },
  publish: { label: t`Publish`, icon: PublishIcon },
  masterdata: { label: t`Master data`, icon: MasterDataIcon },
  responsibilities: { label: t`Responsibilities`, icon: ResponsibilitiesIcon },
  users: { label: t`Users`, icon: UsersIcon },
  settings: { label: t`Settings`, icon: SettingsIcon },
  checks: { label: t`Checks`, icon: ChecksIcon },
}
const THEME_TITLE: Record<ThemeChoice, string> = {
  system: t`Theme as the system`,
  light: t`Light theme`,
  dark: t`Dark theme`,
}
/** The theme button's tooltip: the theme now, and what a click changes it to. */
function themeHint(theme: ThemeChoice): string {
  if (theme === 'light') return t`Light theme · click for dark`
  if (theme === 'dark') return t`Dark theme · click for the system’s`
  return resolvedTheme('system') === 'dark'
    ? t`Theme as the system (dark now) · click for light`
    : t`Theme as the system (light now) · click for light`
}
const ROUND_PAGES: Page[] = [
  'capacity',
  'workforce',
  'personnel',
  'planning',
  'capex',
  'goals',
  'sales',
  'overview',
  'deviations',
  'status',
  'log',
  'lists',
  'setup',
  'forwarding',
  'publish',
]

function groupsFor(me: Me): { label: string; pages: Page[] }[] {
  // The round's cycle (ADR 0037): plan, review, release; then the round's own setup.
  const round: Page[] = me.is_controller ? ['setup', 'forwarding', 'responsibilities'] : []
  const release: Page[] = me.is_controller ? ['publish'] : []
  const admin: Page[] = []
  if (me.is_controller || me.is_admin) admin.push('masterdata')
  if (me.is_admin) admin.push('users', 'settings')
  // The data's checks (F-07): admins, and controllers who fix what they find.
  if (me.is_controller || me.is_admin) admin.push('checks')
  // Planning and status need cost centers to read: a role, ownership, a deputy grant, a capacity
  // planner grant or an approver assignment. The admin role alone gives none (ADR 0009). Capacity
  // and workforce come first, the usual order of work (ADR 0013, ADR 0020).
  const reads = me.is_controller || me.is_viewer || me.reads_cost_centers
  const plan: Page[] = reads ? ['capacity', 'workforce', 'planning', 'capex', 'lists'] : []
  // Personnel costs (ADR 0022): pay for HR and owners as the source names them, the rules for HR
  // and controllers. After Workforce: costs follow the positions.
  if (me.reads_pay || me.is_hr || me.is_controller) plan.splice(Math.max(plan.indexOf('workforce') + 1, 0), 0, 'personnel')
  // Sales (ADR 0043): an entity's sales to read, for sales planners whether or not they read a
  // cost center. After the cost center sheets.
  if (me.is_controller || me.is_viewer || me.reads_sales) plan.splice(reads ? plan.indexOf('capex') + 1 : 0, 0, 'sales')
  // The round's change log: controllers, after Status.
  // Sales planners and approvers who read no cost center review their entities' sales there.
  // Goals (ADR 0042), when turned on: everyone reads them. After Investments and Sales.
  if (me.goals) plan.splice(plan.includes('lists') ? plan.indexOf('lists') : plan.length, 0, 'goals')
  const review: Page[] = reads ? ['overview', 'deviations', 'status'] : me.reads_sales ? ['overview', 'status'] : []
  if (me.is_controller) review.push('log')
  // Home comes first for everyone: what waits for the user and what they plan (ADR 0021).
  const groups: { label: string; pages: Page[] }[] = [
    { label: '', pages: ['home'] },
    { label: t({ message: 'Plan', context: 'menu heading', comment: 'the pages where one plans' }), pages: plan },
    { label: t({ message: 'Review', context: 'menu heading', comment: 'the pages to check the plan' }), pages: review },
    { label: t({ message: 'Release', context: 'menu heading', comment: 'publishing the plan, no software version' }), pages: release },
    { label: t`Round`, pages: round },
    { label: t`Admin`, pages: admin },
  ]
  return groups.filter((g) => g.pages.length > 0)
}

function pageOfHash(): Page {
  const hash = window.location.hash.slice(1)
  return hash && hash !== 'notes' ? (hash as Page) : 'home' // #notes: the page Home replaced
}

// Per-browser conveniences; storage may be unavailable (private mode), which only loses the memory.
function remembered(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}
function remember(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
    // not remembered; nothing else depends on it
  }
}

export default function App() {
  const [health, setHealth] = useState<Health | null>(null)
  const [me, setMe] = useState<Me | null | undefined>(undefined) // undefined: not known yet
  const [versions, setVersions] = useState<Version[]>([])
  const [version, setVersion] = useState('')
  const [page, setPage] = useState<Page>(pageOfHash)
  // The tab a page opens on when a link elsewhere sends the user to it (Home's tasks and setup
  // steps, a hint); any other way there opens its first tab.
  const [pageTab, setPageTab] = useState<string | null>(null)
  // The page shown, as the hash listener needs it: set by go() before the hash changes.
  const shown = useRef<Page>(page)
  // A move away from a page with unsaved changes waits here for the user's answer (unsaved.ts).
  const [leaving, setLeaving] = useState<(() => void) | null>(null)
  useEffect(() => {
    setLeaveAsker((action) => setLeaving(() => action))
    return () => setLeaveAsker(null)
  }, [])
  // The browser's back and forward buttons move between pages through the hash; with unsaved
  // changes, the address goes back to the page shown until the user decides.
  useEffect(() => {
    const follow = () => {
      const next = pageOfHash()
      if (next === shown.current) return
      if (!hasUnsaved()) {
        shown.current = next
        setPage(next)
        return
      }
      window.history.replaceState(null, '', `#${shown.current}`)
      setLeaving(() => () => {
        shown.current = next
        setPage(next)
        setPageTab(null)
        window.history.replaceState(null, '', `#${next}`)
      })
    }
    window.addEventListener('hashchange', follow)
    return () => window.removeEventListener('hashchange', follow)
  }, [])
  // A planning sheet wider than the usual content width (more comparison columns) widens the
  // content area, top bar included, so the grid never needs a horizontal scrollbar to fit.
  const [sheetWidth, setSheetWidth] = useState<number | null>(null)
  // Collapsed by default on narrow screens, so the grid and the setup preview keep their width.
  const [collapsed, setCollapsed] = useState(() => {
    const stored = remembered('planlayer.sidebar')
    return stored ? stored === 'collapsed' : window.innerWidth < 1360
  })
  const [error, setError] = useState<string | null>(null)
  // The colour theme: the user's choice in this browser, or the system's (theme.ts).
  const [theme, setTheme] = useState<ThemeChoice>(savedTheme)
  useEffect(() => applyTheme(theme), [theme])
  // The cost center shown on the capacity and planning pages: switching pages keeps it.
  const [costCenter, setCostCenter] = useState(() => remembered('planlayer.costCenter') ?? '')
  // A line to scroll to (from Deviations) or whose notes to open (from Home), and open tasks.
  const [focus, setFocus] = useState<{ account?: string; key?: string; investment?: number; thread: number | null } | null>(null)
  const [tasks, setTasks] = useState(0)
  // The node and reference the review pages share (ADR 0037); a reference is one of the round's
  // columns, so another round starts from its first.
  const [review, setReview] = useState<ReviewAt & { round: string }>({ round: '', node: null, reference: null })
  const reviewAt = useMemo<ReviewAt>(
    () => ({ node: review.node, reference: review.round === version ? review.reference : null }),
    [review, version],
  )
  const setReviewAt = useCallback((at: ReviewAt) => setReview({ ...at, round: version }), [version])
  // The module Status and Overview show (ADR 0043): sales when the round plans them and the
  // user reads an entity's; the user's choice when they read cost centers too.
  const [chosenModule, setChosenModule] = useState<ReviewModule>('cost_center')
  const [salesShown, setSalesShown] = useState<{ round: string; on: boolean }>({ round: '', on: false })
  const [salesCheck, setSalesCheck] = useState(0)
  const latestSales = useLatest()
  const readsSales = me ? me.is_controller || me.is_viewer || me.reads_sales : false
  useEffect(() => {
    if (!version || !readsSales) return
    latestSales(api.salesEntities(version)).then(
      (units) => setSalesShown({ round: version, on: units.length > 0 }),
      () => setSalesShown({ round: version, on: false }),
    )
  }, [version, readsSales, salesCheck, latestSales])
  // The sales sheet the Overview opens.
  const [salesEntity, setSalesEntity] = useState<string | null>(null)

  const checkHealth = useCallback(() => {
    fetchApi('/api/health')
      .then((r) => r.json() as Promise<Health>)
      .then(setHealth, () => setHealth({ status: 'unavailable', version: '', schema_revision: null }))
  }, [])
  useEffect(checkHealth, [checkHealth])

  useEffect(() => {
    if (health?.status !== 'ok') return
    // In another language than the page's, the page loads anew and asks again.
    api.me().then(
      (user) => {
        if (!follow(user.language)) setMe(user)
      },
      () => setMe(null),
    )
    const ended = () => setMe(null)
    window.addEventListener('planlayer:unauthorized', ended)
    return () => window.removeEventListener('planlayer:unauthorized', ended)
  }, [health])

  const loadVersions = useCallback((select?: string) => {
    api.versions().then(
      (vs) => {
        setVersions(vs)
        setSalesCheck((n) => n + 1)
        setVersion((current) => {
          const wanted = select ?? (current || remembered('planlayer.round'))
          return vs.some((v) => v.code === wanted) ? wanted! : (vs[0]?.code ?? '')
        })
      },
      (e: unknown) => setError(errorText(e)),
    )
  }, [])

  useEffect(() => {
    if (me) loadVersions()
  }, [me, loadVersions])

  useEffect(() => {
    if (version) remember('planlayer.round', version)
  }, [version])

  useEffect(() => {
    if (costCenter) remember('planlayer.costCenter', costCenter)
  }, [costCenter])

  function go(next: Page) {
    shown.current = next
    setPage(next)
    setPageTab(null)
    window.location.hash = next
  }

  /** From Home: a scheduled job that stopped or failed, where it is dealt with. */
  /** A page on one of its tabs. */
  function openTab(next: Page, tab: string | null) {
    go(next)
    setPageTab(tab)
  }

  /** From Home: a scheduled job that stopped or failed, where it is dealt with. */
  function openJob(job: 'sync' | 'backup' | 'check') {
    if (job === 'check') return go('checks')
    openTab(job === 'sync' ? 'masterdata' : 'settings', job === 'sync' ? 'sync' : 'schedules')
  }

  // The badge counts open tasks for the user (note tasks, transfers to accept); refreshed when
  // they move between pages. Home reports it itself, from what it loads and after a decision.
  useEffect(() => {
    if (me && page !== 'home')
      api.home().then(
        (h) => setTasks(h.tasks),
        () => setTasks(0),
      )
  }, [me, page])

  /** From Home: a cost center's sheet in a round. */
  function openSheet(round: string, cc: string, sheet: Sheet) {
    setVersion(round)
    setCostCenter(cc)
    go(sheet)
  }

  /** From Home: an entity's sales sheet, or Status for sales (ADR 0043). */
  function openSales(round: string, entity: string) {
    setVersion(round)
    setSalesEntity(entity)
    go('sales')
  }

  function openSalesStatus(round: string) {
    leave(() => {
      setChosenModule('sales')
      setVersion(round)
      go('status')
    })
  }

  function openRoundPage(round: string, target: HomeTarget, tab?: string) {
    leave(() => {
      if (target === 'status') setChosenModule('cost_center')
      setVersion(round)
      go(target)
      if (tab) setPageTab(tab)
    })
  }

  /** Open a thread from Home: its round, its sheet, its cost center, then its line's notes; an
   * investment's in the investments list. */
  function openThread(t: MyThread) {
    setVersion(t.round_code)
    if (t.module === 'capex') {
      setFocus({ investment: Number(t.line_code), thread: t.thread_id })
      go('capex')
      return
    }
    setCostCenter(t.cost_center_code)
    setFocus(
      t.module === 'capacity'
        ? { key: t.line_code.replace(' / ', '|'), thread: t.thread_id }
        : { account: t.line_code, thread: t.thread_id },
    )
    go(t.module === 'capacity' ? 'capacity' : 'planning')
  }

  /** The theme toggle: as the system, then light, then dark, then the system again. */
  function nextTheme() {
    const next: ThemeChoice = theme === 'system' ? 'light' : theme === 'light' ? 'dark' : 'system'
    saveTheme(next)
    setTheme(next)
  }

  function toggleSidebar() {
    setCollapsed((c) => {
      remember('planlayer.sidebar', c ? 'expanded' : 'collapsed')
      return !c
    })
  }

  /** Every login starts on Home, whatever page the address still names (an OpenID Connect login
   * comes back to / and lands there anyway). */
  function login(user: Me) {
    go('home')
    if (!follow(user.language)) setMe(user)
  }

  async function logout() {
    await api.logout().catch(() => undefined)
    setMe(null)
  }

  if (health?.status === 'unavailable') {
    return (
      <div className="center">
        <div className="login-card">
          <div className="sb-brand">
            <LogoMark />
            <span>Planlayer</span>
          </div>
          <h1>{t`The server isn’t reachable`}</h1>
          <p>{t`The app couldn’t reach its server or the server couldn’t reach its database. Try again in a moment.`}</p>
          <button type="button" className="su-btn primary" onClick={checkHealth}>
            {t`Try again`}
          </button>
        </div>
      </div>
    )
  }
  if (me === null) return <LoginPage onLogin={login} />
  if (!me || !health) return null
  // Before the pages render: every amount follows the user's number format (amounts.ts).
  setNumberFormat(me.number_format)
  const scale = {
    scale: me.number_format.scale,
    setScale: (next: Scale) =>
      api.setOwnNumberFormat({ ...me.number_own, scale: next }).then(setMe, (e: unknown) => setError(errorText(e))),
  }

  const groups = groupsFor(me)
  const readsCostCenters = me.is_controller || me.is_viewer || me.reads_cost_centers
  const salesHere = readsSales && salesShown.round === version && salesShown.on
  const reviewModule: ReviewModule = !readsCostCenters ? 'sales' : salesHere ? chosenModule : 'cost_center'
  const moduleSwitch = readsCostCenters && salesHere ? <ModuleSwitch value={reviewModule} onChange={setChosenModule} /> : null
  const pages = groups.flatMap((g) => g.pages)
  const current: Page | undefined = pages.includes(page) ? page : pages[0]
  const round = versions.find((v) => v.code === version)
  const roles = [me.is_admin && t`Admin`, me.is_controller && t`Controller`, me.is_viewer && t`Viewer`, me.is_hr && t`HR`].filter(Boolean)
  const roleText = roles.join(', ')
  const contact = me.email ?? me.login
  const subtitle = roleText && roleText !== me.display_name ? roleText : contact !== me.display_name ? contact : ''
  // Item lists live outside rounds: the round only says which lines it plans.
  const needsRound = !!current && ROUND_PAGES.includes(current) && current !== 'setup' && current !== 'lists'

  return (
    <div className={`sh${collapsed ? ' collapsed' : ''}`}>
      <aside className="sb" aria-label={t`Navigation`}>
        <div className="sb-brand">
          <LogoMark />
          <span>Planlayer</span>
        </div>
        <nav>
          {groups.map((g) => (
            <div key={g.label} className="sb-group">
              {g.label && <div className="sb-label">{g.label}</div>}
              {g.pages.map((p) => {
                const { label, icon: PageIcon } = NAV[p]
                return (
                  <button
                    type="button"
                    key={p}
                    className="sb-item"
                    aria-current={current === p ? 'page' : undefined}
                    title={collapsed ? label : undefined}
                    onClick={() => leave(() => go(p))}
                  >
                    <PageIcon />
                    <span>{label}</span>
                    {p === 'home' && tasks > 0 && (
                      <b className="sb-badge" title={plural(tasks, { one: '# open task for you', other: '# open tasks for you' })}>
                        {tasks}
                      </b>
                    )}
                  </button>
                )
              })}
            </div>
          ))}
        </nav>
        <div className="sb-foot">
          <span
            className="sb-health"
            title={t`Planlayer ${{ version: health.version }}, schema ${{ schema_revision: health.schema_revision ?? '–' }}`}
          >
            <i />
            <span>
              <span>v{health.version}</span>
              <span>{t`schema ${{ schema_revision: health.schema_revision ?? '–' }}`}</span>
            </span>
          </span>
          <button
            type="button"
            className="su-icon"
            onClick={toggleSidebar}
            aria-label={collapsed ? t`Expand sidebar` : t`Collapse sidebar`}
            title={collapsed ? t`Expand sidebar` : t`Collapse sidebar`}
          >
            <CollapseIcon collapsed={collapsed} />
          </button>
        </div>
      </aside>

      <div
        className="sh-main"
        style={sheetWidth ? ({ '--content-max': `max(var(--content-base), ${sheetWidth + 48}px)` } as CSSProperties) : undefined}
      >
        <header className="tb">
          <div className="tb-in">
            {!!current && ROUND_PAGES.includes(current) && versions.length > 0 && (
              <div className="tb-round">
                <span>{t`Round`}</span>
                <Select
                  variant="pill"
                  label={t`Round`}
                  value={version}
                  onChange={(v) => leave(() => setVersion(v))}
                  options={versions.map((v) => ({
                    value: v.code,
                    label: v.name,
                    hint: `${ROUND_STATUS[v.status]} · ${t`FY ${{ year: v.fiscal_year }}`}`,
                    dot: v.status,
                  }))}
                />
              </div>
            )}
            <div className="tb-user">
              <LanguageMenu me={me} onMe={setMe} onError={setError} />
              <NumberFormatMenu me={me} onMe={setMe} />
              <button
                type="button"
                className="su-icon tb-theme"
                onClick={nextTheme}
                aria-label={THEME_TITLE[theme]}
                title={themeHint(theme)}
              >
                {theme === 'system' ? <ThemeSystemIcon /> : theme === 'light' ? <ThemeLightIcon /> : <ThemeDarkIcon />}
              </button>
              <span className="tb-avatar" aria-hidden="true">
                {initials(me.display_name)}
              </span>
              <span className="tb-who">
                <strong>{me.display_name}</strong>
                {subtitle && <span>{subtitle}</span>}
              </span>
              {me.local_password && <PasswordMenu />}
              <button
                type="button"
                className="su-icon"
                onClick={() => leave(() => void logout())}
                aria-label={t`Log out`}
                title={t`Log out`}
              >
                <LogoutIcon />
              </button>
            </div>
          </div>
        </header>

        {/* A new number format redraws every page; the scale alone only the sheet that shows it. */}
        <ScaleContext value={scale}>
          <main className="page" key={`${me.number_format.separators}/${me.number_format.decimals}/${me.number_format.units}`}>
            <Suspense fallback={null}>
              {error && <div className="su-note error">{error}</div>}
              {!current && (
                <div className="su-card empty-state">
                  <h3>{t`Nothing to show yet`}</h3>
                  <p className="su-hint">{t`You have no role and no cost centers. Ask your controller or admin.`}</p>
                </div>
              )}
              {needsRound && versions.length === 0 && (
                <div className="su-card empty-state">
                  <h3>{t`No planning round yet`}</h3>
                  <p className="su-hint">
                    {me.is_controller
                      ? t`Create the first round under Setup: it decides what is planned and in what form.`
                      : t`The controller creates the round; it appears here once it exists.`}
                  </p>
                  {me.is_controller && (
                    <button type="button" className="su-btn primary" onClick={() => go('setup')}>
                      {t`Go to Setup`}
                    </button>
                  )}
                </div>
              )}
              {version && current === 'capacity' && (
                <CapacityPage
                  key={`${me.login}/${version}`}
                  version={version}
                  unit={costCenter}
                  onUnit={setCostCenter}
                  controller={me.is_controller}
                  onWidth={setSheetWidth}
                  focus={focus?.key && focus.thread !== null ? { key: focus.key, thread: focus.thread } : null}
                  onFocused={() => setFocus(null)}
                />
              )}
              {version && current === 'workforce' && (
                <WorkforcePage
                  key={`${me.login}/${version}`}
                  version={version}
                  unit={costCenter}
                  onUnit={setCostCenter}
                  onWidth={setSheetWidth}
                />
              )}
              {version && current === 'personnel' && (
                <PersonnelPage key={`${me.login}/${version}`} version={version} unit={costCenter} onUnit={setCostCenter} me={me} />
              )}
              {version && current === 'planning' && (
                <PlanningPage
                  key={`${me.login}/${version}`}
                  version={version}
                  unit={costCenter}
                  onUnit={setCostCenter}
                  onWidth={setSheetWidth}
                  focus={focus?.account ? { account: focus.account, thread: focus.thread } : null}
                  onFocused={() => setFocus(null)}
                />
              )}
              {version && current === 'sales' && (
                <SalesPage key={`${me.login}/${version}`} version={version} entity={salesEntity} onWidth={setSheetWidth} />
              )}
              {version && current === 'capex' && (
                <CapexPage
                  key={`${me.login}/${version}/${pageTab ?? ''}`}
                  version={version}
                  me={me}
                  initial={pageTab}
                  focus={focus?.investment && focus.thread !== null ? { investment: focus.investment, thread: focus.thread } : null}
                  onFocused={() => setFocus(null)}
                />
              )}
              {version && current === 'goals' && <GoalsPage key={`${me.login}/${version}`} version={version} />}
              {version && current === 'overview' && reviewModule === 'sales' && (
                <SalesOverview
                  key={`${me.login}/${version}`}
                  version={version}
                  moduleSwitch={moduleSwitch}
                  onOpenSheet={(entity) => {
                    setSalesEntity(entity)
                    go('sales')
                  }}
                />
              )}
              {version && current === 'overview' && reviewModule === 'cost_center' && (
                <OverviewPage
                  key={`${me.login}/${version}`}
                  version={version}
                  at={reviewAt}
                  onAt={setReviewAt}
                  moduleSwitch={moduleSwitch}
                  onOpenSheet={(cc) => openSheet(version, cc, 'planning')}
                />
              )}
              {version && current === 'deviations' && (
                <DeviationsPage
                  key={`${me.login}/${version}`}
                  version={version}
                  at={reviewAt}
                  onAt={setReviewAt}
                  onOpenSheet={(cc, account) => {
                    setFocus(account ? { account, thread: null } : null)
                    openSheet(version, cc, 'planning')
                  }}
                />
              )}
              {version && current === 'status' && (
                <StatusPage
                  key={`${me.login}/${version}/${reviewModule}`}
                  version={version}
                  me={me}
                  module={reviewModule}
                  moduleSwitch={moduleSwitch}
                  onRoundChanged={loadVersions}
                />
              )}
              {version && current === 'log' && me.is_controller && (
                <ChangeLogPage key={`${me.login}/${version}`} version={version} round={round} />
              )}
              {current === 'home' && (
                <HomePage
                  me={me}
                  rounds={versions}
                  onRoundsChanged={loadVersions}
                  onOpenThread={openThread}
                  onOpenSheet={openSheet}
                  onGo={openRoundPage}
                  onOpenSales={openSales}
                  onOpenSalesStatus={openSalesStatus}
                  onOpenJob={openJob}
                  onOpenTab={openTab}
                  onChanged={setTasks}
                />
              )}
              {current === 'lists' && <ItemListsPage version={version || null} round={round} />}
              {current === 'setup' && (
                <SetupPage key={version} rounds={versions} code={version} onRoundsChanged={loadVersions} onGo={openRoundPage} />
              )}
              {version && current === 'forwarding' && <ForwardingPage key={version} version={version} />}
              {round && current === 'publish' && <PublishPage key={round.code} round={round} />}
              {current === 'masterdata' && <MasterDataPage key={pageTab ?? ''} me={me} initial={pageTab} />}
              {current === 'responsibilities' && (
                <ResponsibilitiesPage rounds={versions} onGo={openRoundPage} onRoundsChanged={loadVersions} />
              )}
              {current === 'users' && <UsersPage />}
              {current === 'checks' && <ChecksPage />}
              {current === 'settings' && (
                <SettingsPage
                  key={pageTab ?? ''}
                  initial={pageTab}
                  goals={me.goals ?? false}
                  onGoals={(on) => setMe((m) => (m ? { ...m, goals: on } : m))}
                />
              )}
            </Suspense>
          </main>
        </ScaleContext>
      </div>
      {me.is_admin && <UpdateNotice />}
      {leaving && (
        <LeaveDialog
          onStay={() => setLeaving(null)}
          onLeave={() => {
            setLeaving(null)
            leaving()
          }}
        />
      )}
    </div>
  )
}

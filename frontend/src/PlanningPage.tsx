import { plural, t } from '@lingui/core/macro'
import { RevoGrid } from '@revolist/react-datagrid'
import { useUndo } from './undo'
import UndoButtons from './UndoButtons'
import type { HyperFunc, VNode } from '@revolist/revogrid'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useUnsaved } from './unsaved'
import { useLatest } from './latest'
import { display, format, numberFormat, parse, sum, toCents } from './amounts'
import { useScale } from './numberContext'
import { SheetScale } from './NumberFormat'
import {
  api,
  ConflictError,
  STATUS_LABEL,
  type Account,
  type Edit,
  type Grid,
  type ItemList,
  type LineSpread,
  type PlanningUnit,
  type ProfileRef,
  type Row,
  errorText,
} from './api'
import ItemListEditor from './ItemListEditor'
import { enterPastReadonly, trimPastes } from './gridKeys'
import { headerWithMarks, listMark, noteMark, profileBars, type H } from './lineMarks'
import { shortLabel, useShortBadges } from './badges'
import NotesPanel from './NotesPanel'
import PageHeader from './PageHeader'
import Select, { type Option } from './Select'
import { comparisonTitle, isClosed, monthProp, monthsOf, periodColumns, quarterProp, quarterly, span, type Layout } from './periods'
import { SUM_LINES, TOTAL_LABEL } from './totals'
import { pickUnit } from './units'
import { useSaveQueue } from './saveQueue'
import { DATE_LOCALE } from './locale'

// The planning sheet of one cost center (T-25, ADR 0007, ADR 0010), in the look of the setup
// page's preview: typed-in cells look like inputs, months calculated from the year total are
// tinted, months of full-year-only lines are hatched, comparisons are muted, and every line carries
// its entry form (⚠ when its spread fell back to even). The server decides what is editable.
// Clicking a line's badge chooses how that line spreads its year totals (ADR 0007).
// A round planned by quarter shows Q1–Q4 instead of months; a forecast's closed months show
// actuals, read only, and its year column is actuals to date plus the forecast (ADR 0015).

const COL_ACCOUNT = 'account'
const COL_FY = 'fy'
const comparisonProp = (i: number) => `c${i}`

type GridRow = Record<string, string>
// The total lines pinned at the bottom of the sheet (ADR 0037): their own viewport, read only.
const PINNED = 'rowPinEnd'
type CellAt = { rowIndex: number; type?: string }
type Message = { kind: 'error' | 'info' | 'ok'; text: string }

function editable(row: Row | undefined, prop: string, layout: Layout): boolean {
  if (!row || row.kind !== 'account') return false
  if (prop === COL_FY) return row.total_editable
  return monthsOf(prop) !== null && row.months_editable && !isClosed(prop, layout)
}

/** The class that gives a cell its look; one per kind of cell. */
function cellKind(row: Row | undefined, prop: string, locked: boolean, layout: Layout): string {
  if (!row) return ''
  if (row.kind === 'group') return isClosed(prop, layout) ? 'pl-group pl-act' : 'pl-group'
  // A credit (capacity, forwarding) is green across the line, as on the capacity sheet.
  if (row.credit && !/^c\d+$/.test(prop) && !isClosed(prop, layout)) return 'pl-credit'
  if (/^c\d+$/.test(prop)) return 'pl-cmp'
  if (prop === COL_FY) return editable(row, prop, layout) ? 'pl-edit pl-total' : 'pl-plain pl-total'
  if (monthsOf(prop) === null) return ''
  if (isClosed(prop, layout)) return 'pl-act'
  if (!row.months_visible) return 'pl-hidden'
  if (editable(row, prop, layout)) return 'pl-edit'
  return locked ? 'pl-plain' : 'pl-calc'
}

const METHOD_TEXT = { full: t`all that is left on its source`, fixed: t`a fixed amount`, rate: t`a rate per unit` } as const

/** What a forwarded line is: the forwarding, and who is on the other side (ADR 0018). */
function forwardedText(f: NonNullable<Row['forwarded']>): string {
  const other =
    f.side === 'charge'
      ? t`charged by ${{ source_code: f.source_code }} ${{ source_name: f.source_name }}`
      : plural(
          { receivers: f.receivers },
          { one: 'passed on to # cost center, shown negative', other: 'passed on to # cost centers, shown negative' },
        )
  return t`Cost forwarding ${{ code: f.code }} ${{ name: f.name }} (${{ method: METHOD_TEXT[f.method] }}): ${other}. Set by the controller; read only.`
}

/** A year-only line's months aren't shown, so how it spreads isn't chosen on the sheet. */
function spreadChoosable(row: Row): boolean {
  return row.kind === 'account' && row.entry_form !== 'annual' && row.total_editable
}

/** How the line is entered, then what a year total typed there does: "Monthly · actuals". A
 * line whose reference has no values spreads evenly, and the badge says so (with ⚠). */
function badgeLabel(row: Row, quarters: boolean): string {
  if (row.not_planned) return t`Not planned`
  if (row.capacity) return t`From capacity`
  if (row.personnel) return t`Personnel costs`
  if (row.forwarded)
    return row.forwarded.side === 'credit'
      ? t({ message: 'Passed on', comment: 'badge: costs forwarded to other cost centers' })
      : t({ message: 'Charged', comment: 'badge: costs forwarded from another cost center' })
  if (!row.entry_form) return ''
  if (row.entry_form === 'annual') return t`Year only`
  const entry = row.entry_form === 'monthly' ? (quarters ? t`Quarterly` : t`Monthly`) : t`Year`
  return `${entry} · ${spreadWord(row)}`
}

function spreadWord(row: Row): string {
  if (row.fallback) return t`even`
  switch (row.spread) {
    case 'profile':
      return t`season`
    case 'reference':
      return row.reference_version ?? t`actuals`
    default:
      return t`even`
  }
}

const RETURNED_AT = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
function spreadText(row: Row): string {
  switch (row.spread) {
    case 'even':
      return t`spread evenly over the months`
    case 'profile':
      return row.basis ? t`spread by the profile ${{ name: row.basis }}` : t`spread by a profile`
    case 'reference':
      return row.fallback
        ? row.reference_version
          ? t`spread evenly, as ${{ name: row.basis ?? row.reference_version }} has no values for this line`
          : t`spread evenly, as there are no prior-year actuals for this line`
        : row.basis
          ? t`spread like ${{ name: row.basis }}`
          : t`spread like last year’s actuals`
    default:
      return ''
  }
}

function basisText(row: Row): string {
  if (row.not_planned === 'round') return t`Not planned in this round. Shown for its comparison values, which count in the totals.`
  if (row.not_planned === 'set')
    return t`Not among this cost center’s accounts in this round. Shown for its comparison values, which count in the totals.`
  if (row.capacity) return t`Credited by capacity planning: planned hours × rate of the work centers. Change it on the Capacity page.`
  if (row.personnel)
    return t`Written by personnel costs from the positions’ pay and the round’s rules. HR and the cost center’s owner change it on the Personnel costs page.`
  if (row.forwarded) return forwardedText(row.forwarded)
  const text =
    row.entry_form === 'monthly'
      ? `${t`Months are entered.`} ${t`Year total`}: ${spreadText(row)}.`
      : row.entry_form === 'annual'
        ? t`Only the year total is entered; it is stored as 12 equal months.`
        : `${t`Year total`}: ${spreadText(row)}.`
  const chosen = row.chosen_spread ? ` ${t`Chosen for this cost center.`}` : ''
  return text + chosen + (spreadChoosable(row) ? ` ${t`Click to change.`}` : '')
}

const DEFAULT_SPREAD = 'default'

function spreadKey(s: LineSpread | null): string {
  if (!s) return DEFAULT_SPREAD
  return s.basis === 'profile' ? `profile:${s.profile_code ?? ''}` : s.basis
}

function spreadOf(key: string): LineSpread | null {
  if (key === DEFAULT_SPREAD) return null
  if (key.startsWith('profile:')) return { basis: 'profile', profile_code: key.slice('profile:'.length) }
  return { basis: key === 'even' ? 'even' : 'reference', profile_code: null }
}

function spreadOptions(profiles: ProfileRef[]): Option[] {
  return [
    { value: DEFAULT_SPREAD, label: t`As the round is set up`, hint: t`entry form` },
    { value: 'even', label: t`Evenly` },
    { value: 'reference', label: t`Like last year’s actuals` },
    ...profiles.map((p) => ({ value: `profile:${p.code}`, label: p.name, hint: t`profile` })),
  ]
}

// Room for a vertical scrollbar inside the grid: classic scrollbars take ~15 px, overlay ones none.
const SCROLLBAR = 18

// The columns' titles.
const HEAD = {
  account: t`Account`,
  forecast: t`Forecast`,
  plan: t({ message: 'Plan', comment: 'noun: the column of planned values, followed by the year' }),
}

/** The year column's tooltip in a forecast: which months are booked, which are planned. */
function yearTitle(periods: string[], closed: number): string | undefined {
  if (closed === 0 || periods.length !== 12) return undefined
  return t`Actuals ${{ closed_months: span(periods, 0, closed - 1) }} + forecast ${{ open_months: span(periods, closed, 11) }}. A year total entered here is the full year: the open months take what the actuals leave.`
}

export default function PlanningPage({
  version,
  unit: chosen,
  onUnit,
  onWidth,
  focus,
  onFocused,
}: {
  version: string
  /** The cost center chosen last, here or on the capacity page. */
  unit: string
  onUnit: (code: string) => void
  /** Reports the sheet's width, so the app widens its content area for wide sheets. */
  onWidth: (px: number | null) => void
  /** A line to scroll to (from Deviations) or whose notes to open once loaded (from Home). */
  focus?: { account: string; thread: number | null } | null
  onFocused?: () => void
}) {
  const { scale } = useScale()
  const gridEl = useRef<HTMLRevoGridElement | null>(null)
  const bindGrid = useCallback((el: HTMLRevoGridElement | null) => {
    gridEl.current = el
    enterPastReadonly(el)
  }, [])
  const [units, setUnits] = useState<PlanningUnit[] | null>(null)
  const unit = units ? pickUnit(units, chosen) : ''
  const [loaded, setGrid] = useState<Grid | null>(null)
  // Only the selected cost center's: another's stays out of view while the next one loads.
  const grid = loaded?.cost_center_code === unit && loaded.version_code === version ? loaded : null
  const latest = useLatest()
  const latestAccounts = useLatest() // the addable accounts: only the cost center's chosen last
  const [accounts, setAccounts] = useState<Account[]>([])
  const [message, setMessage] = useState<Message | null>(null)
  const [shortBadges, toggleBadges] = useShortBadges()
  const [profiles, setProfiles] = useState<ProfileRef[]>([])
  // The open spread menu: the line and the badge it opens at.
  const [spreadMenu, setSpreadMenu] = useState<{ code: string; anchor: DOMRect } | null>(null)
  // The line whose notes are open beside the sheet, and the line whose item list is open (ADR 0017).
  const [notesFor, setNotesFor] = useState<{ code: string; thread: number | null } | null>(null)
  const [listFor, setListFor] = useState<{ cc: string; code: string; list: ItemList | null } | null>(null)
  // They belong to a line of the cost center shown: another cost center closes them.
  const [overlaysOf, setOverlaysOf] = useState(unit)
  if (overlaysOf !== unit) {
    setOverlaysOf(unit)
    setSpreadMenu(null)
    setNotesFor(null)
    setListFor(null)
  }

  const showError = useCallback((e: unknown) => setMessage({ kind: 'error', text: errorText(e) }), [])

  const loadUnits = useCallback(() => {
    api.costCenters(version).then(setUnits, showError)
  }, [version, showError])

  useEffect(() => {
    loadUnits()
    api.profiles().then(setProfiles, showError)
  }, [version, loadUnits, showError])

  // What can be added depends on the cost center's account set (ADR 0014).
  useEffect(() => {
    if (unit) latestAccounts(api.accounts(version, unit)).then(setAccounts, showError)
  }, [version, unit, showError, latestAccounts])

  // The cost center shown here is the one the capacity page shows next, where it is productive.
  useEffect(() => {
    if (unit && unit !== chosen) onUnit(unit)
  }, [chosen, unit, onUnit])

  const load = useCallback(() => {
    if (!unit) return
    latest(api.grid(version, unit)).then(setGrid, showError)
  }, [version, unit, showError, latest])
  const saves = useSaveQueue(grid, setGrid, showError)
  const saving = saves.saving
  // Leaving or switching while cell saves are still on their way asks first.
  useUnsaved(saves.saving)

  useEffect(load, [load])

  const locked = grid?.lock_reason != null
  const undo = useUndo({
    sheet: grid,
    run: saves.run,
    blocked: saves.saving || locked,
    undo: (current, batch) => api.undo(current.version_code, current.cost_center_code, batch),
    reload: (current) => api.grid(current.version_code, current.cost_center_code),
    onStep: () => setMessage(null),
    onConflict: (text) => setMessage({ kind: 'info', text }),
  })
  const quarters = grid?.grain === 'quarter'
  const closed = grid?.closed_months ?? 0
  const layout = useMemo<Layout>(() => ({ quarters, closed }), [quarters, closed])
  const forecast = grid?.version_kind === 'forecast'

  const columns = useMemo(() => {
    const periods = grid?.periods ?? []
    const nComp = grid?.comparisons.length ?? 0
    const cellProperties =
      (prop: string) =>
      ({ rowIndex, type }: CellAt) => {
        if (type === PINNED) {
          const line = grid?.totals?.[rowIndex]?.line
          const classes = [prop === COL_ACCOUNT ? 'pl-acc' : 'pl-num', 'pl-tot']
          if (/^c\d+$/.test(prop)) classes.push('pl-cmp')
          else if (isClosed(prop, layout)) classes.push('pl-act')
          if (line && SUM_LINES.has(line)) classes.push('pl-tot-sum')
          if (rowIndex === 0) classes.push('pl-tot-first')
          if (prop === comparisonProp(nComp - 1)) classes.push('pl-cmp-last')
          return { class: classes.join(' ') }
        }
        const row = grid?.rows[rowIndex]
        const classes = [prop === COL_ACCOUNT ? 'pl-acc' : 'pl-num', cellKind(row, prop, locked, layout)]
        if (prop === comparisonProp(nComp - 1)) classes.push('pl-cmp-last')
        return { class: classes.join(' ') }
      }
    // Cells hold the exact amount, which the editor opens with and a copy takes; they show it
    // in the user's scale and cents.
    const shown = numberFormat()
    const exact = scale === 'full' && shown.decimals
    const column = (prop: string, name: string, size: number, headerClass = '', title?: string) => ({
      prop,
      name,
      size,
      columnProperties: () => ({ class: `pl-head ${headerClass}${title ? ' pl-head-noted' : ''}`, title }),
      readonly: ({ rowIndex, type }: CellAt) => type === PINNED || !editable(grid?.rows[rowIndex], prop, layout),
      cellProperties: cellProperties(prop),
      ...(exact
        ? {}
        : { cellTemplate: (_h: unknown, { value }: { value?: unknown }) => display(parse(String(value ?? '')) ?? null, shown) }),
    })
    const periodCols = periodColumns(periods, layout).map((c) =>
      column(c.prop, c.label, layout.quarters ? 112 : 92, c.closed ? 'pl-head-act' : ''),
    )

    return [
      {
        ...column(COL_ACCOUNT, HEAD.account, 390, 'pl-head-acc'),
        pin: 'colPinStart' as const,
        columnTemplate: (h: HyperFunc<VNode>) => headerWithMarks(h as unknown as H, HEAD.account, true, shortBadges),
        cellTemplate: (h: HyperFunc<VNode>, { rowIndex, type }: CellAt) => {
          if (type !== PINNED) return accountCell(h as unknown as H, grid?.rows[rowIndex], profiles, layout.quarters, shortBadges)
          const line = grid?.totals?.[rowIndex]?.line
          return line ? h('span', { class: 'pl-acc-name' }, TOTAL_LABEL[line]) : ''
        },
      },
      ...(grid?.comparisons ?? []).map((c, i) =>
        column(comparisonProp(i), c.label, c.kind === 'projection' ? 132 : 112, 'pl-head-cmp', comparisonTitle(c)),
      ),
      column(
        COL_FY,
        `${forecast ? HEAD.forecast : HEAD.plan} ${grid?.fiscal_year ?? ''}`,
        124,
        'pl-head-plan',
        yearTitle(periods, layout.closed),
      ),
      ...periodCols,
    ]
  }, [grid, locked, profiles, layout, forecast, scale, shortBadges])

  // The page is as wide as its columns (plus the sheet's border), so nothing stretches past them.
  const sheetWidth = columns.reduce((n, c) => n + c.size, 0) + 2 + SCROLLBAR
  const hasGrid = grid !== null
  useEffect(() => {
    onWidth(hasGrid ? sheetWidth : null)
    return () => onWidth(null)
  }, [hasGrid, sheetWidth, onWidth])

  const source = useMemo<GridRow[]>(
    () =>
      (grid?.rows ?? []).map((row) =>
        sheetRow(
          row.name,
          row.comparisons,
          row.plan.map((c) => c.value),
          (m) => row.months_visible || m < closed,
          quarters,
        ),
      ),
    [grid, quarters, closed],
  )
  const totalRows = useMemo<GridRow[]>(
    () => (grid?.totals ?? []).map((x) => sheetRow(TOTAL_LABEL[x.line], x.comparisons, x.plan, () => true, quarters)),
    [grid, quarters],
  )

  async function save(changes: { rowIndex: number; prop: string; raw: unknown }[]) {
    if (!grid) return
    // The lines as shown when the user typed; their row versions are taken when the save runs.
    const typed: (Omit<Edit, 'expected'> & { row: Row })[] = []
    const refused: string[] = []
    for (const { rowIndex, prop, raw } of changes) {
      const row: Row | undefined = grid.rows[rowIndex]
      if (!row || !editable(row, prop, layout)) continue
      const value = parse(String(raw ?? ''))
      if (value === undefined) {
        refused.push(t`${{ code: row.code }}: “${{ entry: String(raw) }}” is not a number`)
        continue
      }
      const n = prop === COL_FY ? null : Number(prop.slice(1))
      typed.push({ row, account_code: row.code, month: prop.startsWith('m') ? n : null, quarter: prop.startsWith('q') ? n : null, value })
    }
    setMessage(refused.length ? { kind: 'error', text: refused.slice(0, 3).join(' · ') } : null)
    if (typed.length === 0) return
    await saves.run(grid, async (current, shown) => {
      const edits: Edit[] = typed.map(({ row, ...edit }) => {
        const now = current.rows.find((r) => r.kind === row.kind && r.code === row.code) ?? row
        return { ...edit, expected: now.plan.map((c) => c.row_version) }
      })
      try {
        const updated = await api.edit(current.version_code, current.cost_center_code, edits)
        if (shown()) {
          undo.done(updated.batch_id)
          if (updated.status !== current.status) loadUnits()
        }
        return updated
      } catch (e) {
        if (!(e instanceof ConflictError)) throw e
        if (!shown()) throw new Error(t`${{ cost_center_code: current.cost_center_code }}: ${{ error: e.message }}; nothing was saved.`)
        setMessage({ kind: 'info', text: t`${{ error: e.message }}; the latest values are shown, nothing was saved.` })
        return api.grid(current.version_code, current.cost_center_code)
      }
    })
  }

  async function submit() {
    if (!grid) return
    try {
      await saves.idle() // the cell saves still queued go first
      await api.act(version, { action: 'submit', cost_centers: [grid.cost_center_code] })
      setMessage({ kind: 'ok', text: t`${{ cost_center_code: grid.cost_center_code }} submitted for approval.` })
      load()
      loadUnits()
    } catch (e) {
      showError(e)
    }
  }

  async function recall() {
    if (!grid) return
    try {
      await saves.idle() // the cell saves still queued go first
      await api.act(version, { action: 'recall', cost_centers: [grid.cost_center_code] })
      setMessage({ kind: 'ok', text: t`${{ cost_center_code: grid.cost_center_code }} is back with you: change it and submit again.` })
      load()
      loadUnits()
    } catch (e) {
      showError(e)
    }
  }

  /** A change of the sheet other than its cells, in turn with the cell saves: its answer is
   * drawn (then ``done`` runs) only while its cost center is shown. */
  function changeSheet(task: (current: Grid) => Promise<Grid>, done?: (updated: Grid) => void) {
    if (!grid) return
    void saves.run(grid, async (current, shown) => {
      const updated = await task(current)
      if (shown()) done?.(updated)
      return updated
    })
  }

  function chooseSpread(code: string, key: string) {
    const chosen = spreadOf(key)
    changeSheet(
      (current) => api.setSpread(version, current.cost_center_code, code, chosen),
      (updated) => {
        const row = updated.rows.find((r) => r.kind === 'account' && r.code === code)
        setMessage({
          kind: 'ok',
          text: `${code} · ${t`Year total`}: ${row ? spreadText(row) : t`spread as chosen`}. ${t`Months already planned keep their values.`}`,
        })
      },
    )
  }

  /** Pressing a line's badge opens its spread menu; its notes or list marker, the line's notes or
   * item list (all rendered by the grid). Handled on mouse down, before the grid sees the press:
   * the grid would select the cell and redraw it, replacing the marker under the pointer so that
   * no click ever reaches it. */
  function onSheetPress(e: React.MouseEvent) {
    if (e.button !== 0) return
    const target = e.target as HTMLElement
    if (target.closest('[data-notes], [data-list], [data-spread], [data-badges]')) e.preventDefault()
    if (target.closest('[data-badges]')) {
      e.stopPropagation()
      toggleBadges()
      return
    }
    const notes = target.closest<HTMLElement>('[data-notes]')
    if (notes?.dataset.notes) {
      e.stopPropagation()
      setNotesFor({ code: notes.dataset.notes, thread: null })
      onFocused?.()
      return
    }
    const list = target.closest<HTMLElement>('[data-list]')
    if (list?.dataset.list && grid) {
      e.stopPropagation()
      const code = list.dataset.list
      const cc = grid.cost_center_code
      api.lineList(cc, code).then((found) => setListFor({ cc, code, list: found }), showError)
      return
    }
    const badge = target.closest<HTMLElement>('[data-spread]')
    if (!badge?.dataset.spread) return
    e.stopPropagation()
    setSpreadMenu({ code: badge.dataset.spread, anchor: badge.getBoundingClientRect() })
  }

  /** Write a total from the gridnote or an item list as the line's year value, as if typed into
   * the year column: spread by the line's badge, audited and undoable. */
  async function insertYear(code: string, total: string) {
    if (!grid) return
    const rowIndex = grid.rows.findIndex((r) => r.kind === 'account' && r.code === code)
    const row = grid.rows[rowIndex]
    if (!row || !editable(row, COL_FY, layout)) throw new Error(t`${code}’s year value can’t be changed here`)
    await save([{ rowIndex, prop: COL_FY, raw: total }])
  }

  function addAccount(code: string) {
    changeSheet(
      (current) => api.addAccount(version, current.cost_center_code, code),
      () => setMessage(null),
    )
  }

  // Scroll the grid to a line opened from Deviations or Home once its sheet is loaded.
  const focusAccount = focus?.account ?? null
  const focusHasThread = focus?.thread != null
  useEffect(() => {
    if (!focusAccount || !grid || grid.cost_center_code !== unit) return
    const idx = grid.rows.findIndex((r) => r.kind === 'account' && r.code === focusAccount)
    if (idx < 0) return
    const timer = window.setTimeout(() => {
      const el = gridEl.current
      if (!el) return
      void el.scrollToRow(Math.max(0, idx - 2))
      void el.setCellsFocus({ x: 0, y: idx }, { x: 0, y: idx })
      if (!focusHasThread) onFocused?.()
    }, 60)
    return () => window.clearTimeout(timer)
  }, [focusAccount, focusHasThread, grid, unit, onFocused])

  if (units === null) return message ? <div className="su-note error">{message.text}</div> : null
  if (units.length === 0) {
    return (
      <div className="su-card empty-state">
        <h3>{t`No cost centers to plan`}</h3>
        <p className="su-hint">{t`None of this round’s cost centers is yours to plan or read.`}</p>
      </div>
    )
  }

  const current = units.find((u) => u.code === unit)
  // The notes shown beside the sheet: those opened here, or the line Home opened it for.
  const notesOpen =
    notesFor ?? (focus && focus.thread !== null && grid?.cost_center_code === unit ? { code: focus.account, thread: focus.thread } : null)
  const onSheet = new Set(grid?.rows.map((r) => r.code))
  const open = grid !== null && !locked
  const accountRows = grid?.rows.filter((r) => r.kind === 'account').length ?? 0
  const addable = accounts.filter((a) => !onSheet.has(a.code))
  const addAccountSelect = (
    <Select
      variant="action"
      label={t`Add an account to this sheet`}
      display={t`Add account`}
      value=""
      icon={<span className="pl-plus">+</span>}
      options={addable.map((a) => ({ value: a.code, label: `${a.code} ${a.name}` }))}
      onChange={(code) => addAccount(code)}
      disabled={addable.length === 0}
    />
  )

  return (
    <div className="su pl" style={grid ? { maxWidth: sheetWidth } : undefined}>
      <PageHeader
        eyebrow={[t`Cost center`, grid?.version_name].filter(Boolean).join(' · ')}
        title={
          <Select
            variant="title"
            label={t`Cost center`}
            value={unit}
            onChange={(code) => {
              onUnit(code)
              setMessage(null)
              undo.reset()
            }}
            searchable
            options={units.map((u) => ({
              value: u.code,
              label: `${u.code} ${u.name}`,
              hint: STATUS_LABEL[u.status] + (u.can_write ? '' : ` · ${t`read only`}`),
              dot: u.status,
            }))}
          />
        }
        sub={
          <>
            {current?.owner ? t`Owner ${{ name: current.owner }}` : t`No owner`}
            {grid && ` · ${t`fiscal year ${{ fiscal_year: grid.fiscal_year }}`}`}
            {grid && forecast && closed > 0 && ` · ${t`forecast ${{ months: `${closed}+${12 - closed}` }}`}`}
            {grid && quarters && ` · ${t`by quarter`}`}
            {saving && <span className="pg-saving"> · {t`Saving…`}</span>}
          </>
        }
        actions={
          <>
            {grid && accountRows > 0 && <SheetScale />}
            {grid && <span className={`su-pill ${grid.status}`}>{STATUS_LABEL[grid.status]}</span>}
            {grid?.deadline && <span className="su-pill neutral">{t`Due ${{ date: grid.deadline }}`}</span>}
            {open && accountRows > 0 && <UndoButtons undo={undo} saving={saving} />}
            {open && accountRows > 0 && addAccountSelect}
            {open && (
              <button type="button" className="su-btn primary" onClick={() => void submit()}>
                {t`Submit for approval`}
              </button>
            )}
            {grid?.can_recall && (
              <button
                type="button"
                className="su-btn"
                title={t`Take the submission back while it isn't approved`}
                onClick={() => void recall()}
              >
                {t({ message: 'Recall', comment: 'takes one’s submission back' })}
              </button>
            )}
          </>
        }
      />

      {grid?.returned && (
        <div className="su-note warn pl-note">
          <strong>
            {grid.returned.how === 'rejected' ? t`Rejected by ${{ name: grid.returned.by }}` : t`Reopened by ${{ name: grid.returned.by }}`}
          </strong>
          {', '}
          {RETURNED_AT.format(new Date(grid.returned.at))}: “{grid.returned.comment}”
        </div>
      )}
      {grid?.lock_reason && (
        <div className="su-note pl-note">
          <strong>{t`Read only:`}</strong> {grid.lock_reason}.
        </div>
      )}
      {message && <div className={`su-note ${message.kind} pl-note`}>{message.text}</div>}

      {grid && accountRows === 0 ? (
        <div className="su-card empty-state">
          <h3>{t`No accounts on this sheet yet`}</h3>
          <p className="su-hint">
            {t`A sheet shows the accounts with actuals or plan values for this cost center.`}{' '}
            {open ? t`Add the accounts you want to plan.` : t`There is nothing to plan here.`}
          </p>
          {open && addAccountSelect}
        </div>
      ) : (
        grid && (
          <div className="pl-sheet" ref={trimPastes} onMouseDownCapture={onSheetPress}>
            <RevoGrid
              className="pl-revo"
              columns={columns}
              source={source}
              pinnedBottomSource={totalRows}
              range
              resize
              applyOnClose
              theme="default"
              rowSize={32}
              hideAttribution
              // One copied value pasted over a selection fills every selected cell, as in Excel.
              useClipboard={{ rangeFill: true }}
              ref={bindGrid}
              onBeforeedit={(e) => {
                e.preventDefault()
                if (e.detail.type === PINNED) return
                void save([{ rowIndex: e.detail.rowIndex, prop: String(e.detail.prop), raw: e.detail.val }])
              }}
              onBeforerangeedit={(e) => {
                // Paste and fill-drag arrive as one block: saved together, all or nothing.
                e.preventDefault()
                if (e.detail.type === PINNED) return
                const changes = Object.entries(e.detail.data).flatMap(([rowIndex, values]) =>
                  Object.entries(values as GridRow).map(([prop, raw]) => ({ rowIndex: Number(rowIndex), prop, raw })),
                )
                void save(changes)
              }}
            />
            <div className="pl-foot">
              <span className="pv-key">
                <i className="k-edit" /> {t`entered`}
              </span>
              {closed > 0 && (
                <span className="pv-key">
                  <i className="k-act" /> {t`actuals (closed months)`}
                </span>
              )}
              <span className="pv-key">
                <i className="k-calc" /> {t`calculated from the year total`}
              </span>
              <span className="pv-key">
                <i className="k-hidden" /> {t`months not shown`}
              </span>
              <span className="pv-key">
                <i className="k-cmp" /> {t`comparison`}
              </span>
              {open && (
                <span className="pl-help">
                  {t`Type in a cell and press Enter.`}{' '}
                  {closed > 0
                    ? t`A year total in “Forecast” is the full year: the open months take what the actuals leave, spread as the line’s badge says.`
                    : quarters
                      ? t`A year total in “Plan” or a quarter spreads as the line’s badge says.`
                      : t`A year total in “Plan” spreads as the line’s badge says.`}{' '}
                  {t`Click the badge to change it. Paste from Excel works; Ctrl+Z undoes. Empty is not 0.`}
                </span>
              )}
            </div>
          </div>
        )
      )}
      {notesOpen && grid && (
        <NotesPanel
          key={`${grid.cost_center_code}/${notesOpen.code}`}
          version={version}
          line={{ module: 'cost_center', cost_center: grid.cost_center_code, account: notesOpen.code }}
          title={`${notesOpen.code} ${grid.rows.find((r) => r.kind === 'account' && r.code === notesOpen.code)?.name ?? ''}`}
          canInsert={editable(
            grid.rows.find((r) => r.kind === 'account' && r.code === notesOpen.code),
            COL_FY,
            layout,
          )}
          focusThread={notesOpen.thread}
          onInsertTotal={(total) => insertYear(notesOpen.code, total)}
          onChanged={load}
          onClose={() => {
            setNotesFor(null)
            onFocused?.()
          }}
        />
      )}
      {/* An answer for the cost center left meanwhile isn't shown under the next one. */}
      {listFor && grid && listFor.cc === grid.cost_center_code && (
        <ItemListEditor
          list={listFor.list}
          costCenter={grid.cost_center_code}
          account={listFor.code}
          title={`${grid.cost_center_code} ${grid.cost_center_name} · ${listFor.code} ${grid.rows.find((r) => r.kind === 'account' && r.code === listFor.code)?.name ?? ''}`}
          lineValue={sum(grid.rows.find((r) => r.kind === 'account' && r.code === listFor.code)?.plan.map((c) => c.value) ?? [])}
          canCreate={current?.can_write ?? false}
          onApply={
            editable(
              grid.rows.find((r) => r.kind === 'account' && r.code === listFor.code),
              COL_FY,
              layout,
            )
              ? (total) => insertYear(listFor.code, total)
              : undefined
          }
          onSaved={load}
          onClose={() => setListFor(null)}
        />
      )}
      {spreadMenu && grid && (
        <Select
          label={t`How ${{ code: spreadMenu.code }} spreads its year total`}
          anchor={spreadMenu.anchor}
          onClose={() => setSpreadMenu(null)}
          value={spreadKey(grid.rows.find((r) => r.kind === 'account' && r.code === spreadMenu.code)?.chosen_spread ?? null)}
          options={spreadOptions(profiles)}
          onChange={(key) => chooseSpread(spreadMenu.code, key)}
        />
      )}
    </div>
  )
}

/** Spreadsheets end copied text with a newline. RevoGrid would paste that empty last line as a
 * row and blank the cell below the block, so trailing empty rows are dropped before it applies a
 * paste. The event comes from the grid's clipboard component and bubbles to the sheet. */
/** One line of the sheet as the grid holds it: comparison and year totals, and the months or
 * quarters the line shows. */
function sheetRow(
  name: string,
  comparisons: (string | null)[][],
  plan: (string | null)[],
  shown: (month: number) => boolean,
  quarters: boolean,
): GridRow {
  const out: GridRow = { [COL_ACCOUNT]: name, [COL_FY]: format(sum(plan)) }
  comparisons.forEach((values, i) => (out[comparisonProp(i)] = format(sum(values))))
  if (quarters) {
    for (let q = 0; q < 4; q++) out[quarterProp(q)] = shown(3 * q) ? format(sum(plan.slice(3 * q, 3 * q + 3))) : ''
  } else plan.forEach((v, m) => (out[monthProp(m)] = shown(m) ? format(v) : ''))
  return out
}

/** The line's item list total differs from its year value; a line without a year value yet
 * (blank or zero) has nothing to differ from. */
function listDiffers(row: Row): boolean {
  if (!row.item_list) return false
  const year = sum(row.plan.map((c) => c.value))
  return year !== null && toCents(year) !== 0n && year !== row.item_list.total
}

/** The account cell: code, name and the line's entry form, which opens the spread menu where
 * the line's spread can be chosen; a line spread by a profile shows its shape. Group rows show
 * their name only. */
function accountCell(h: H, row: Row | undefined, profiles: ProfileRef[], quarters: boolean, short: boolean) {
  if (!row) return ''
  // The name's tooltip shows it whole where the column cuts it off.
  if (row.kind === 'group') return h('span', { class: 'pl-acc-name', title: row.name }, row.name)
  const form = row.entry_form
  // A line meant to follow a reference that has none spreads evenly and says so: "even". Its
  // tooltip tells why; a warning would contradict the badge.
  const label = badgeLabel(row, quarters)
  const classes = row.not_planned
    ? 'pv-form off'
    : row.capacity || row.forwarded?.side === 'credit'
      ? 'pv-form capacity'
      : row.forwarded || row.personnel
        ? 'pv-form charged'
        : `pv-form${form === 'monthly' ? ' monthly' : ''}${row.chosen_spread ? ' chosen' : ''}`
  const profile = row.spread === 'profile' ? profiles.find((p) => p.code === row.profile) : undefined
  const basis = `${label}: ${basisText(row)}`
  const badge = !form
    ? ''
    : spreadChoosable(row)
      ? h(
          'button',
          {
            type: 'button',
            class: `${classes} pl-spread`,
            'data-spread': row.code,
            'aria-label': t`How ${{ code: row.code }} spreads: ${label}`,
            title: basis,
          },
          short ? shortLabel(label) : label,
        )
      : h('span', { class: classes, title: basis }, short ? shortLabel(label) : label)
  return h('span', { class: 'pl-acc-in' }, [
    h('span', { class: 'pl-acc-name', title: `${row.code} ${row.name}` }, [h('span', { class: 'pl-code' }, row.code), row.name]),
    // By quarter, a profile shows as its four quarters; it is still entered by month.
    h('span', { class: 'pl-acc-tags' }, [
      profile ? profileBars(h, quarters ? quarterly(profile.values.map(Number)) : profile.values.map(Number)) : '',
      badge,
      h('span', { class: 'pl-marks' }, [noteMark(h, row.code, row.notes), listMark(h, row.code, !!row.item_list, listDiffers(row))]),
    ]),
  ])
}

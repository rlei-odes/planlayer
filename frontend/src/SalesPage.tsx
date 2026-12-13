import { RevoGrid } from '@revolist/react-datagrid'
import type { HyperFunc, VNode } from '@revolist/revogrid'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { display, format, numberFormat, parse, sum } from './amounts'
import {
  api,
  ConflictError,
  errorText,
  STATUS_LABEL,
  type SalesAddable,
  type SalesEdit,
  type SalesFigure,
  type SalesGrid,
  type SalesRow,
  type SalesUnit,
} from './api'
import { useBusy } from './busy'
import SalesAddLine from './SalesAddLine'
import { enterPastReadonly, trimPastes } from './gridKeys'
import { useLatest } from './latest'
import type { H } from './lineMarks'
import { useScale } from './numberContext'
import { SheetScale } from './NumberFormat'
import PageHeader from './PageHeader'
import { comparisonTitle, isClosed, monthProp, monthsOf, periodColumns, quarterProp, type Layout } from './periods'
import { useSaveQueue } from './saveQueue'
import Select from './Select'
import { useUndo } from './undo'
import UndoButtons from './UndoButtons'
import { pickUnit } from './units'
import { useUnsaved } from './unsaved'

// The sales sheet of one entity (ADR 0043): its lines, made of the round's outer and inner
// dimensions, the round's sales comparison columns beside the plan, one figure at a time (sales or
// order intake).
// Months are typed; a year or quarter total spreads by the round's sales spread: evenly, like the
// line's prior-year actuals, or by a seasonality profile. A forecast's closed months show actuals, read only (ADR 0015).

const COL_LINE = 'line'
const COL_FY = 'fy'
const comparisonProp = (i: number) => `c${i}`

const FIGURE_LABEL: Record<SalesFigure, string> = { sales: 'Sales', order_intake: 'Order intake' }
const DIMENSION_LABEL: Record<SalesGrid['outer'], string> = {
  business_line: 'Business line',
  customer: 'Customer',
  product: 'Product',
  country: 'Country',
}

// The save queue and undo know a sheet by its key: the entity and the figure shown.
type Sheet = SalesGrid & { cost_center_code: string }
const keyed = (g: SalesGrid): Sheet => ({ ...g, cost_center_code: `${g.entity_code}:${g.figure}` })

type GridRow = Record<string, string>
type Message = { kind: 'error' | 'info' | 'ok'; text: string }
type CellAt = { rowIndex: number }

// Room for a vertical scrollbar inside the grid.
const SCROLLBAR = 18

function editable(row: SalesRow | undefined, prop: string, layout: Layout, locked: boolean): boolean {
  if (!row || row.kind !== 'line' || locked) return false
  if (prop === COL_FY) return true
  return monthsOf(prop) !== null && !isClosed(prop, layout)
}

/** A group's values: the sum of its lines, month by month. */
function totals(lines: SalesRow[], pick: (r: SalesRow) => (string | null)[]): (string | null)[] {
  return Array.from({ length: 12 }, (_, m) => sum(lines.map((r) => pick(r)[m])))
}

function sheetRow(name: string, compared: (string | null)[][], plan: (string | null)[], quarters: boolean): GridRow {
  const out: GridRow = { [COL_LINE]: name, [COL_FY]: format(sum(plan)) }
  compared.forEach((values, i) => (out[comparisonProp(i)] = format(sum(values))))
  if (quarters) for (let q = 0; q < 4; q++) out[quarterProp(q)] = format(sum(plan.slice(3 * q, 3 * q + 3)))
  else plan.forEach((v, m) => (out[monthProp(m)] = format(v)))
  return out
}

/** What a typed total spreads by, as the sheet's help says it. */
function spreadHelp(grid: SalesGrid): string {
  switch (grid.spread) {
    case 'actuals':
      return 'like last year’s actuals of the line, evenly where it has none'
    case 'profile':
      return `by the seasonality profile ${grid.profile_name ?? ''}`
    default:
      return 'evenly over the months'
  }
}

export default function SalesPage({
  version,
  entity: opened = null,
  onWidth,
}: {
  version: string
  /** The entity to open with, e.g. from the Overview. */
  entity?: string | null
  onWidth: (px: number | null) => void
}) {
  const { scale } = useScale()
  const [units, setUnits] = useState<SalesUnit[] | null>(null)
  const [chosen, setChosen] = useState(opened ?? '')
  const entity = units ? pickUnit(units, chosen) : ''
  const [figure, setFigure] = useState<SalesFigure | null>(null)
  const [loaded, setGrid] = useState<Sheet | null>(null)
  // Only the entity and figure chosen: another's stays out of view while the next one loads.
  const grid =
    loaded?.entity_code === entity && loaded.round.code === version && (figure === null || loaded.figure === figure) ? loaded : null
  const latest = useLatest()
  const latestUnits = useLatest()
  const [message, setMessage] = useState<Message | null>(null)
  const [loadedAddable, setAddable] = useState<{ entity: string; data: SalesAddable } | null>(null)
  const addable = loadedAddable?.entity === entity ? loadedAddable.data : null
  const latestAddable = useLatest()
  const action = useBusy()
  const showError = useCallback((e: unknown) => setMessage({ kind: 'error', text: errorText(e) }), [])

  const loadUnits = useCallback(() => {
    latestUnits(api.salesEntities(version)).then(setUnits, showError)
  }, [version, showError, latestUnits])
  useEffect(loadUnits, [loadUnits])

  const load = useCallback(() => {
    if (!entity) return
    latest(api.salesGrid(version, entity, figure)).then((g) => {
      setGrid(keyed(g))
    }, showError)
  }, [version, entity, figure, showError, latest])
  useEffect(load, [load])

  const activeEntity = useRef(entity)
  const loadRef = useRef(load)
  useEffect(() => {
    activeEntity.current = entity
    loadRef.current = load
  }, [entity, load])

  // What a line can name, for adding lines: the members of the round's dimensions.
  const loadAddable = useCallback(() => {
    if (!entity) return
    latestAddable(api.salesAddable(version, entity)).then((data) => setAddable({ entity, data }), showError)
  }, [version, entity, showError, latestAddable])
  useEffect(loadAddable, [loadAddable])

  const show = useCallback((g: Sheet) => setGrid(g), [])
  const saves = useSaveQueue<Sheet>(grid, show, showError)
  useUnsaved(saves.saving)
  const locked = grid?.lock_reason != null
  const undo = useUndo<Sheet>({
    sheet: grid,
    run: saves.run,
    blocked: saves.saving || locked,
    undo: (current, batch) => api.salesUndo(version, current.entity_code, current.figure, batch).then(keyed),
    reload: (current) => api.salesGrid(version, current.entity_code, current.figure).then(keyed),
    changed: 'cell(s)',
    onStep: () => setMessage(null),
    onConflict: (text) => setMessage({ kind: 'info', text }),
  })

  const quarters = grid?.round.grain === 'quarter'
  const closed = grid?.closed_months ?? 0
  const layout = useMemo<Layout>(() => ({ quarters, closed }), [quarters, closed])
  const forecast = grid?.round.kind === 'forecast'

  // Group rows show the sum of their lines; a line is indented under its group.
  const shownRows = useMemo(() => {
    const rows = grid?.rows ?? []
    return rows.map((row, i) => {
      if (row.kind === 'line') return { row, compared: row.comparisons, plan: row.plan.map((c) => c.value) }
      const members: SalesRow[] = []
      for (let j = i + 1; j < rows.length && rows[j].kind === 'line'; j++) members.push(rows[j])
      return {
        row,
        compared: (grid?.comparisons ?? []).map((_, c) => totals(members, (r) => r.comparisons[c])),
        plan: totals(members, (r) => r.plan.map((c) => c.value)),
      }
    })
  }, [grid])

  const columns = useMemo(() => {
    const periods = grid?.periods ?? []
    const fy = grid?.round.fiscal_year ?? 0
    const shown = numberFormat()
    const exact = scale === 'full' && shown.decimals
    const nComp = grid?.comparisons.length ?? 0
    const cellClass =
      (prop: string) =>
      ({ rowIndex }: CellAt) => {
        const row = grid?.rows[rowIndex]
        if (!row) return {}
        const classes = [prop === COL_LINE ? 'pl-acc' : 'pl-num']
        if (row.kind === 'group') classes.push('pl-group')
        else if (/^c\d+$/.test(prop)) classes.push('pl-cmp')
        else if (prop === COL_FY) classes.push(editable(row, prop, layout, locked) ? 'pl-edit pl-total' : 'pl-plain pl-total')
        else if (isClosed(prop, layout)) classes.push('pl-act')
        else if (monthsOf(prop) !== null) classes.push(editable(row, prop, layout, locked) ? 'pl-edit' : 'pl-plain')
        if (prop === comparisonProp(nComp - 1)) classes.push('pl-cmp-last')
        return { class: classes.join(' ') }
      }
    const column = (prop: string, name: string, size: number, headerClass = '', title?: string) => ({
      prop,
      name,
      size,
      columnProperties: () => ({ class: `pl-head ${headerClass}${title ? ' pl-head-noted' : ''}`, title }),
      readonly: ({ rowIndex }: CellAt) => !editable(grid?.rows[rowIndex], prop, layout, locked),
      cellProperties: cellClass(prop),
      ...(exact
        ? {}
        : { cellTemplate: (_h: unknown, { value }: { value?: unknown }) => display(parse(String(value ?? '')) ?? null, shown) }),
    })
    const name = grid ? DIMENSION_LABEL[grid.inner ?? grid.outer] : ''
    return [
      {
        ...column(COL_LINE, name, 340, 'pl-head-acc'),
        pin: 'colPinStart' as const,
        cellTemplate: (hyper: HyperFunc<VNode>, { rowIndex }: CellAt) => {
          const h = hyper as unknown as H
          const row = grid?.rows[rowIndex]
          if (!row) return ''
          const code = row.kind === 'line' && row.inner_code ? row.inner_code : row.code
          const label = row.kind === 'line' && row.inner_name ? row.inner_name : row.name
          const indent = row.kind === 'line' && grid?.rows.some((r) => r.kind === 'group')
          // The built-in customers (Other customers, New customers) have no code to show.
          const builtIn = code.startsWith('-')
          const name = h('span', { class: `pl-acc-name${indent ? ' sl-indent' : ''}${builtIn ? ' sl-built-in' : ''}`, title: label }, [
            builtIn ? '' : h('span', { class: 'pl-code' }, code),
            label,
          ])
          if (!(row.kind === 'line' && row.added && !locked)) return name
          return h('span', { class: 'pl-acc-in' }, [
            name,
            h(
              'button',
              {
                type: 'button',
                class: 'sl-remove',
                'data-remove': rowIndex,
                'aria-label': `Remove the line ${row.code}${row.inner_code ? ` ${row.inner_code}` : ''}`,
                title: 'Added to this sheet: remove the line. Its values stay where it has any.',
              },
              '✕',
            ),
          ])
        },
      },
      ...(grid?.comparisons ?? []).map((c, i) =>
        column(
          comparisonProp(i),
          c.label,
          120,
          'pl-head-cmp',
          [
            comparisonTitle(c),
            c.kind === 'prior_year_actuals' && grid?.spread === 'actuals' ? 'A year or quarter total typed here spreads like them.' : null,
          ]
            .filter(Boolean)
            .join(' · ') || undefined,
        ),
      ),
      column(COL_FY, `${forecast ? 'Forecast' : 'Plan'} ${fy}`, 124, 'pl-head-plan'),
      ...periodColumns(periods, layout).map((c) => column(c.prop, c.label, layout.quarters ? 112 : 92, c.closed ? 'pl-head-act' : '')),
    ]
  }, [grid, layout, locked, forecast, scale])

  const sheetWidth = columns.reduce((n, c) => n + c.size, 0) + 2 + SCROLLBAR
  const hasGrid = grid !== null
  useEffect(() => {
    onWidth(hasGrid ? sheetWidth : null)
    return () => onWidth(null)
  }, [hasGrid, sheetWidth, onWidth])

  const source = useMemo<GridRow[]>(
    () =>
      shownRows.map(({ row, compared, plan }) =>
        sheetRow(row.kind === 'line' ? (row.inner_name ?? row.name) : row.name, compared, plan, quarters),
      ),
    [shownRows, quarters],
  )

  async function save(changes: { rowIndex: number; prop: string; raw: unknown }[]) {
    if (!grid) return
    const typed: (Omit<SalesEdit, 'expected'> & { row: SalesRow })[] = []
    const refused: string[] = []
    for (const { rowIndex, prop, raw } of changes) {
      const row = grid.rows[rowIndex]
      if (!editable(row, prop, layout, locked)) continue
      const value = parse(String(raw ?? ''))
      if (value === undefined) {
        refused.push(`${row.inner_code ?? row.code}: “${String(raw)}” is not a number`)
        continue
      }
      const n = prop === COL_FY ? null : Number(prop.slice(1))
      typed.push({
        row,
        outer_code: row.code,
        inner_code: row.inner_code,
        month: prop.startsWith('m') ? n : null,
        quarter: prop.startsWith('q') ? n : null,
        value,
      })
    }
    setMessage(refused.length ? { kind: 'error', text: refused.slice(0, 3).join(' · ') } : null)
    if (typed.length === 0) return
    await saves.run(grid, async (current, shown) => {
      const edits: SalesEdit[] = typed.map(({ row, ...edit }) => {
        const now = current.rows.find((r) => r.kind === 'line' && r.code === row.code && r.inner_code === row.inner_code) ?? row
        return { ...edit, expected: now.plan.map((c) => c.row_version) }
      })
      try {
        const updated = keyed(await api.salesEdit(version, current.entity_code, current.figure, edits))
        if (shown()) {
          undo.done(updated.batch_id)
          if (updated.status !== current.status) loadUnits()
        }
        return updated
      } catch (e) {
        if (!(e instanceof ConflictError)) throw e
        if (!shown()) throw new Error(`${current.entity_code}: ${e.message}; nothing was saved.`)
        setMessage({ kind: 'info', text: `${e.message}; the latest values are shown, nothing was saved.` })
        return keyed(await api.salesGrid(version, current.entity_code, current.figure))
      }
    })
  }

  /** A change of the sheet other than its cells, in turn with the cell saves. */
  async function changeSheet(task: (current: Sheet) => Promise<SalesGrid>, done: string, after?: () => void): Promise<boolean> {
    if (!grid) return false
    let ok = false
    await saves.run(grid, async (current, shown) => {
      const updated = keyed(await task(current))
      ok = true
      if (shown()) {
        setMessage({ kind: 'ok', text: done })
        after?.()
      }
      return updated
    })
    return ok
  }

  function removeLine(rowIndex: number) {
    if (!grid) return
    const row = grid.rows[rowIndex]
    if (!row) return
    void changeSheet(
      (current) => api.salesRemoveLine(version, current.entity_code, current.figure, row.code, row.inner_code),
      `The line ${row.inner_name ? `${row.name} › ${row.inner_name}` : row.name} is off the sheet.`,
    )
  }

  /** The remove button of an added line, pressed before the grid takes the press. */
  function onSheetPress(e: React.MouseEvent) {
    if (e.button !== 0) return
    const target = (e.target as HTMLElement).closest<HTMLElement>('[data-remove]')
    if (!target || !grid) return
    e.preventDefault()
    e.stopPropagation()
    removeLine(Number(target.dataset.remove))
  }

  function onSheetKey(e: React.KeyboardEvent) {
    if (e.key !== 'Enter' && e.key !== ' ') return
    const target = (e.target as HTMLElement).closest<HTMLElement>('[data-remove]')
    if (!target || !grid) return
    e.preventDefault()
    e.stopPropagation()
    removeLine(Number(target.dataset.remove))
  }

  function act(kind: 'submit' | 'recall', done: string) {
    if (!grid) return
    const target = grid.entity_code
    void action.lock(async () => {
      try {
        await saves.idle()
        await api.salesAct(version, { action: kind, entities: [target] })
        loadUnits()
        if (activeEntity.current === target) {
          setMessage({ kind: 'ok', text: done })
          loadRef.current()
        }
      } catch (e) {
        if (activeEntity.current === target) showError(e)
        else setMessage({ kind: 'error', text: `${target}: ${errorText(e)}` })
      }
    })
  }

  if (units === null) return message ? <div className="su-note error">{message.text}</div> : null
  if (units.length === 0) {
    return (
      <div className="su-card empty-state">
        <h3>No sales to plan</h3>
        <p className="su-hint">
          This round plans no sales of an entity you may read. The controller turns sales planning on in the round’s setup and names the
          sales planners on the Responsibilities page.
        </p>
      </div>
    )
  }

  const open = grid !== null && !locked
  const lineRows = grid?.rows.filter((r) => r.kind === 'line').length ?? 0
  const dims = grid
    ? [grid.outer, grid.inner]
        .filter((d) => d !== null)
        .map((d) => DIMENSION_LABEL[d])
        .join(' › ')
    : ''

  return (
    <div className="su pl" style={grid ? { maxWidth: sheetWidth } : undefined}>
      <PageHeader
        eyebrow={`Sales${grid ? ` · ${grid.round.name}` : ''}`}
        title={
          <Select
            variant="title"
            label="Entity"
            value={entity}
            onChange={(code) => {
              setChosen(code)
              setMessage(null)
              undo.reset()
            }}
            searchable
            options={units.map((u) => ({
              value: u.code,
              label: `${u.code} ${u.name}`,
              hint: STATUS_LABEL[u.status] + (u.can_write ? '' : ' · read only'),
              dot: u.status,
            }))}
          />
        }
        sub={
          <>
            {dims && `Lines by ${dims.toLowerCase()}`}
            {grid && ` · fiscal year ${grid.round.fiscal_year}`}
            {grid && forecast && closed > 0 && ` · forecast ${closed}+${12 - closed}`}
            {grid && quarters && ' · by quarter'}
            {saves.saving && <span className="pg-saving"> · Saving…</span>}
          </>
        }
        actions={
          <>
            {grid && lineRows > 0 && <SheetScale />}
            {grid && <span className={`su-pill ${grid.status}`}>{STATUS_LABEL[grid.status]}</span>}
            {grid?.round.deadline && <span className="su-pill neutral">Due {grid.round.deadline}</span>}
            {open && lineRows > 0 && <UndoButtons undo={undo} saving={saves.saving} />}
            {open && (
              <button
                type="button"
                className="su-btn primary"
                disabled={action.busy}
                onClick={() => act('submit', `${grid.entity_code} sales submitted for approval.`)}
              >
                Submit for approval
              </button>
            )}
            {grid?.can_recall && (
              <button
                type="button"
                className="su-btn"
                disabled={action.busy}
                title="Take the submission back while it isn't approved"
                onClick={() => act('recall', `${grid.entity_code} sales are back with you: change them and submit again.`)}
              >
                Recall
              </button>
            )}
          </>
        }
        tabs={
          grid &&
          grid.figures.length > 1 && (
            <div className="seg" role="tablist" aria-label="Figure">
              {grid.figures.map((f) => (
                <button
                  key={f}
                  type="button"
                  role="tab"
                  aria-selected={grid.figure === f}
                  onClick={() => {
                    setFigure(f)
                    setMessage(null)
                    undo.reset()
                  }}
                >
                  {FIGURE_LABEL[f]}
                </button>
              ))}
            </div>
          )
        }
      />

      {grid?.lock_reason && (
        <div className="su-note pl-note">
          <strong>Read only:</strong> {grid.lock_reason}.
        </div>
      )}
      {message && <div className={`su-note ${message.kind} pl-note`}>{message.text}</div>}
      {open && addable && (
        <SalesAddLine
          key={entity}
          grid={grid}
          addable={addable}
          onAddLine={(outer, inner) =>
            changeSheet(
              (current) => api.salesAddLine(version, current.entity_code, current.figure, outer, inner),
              'The line is on the sheet.',
            )
          }
          onAddProspect={(name, other) =>
            changeSheet(
              (current) => api.salesProspect(version, current.entity_code, current.figure, name, other),
              `${name} is on the sheet as a prospect.`,
              loadAddable,
            )
          }
        />
      )}

      {grid && lineRows === 0 ? (
        <div className="su-card empty-state">
          <h3>No lines on this sheet yet</h3>
          <p className="su-hint">A sales sheet shows the lines with plan or comparison values for this entity.</p>
        </div>
      ) : (
        grid && (
          <div className="pl-sheet" ref={trimPastes} onMouseDownCapture={onSheetPress} onKeyDownCapture={onSheetKey}>
            <RevoGrid
              className="pl-revo"
              columns={columns}
              source={source}
              range
              resize
              applyOnClose
              theme="default"
              rowSize={32}
              hideAttribution
              useClipboard={{ rangeFill: true }}
              ref={enterPastReadonly}
              onBeforeedit={(e) => {
                e.preventDefault()
                void save([{ rowIndex: e.detail.rowIndex, prop: String(e.detail.prop), raw: e.detail.val }])
              }}
              onBeforerangeedit={(e) => {
                // Paste and fill-drag arrive as one block: saved together, all or nothing.
                e.preventDefault()
                const changes = Object.entries(e.detail.data).flatMap(([rowIndex, values]) =>
                  Object.entries(values as GridRow).map(([prop, raw]) => ({ rowIndex: Number(rowIndex), prop, raw })),
                )
                void save(changes)
              }}
            />
            <div className="pl-foot">
              <span className="pv-key">
                <i className="k-edit" /> entered
              </span>
              {closed > 0 && (
                <span className="pv-key">
                  <i className="k-act" /> actuals (closed months)
                </span>
              )}
              {grid.comparisons.length > 0 && (
                <span className="pv-key">
                  <i className="k-cmp" /> comparison
                </span>
              )}
              {open && (
                <span className="pl-help">
                  Type in a cell and press Enter. A total in “{forecast ? 'Forecast' : 'Plan'}”{quarters ? ' or a quarter' : ''} spreads{' '}
                  {spreadHelp(grid)}. Paste from Excel works; Ctrl+Z undoes. Empty is not 0.
                </span>
              )}
            </div>
          </div>
        )
      )}
    </div>
  )
}

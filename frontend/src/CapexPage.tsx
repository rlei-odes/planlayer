import { plural, t } from '@lingui/core/macro'
import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from 'react'
import { useBusy } from './busy'
import { leave } from './unsaved'
import { detail, display, sum } from './amounts'
import { SheetScale } from './NumberFormat'
import { api, type Capex, type CapexChange, type CapexItem, type CapexNew, type CapexStatus, type Me, errorText } from './api'
import { STATUS_TEXT } from './capex'
import CapexCashOut from './CapexCashOut'
import CapexTakenOver from './CapexTakenOver'
import CapexList from './CapexList'
import CapexOverview from './CapexOverview'
import CapexTypes from './CapexTypes'
import FilterBar, { FilterSearch } from './FilterBar'
import NotesPanel from './NotesPanel'
import PageHeader from './PageHeader'
import Select, { type Option } from './Select'
import { FIELD } from './limits'
import UndoButtons from './UndoButtons'

// Capex planning (ADR 0028): a round's investments as one list over every cost center the user
// reads, an overview by area, type and period, and the investment types (controllers).

type Tab = 'list' | 'overview' | 'types'
type Message = { kind: 'error' | 'ok' | 'info'; text: string }
/** The question before investments are declined or deleted. */
function askText(kind: Ask['kind'], items: { name: string; kind: string }[]): string {
  const [first] = items
  if (kind === 'decline')
    return items.length === 1
      ? t`Decline ${{ name: first.name }}?`
      : plural({ count: items.length }, { one: 'Decline # investment?', other: 'Decline # investments?' })
  if (items.some((i) => i.kind === 'project'))
    return items.length === 1
      ? t`Delete ${{ name: first.name }} with the large project’s lines?`
      : plural(
          { count: items.length },
          {
            one: 'Delete # investment with the large project’s lines?',
            other: 'Delete # investments with the large project’s lines?',
          },
        )
  return items.length === 1
    ? t`Delete ${{ name: first.name }}?`
    : plural({ count: items.length }, { one: 'Delete # investment?', other: 'Delete # investments?' })
}

type Ask = { kind: 'decline' | 'delete'; ids: number[]; reason: string }
const ALL = ''

export default function CapexPage({
  version,
  me,
  focus,
  onFocused,
  initial,
}: {
  version: string
  me: Me
  /** The tab to open on: Types, from Home's task. */
  initial?: string | null
  /** An investment's notes to open once the list is loaded (from Home), at a thread. */
  focus?: { investment: number; thread: number } | null
  onFocused?: () => void
}) {
  const [view, setView] = useState<Capex | null>(null)
  const [tab, setTab] = useState<Tab>(initial === 'types' && me.is_controller ? 'types' : 'list')
  const [message, setMessage] = useState<Message | null>(null)
  const [query, setQuery] = useState('')
  const [costCenter, setCostCenter] = useState(ALL)
  const [priority, setPriority] = useState(ALL)
  const [status, setStatus] = useState(ALL)
  const [type, setType] = useState(ALL)
  const [waiting, setWaiting] = useState(false)
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [menu, setMenu] = useState<{ item: CapexItem; anchor: DOMRect; kind: 'row' | 'status' | 'move' } | null>(null)
  const [cashFor, setCashFor] = useState<CapexItem | null>(null)
  const [notesFor, setNotesFor] = useState<{ item: CapexItem; thread: number | null } | null>(null)
  const [ask, setAsk] = useState<Ask | null>(null)
  const [lastCostCenter, setLastCostCenter] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  // Undo and redo, as on the sheets (ADR 0010): the change batches of this visit, newest last.
  // Undoing one writes a new batch, which goes on the other stack.
  const [undoStack, setUndoStack] = useState<string[]>([])
  const [redoStack, setRedoStack] = useState<string[]>([])

  const load = useCallback(() => {
    api.capex(version).then(setView, (e: unknown) => setMessage({ kind: 'error', text: errorText(e) }))
  }, [version])
  useEffect(load, [load])

  // Writes run one after another, in the order they were made: two quick edits of an investment
  // don't race, and the second starts from the version the first left (``bumps``).
  const queue = useRef<Promise<unknown>>(Promise.resolve())
  const [bumps] = useState(() => new Map<string, number>()) // "item:version" -> the version our save made of it
  const pending = useRef(0)

  // A decision or a new project at a time: a double click would add two projects.
  const { lock } = useBusy()

  /** A write: the list as it returns, or the refusal and the list as it stands. */
  const run = useCallback(
    (call: () => Promise<Capex>, ok?: string, undoing = false): Promise<Capex | null> => {
      pending.current++
      setSaving(true)
      const done = queue.current.then(async () => {
        try {
          const next = await call()
          setView(next)
          if (!undoing && next.batch_id) {
            setUndoStack((s) => [...s, next.batch_id!])
            setRedoStack([])
          }
          setMessage(ok ? { kind: 'ok', text: ok } : null)
          return next
        } catch (e) {
          setMessage({ kind: 'error', text: errorText(e) })
          load()
          return null
        } finally {
          if (--pending.current === 0) setSaving(false)
        }
      })
      queue.current = done
      return done
    },
    [load],
  )

  /** Undo the newest change of this visit, or redo the newest undo. */
  function step(direction: 'undo' | 'redo') {
    const stack = direction === 'undo' ? undoStack : redoStack
    const batch = stack.at(-1)
    if (!batch || saving || !view || view.lock_reason !== null) return
    const take = direction === 'undo' ? setUndoStack : setRedoStack
    const give = direction === 'undo' ? setRedoStack : setUndoStack
    take((s) => s.slice(0, -1))
    void run(
      async () => {
        const next = await api.capexUndo(version, batch)
        if (next.batch_id) give((s) => [...s, next.batch_id!])
        return next
      },
      direction === 'undo' ? t`Undone.` : t`Redone.`,
      true,
    )
  }
  // Ctrl+Z / Cmd+Z undoes, Ctrl+Y or Ctrl+Shift+Z redoes, unless a text field has the focus:
  // there the keys undo typing.
  const onKey = useEffectEvent((e: KeyboardEvent) => {
    const target = e.target as HTMLElement | null
    if (tab !== 'list' || !(e.ctrlKey || e.metaKey) || target?.closest('input, textarea, [contenteditable="true"]')) return
    const key = e.key.toLowerCase()
    if (key === 'z' && !e.shiftKey) {
      e.preventDefault()
      step('undo')
    } else if (key === 'y' || (key === 'z' && e.shiftKey)) {
      e.preventDefault()
      step('redo')
    }
  })
  useEffect(() => {
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const items = useMemo(() => view?.items ?? [], [view])
  const byId = useMemo(() => new Map(items.map((i) => [i.item_id, i])), [items])

  // Filters keep a large project with its lines: the group shows when the project or a line matches.
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase()
    const matches = (i: CapexItem) =>
      (!q || `${i.item_id} ${i.name} ${i.cost_center_code} ${i.cost_center_name}`.toLowerCase().includes(q)) &&
      (!costCenter || i.cost_center_code === costCenter) &&
      (!priority || String(i.priority) === priority) &&
      (!status || i.status === status) &&
      (!type || i.type_code === type || i.kind === 'project') &&
      (!waiting || (i.can_confirm && i.status === 'open'))
    const groups = new Set<number>()
    for (const i of items) if (matches(i) && (i.kind === 'line' || !type)) groups.add(i.project_id ?? i.item_id)
    return items.filter((i) => groups.has(i.project_id ?? i.item_id))
  }, [items, query, costCenter, priority, status, type, waiting])

  if (message?.kind === 'error' && !view) return <div className="su-note error">{message.text}</div>
  if (!view) return null

  // The notes shown: those opened here, or the investment's Home opened the page for.
  const focused = focus ? view.items.find((i) => i.item_id === focus.investment) : undefined
  const notesOpen = notesFor ?? (focus && focused ? { item: focused, thread: focus.thread } : null)

  const locked = view.lock_reason !== null
  const writable = view.cost_centers.filter((c) => c.can_write)
  const defaultCostCenter =
    (costCenter && writable.some((c) => c.code === costCenter) ? costCenter : null) ??
    (lastCostCenter && writable.some((c) => c.code === lastCostCenter) ? lastCostCenter : null) ??
    writable[0]?.code ??
    null
  const lines = items.filter((i) => i.kind === 'line')
  const confirmed = sum(lines.filter((i) => i.status === 'confirmed').map((i) => i.amount))
  const planned = sum(lines.filter((i) => i.status !== 'declined').map((i) => i.amount))
  const toConfirm = items.filter((i) => i.project_id === null && i.can_confirm && i.status === 'open').length

  async function save(create: CapexNew[], update: CapexChange[]) {
    const cc = create.find((n) => n.cost_center)?.cost_center
    if (cc) setLastCostCenter(cc)
    await run(async () => {
      // A version an earlier save of ours replaced moves on to the one it made; any other
      // stays, so a change by someone else is still refused as a conflict.
      const current = (u: CapexChange) => {
        let v = u.expected
        while (v != null && bumps.has(`${u.item_id}:${v}`)) v = bumps.get(`${u.item_id}:${v}`)!
        return { ...u, expected: v }
      }
      const sent = update.map(current)
      const next = await api.capexChanges(version, create, sent)
      for (const u of sent) {
        const made = next.items.find((i) => i.item_id === u.item_id)?.row_version
        if (u.expected != null && made !== undefined && made !== u.expected) bumps.set(`${u.item_id}:${u.expected}`, made)
      }
      return next
    })
  }

  const decide = (ids: number[], next: CapexStatus, reason: string | null) =>
    lock(async () => {
      const done = await run(
        () => api.capexStatus(version, ids, next, reason),
        `${ids.length} ${ids.length === 1 ? 'investment' : 'investments'} ${next === 'open' ? 'reopened' : next}.`,
      )
      if (done) setSelected(new Set())
    })

  const addProject = () =>
    lock(async () => {
      if (!defaultCostCenter) return
      setLastCostCenter(defaultCostCenter)
      await run(
        () => api.capexChanges(version, [{ kind: 'project', name: t`New large project`, cost_center: defaultCostCenter }], []),
        t`Large project added: name it, and add its lines in the row below it.`,
      )
    })

  /** Large projects a line can move into: those the user plans, other than its own. */
  const projectsFor = (item: CapexItem) => items.filter((p) => p.kind === 'project' && p.can_write && p.item_id !== item.project_id)

  function onRowMenu(item: CapexItem, value: string) {
    const anchor = menu?.anchor
    setMenu(null)
    if (value === 'move' && anchor) setMenu({ item, anchor, kind: 'move' })
    else if (value === 'cash') setCashFor(item)
    else if (value === 'line')
      void run(
        () => api.capexChanges(version, [{ kind: 'line', project_id: item.item_id, name: t`New line` }], []),
        t`Line added: name it and fill it in.`,
      )
    else if (value === 'project')
      void run(
        () => api.capexMakeProject(version, item.item_id),
        t`${{ name: item.name }} is a large project now; add its lines in the row below it.`,
      )
    else if (value === 'out') void run(() => api.capexMove(version, item.item_id, null))
    else if (value === 'delete') setAsk({ kind: 'delete', ids: [item.item_id], reason: '' })
  }

  function rowOptions(item: CapexItem): Option[] {
    const write = item.can_write && !locked
    const options: Option[] = []
    if (view!.settings.cash_out && item.kind === 'line')
      options.push({ value: 'cash', label: t`Cash out`, hint: write ? undefined : t`read only` })
    if (!write) return options
    if (item.kind === 'project') options.push({ value: 'line', label: t`Add a line` })
    if (item.kind === 'line' && item.project_id === null)
      options.push({ value: 'project', label: t`Make a large project`, hint: t`this becomes its first line` })
    if (item.kind === 'line' && projectsFor(item).length > 0) options.push({ value: 'move', label: t`Move into large project…` })
    if (item.project_id !== null) options.push({ value: 'out', label: t`Take out of the project` })
    options.push({ value: 'delete', label: t`Delete`, hint: item.kind === 'project' ? t`with its lines` : undefined })
    return options
  }

  function onStatusMenu(item: CapexItem, value: string) {
    setMenu(null)
    if (value === 'declined') setAsk({ kind: 'decline', ids: [item.item_id], reason: '' })
    else void decide([item.item_id], value as CapexStatus, null)
  }

  const statusOptions = (item: CapexItem): Option[] =>
    (['confirmed', 'declined', 'open'] as const)
      .filter((s) => s !== item.status)
      .map((s) => ({
        value: s,
        label: s === 'open' ? t`Reopen` : s === 'confirmed' ? t`Confirm` : t`Decline`,
        hint: s === 'declined' ? t`with a reason` : undefined,
      }))

  const chosen = [...selected].map((id) => byId.get(id)).filter((i): i is CapexItem => !!i)
  const canDecide = chosen.length > 0 && chosen.every((i) => i.can_confirm) && !locked
  const canDelete = chosen.length > 0 && chosen.every((i) => i.can_write) && !locked
  const asked = ask ? ask.ids.map((id) => byId.get(id)).filter((i): i is CapexItem => !!i) : []

  const tabs: [Tab, string][] = [
    ['list', t`List`],
    ['overview', t`Overview`],
    ...(me.is_controller ? [['types', t`Types`] as [Tab, string]] : []),
  ]

  return (
    <div className={`su ${tab === 'list' && view.on ? 'pl cx-page' : 'cx-page'}`}>
      <PageHeader
        eyebrow={t`Investments · ${{ name: view.round.name }}`}
        title={t`Capex plan ${{ fiscal_year: view.round.fiscal_year }}`}
        sub={
          <>
            {view.on ? (
              <>
                {plural({ count: lines.length }, { one: '# investment', other: '# investments' })} ·{' '}
                {t`${{ amount: display(planned ?? '0') }} planned`} · {t`${{ amount: display(confirmed ?? '0') }} confirmed`}
                {view.settings.project_threshold &&
                  ` · ${t`large project from ${{ project_threshold: detail(view.settings.project_threshold) }}`}`}
              </>
            ) : (
              t`Not planned in this round`
            )}
            {saving && <span className="pg-saving"> · {t`Saving…`}</span>}
          </>
        }
        actions={
          view.on &&
          view.items.length > 0 && (
            <a
              className="su-btn"
              href={`/api/rounds/${encodeURIComponent(version)}/capex/export.xlsx`}
              download
              title={t`The investments you see, with their cash out, as an Excel workbook`}
            >
              {t`Export`}
            </a>
          )
        }
        tabs={
          view.on && (
            <div className="seg" role="tablist" aria-label={t`Investments`}>
              {tabs.map(([value, label]) => (
                <button key={value} type="button" role="tab" aria-selected={tab === value} onClick={() => leave(() => setTab(value))}>
                  {label}
                </button>
              ))}
            </div>
          )
        }
      />

      {!view.on && (
        <div className="su-card empty-state">
          <h3>{t`No capex planning in this round`}</h3>
          <p className="su-hint">
            {me.is_controller ? t`Turn it on in Setup, step 7.` : t`The controller turns it on in the round’s setup.`}
          </p>
        </div>
      )}
      {view.on && view.lock_reason && (
        <div className="su-note pl-note">
          <strong>{t`Read only:`}</strong> {view.lock_reason}.
        </div>
      )}
      {message && <div className={`su-note ${message.kind} pl-note`}>{message.text}</div>}

      {view.on && tab === 'list' && (
        <>
          <CapexTakenOver
            version={version}
            locked={view.lock_reason !== null}
            onKept={() => void run(() => api.capex(version))}
            onError={(text) => setMessage(text ? { kind: 'error', text } : null)}
          />
          <FilterBar>
            <FilterSearch value={query} onChange={setQuery} placeholder={t`Search investments`} label={t`Search investments`} />
            <Select
              variant="compact"
              label={t`Cost center`}
              value={costCenter}
              searchable
              onChange={setCostCenter}
              options={[
                { value: ALL, label: t`All cost centers` },
                ...view.cost_centers.map((c) => ({
                  value: c.code,
                  label: `${c.code} ${c.name}`,
                  hint: c.can_write ? undefined : t`read only`,
                })),
              ]}
            />
            <Select
              variant="compact"
              label={t`Priority`}
              value={priority}
              onChange={setPriority}
              options={[{ value: ALL, label: t`All priorities` }, ...['1', '2', '3'].map((p) => ({ value: p, label: t`Priority ${p}` }))]}
            />
            <Select
              variant="compact"
              label={t`Confirmation`}
              value={status}
              onChange={setStatus}
              options={[
                { value: ALL, label: t`Any confirmation` },
                ...(['open', 'confirmed', 'declined'] as const).map((s) => ({ value: s, label: STATUS_TEXT[s] })),
              ]}
            />
            <Select
              variant="compact"
              label={t`Type`}
              value={type}
              onChange={setType}
              options={[{ value: ALL, label: t`All types` }, ...view.types.map((x) => ({ value: x.code, label: x.name, hint: x.code }))]}
            />
            {view.confirms && (
              <label className={`cx-waiting-toggle${waiting ? ' on' : ''}`}>
                <input type="checkbox" checked={waiting} onChange={(e) => setWaiting(e.target.checked)} />
                {t`To confirm`} <b>{toConfirm}</b>
              </label>
            )}
            <span className="cp-grow" />
            {!locked && <UndoButtons undo={{ undoStack, redoStack, step }} saving={saving} />}
            <SheetScale />
            {!locked && writable.length > 0 && (
              <button type="button" className="su-btn" onClick={() => void addProject()}>
                {t`+ Large project`}
              </button>
            )}
          </FilterBar>

          {/* The selection's actions and questions have a place of their own, so the list stays put. */}
          <div className="cx-slot">
            {chosen.length > 0 && !ask && (
              <div className="su-note info cx-selection">
                <strong>{plural({ count: chosen.length }, { one: '# selected', other: '# selected' })}</strong>
                {canDecide && (
                  <>
                    <button
                      type="button"
                      className="su-btn primary"
                      onClick={() =>
                        void decide(
                          chosen.map((i) => i.item_id),
                          'confirmed',
                          null,
                        )
                      }
                    >
                      {t`Confirm`}
                    </button>
                    <button
                      type="button"
                      className="su-btn"
                      onClick={() => setAsk({ kind: 'decline', ids: chosen.map((i) => i.item_id), reason: '' })}
                    >
                      {t`Decline`}
                    </button>
                    <button
                      type="button"
                      className="su-btn ghost"
                      onClick={() =>
                        void decide(
                          chosen.map((i) => i.item_id),
                          'open',
                          null,
                        )
                      }
                    >
                      {t`Reopen`}
                    </button>
                  </>
                )}
                {canDelete && (
                  <button
                    type="button"
                    className="su-btn ghost danger"
                    onClick={() => setAsk({ kind: 'delete', ids: chosen.map((i) => i.item_id), reason: '' })}
                  >
                    {t`Delete`}
                  </button>
                )}
                <button type="button" className="nt-link" onClick={() => setSelected(new Set())}>
                  {t`Clear`}
                </button>
              </div>
            )}

            {ask && (
              <div className={`su-note ${ask.kind === 'delete' ? 'warn' : 'info'} cx-selection`}>
                <strong>{askText(ask.kind, asked)}</strong>
                {ask.kind === 'decline' && (
                  <input
                    maxLength={FIELD.comment}
                    className="su-input cx-reason"
                    autoFocus
                    placeholder={t`Reason`}
                    aria-label={t`Reason for declining`}
                    value={ask.reason}
                    onChange={(e) => setAsk({ ...ask, reason: e.target.value })}
                  />
                )}
                <button
                  type="button"
                  className={`su-btn ${ask.kind === 'delete' ? 'danger' : 'primary'}`}
                  disabled={ask.kind === 'decline' && !ask.reason.trim()}
                  onClick={() => {
                    const { kind, ids, reason } = ask
                    setAsk(null)
                    if (kind === 'decline') void decide(ids, 'declined', reason)
                    else
                      void run(
                        () => api.capexDelete(version, ids),
                        plural({ count: ids.length }, { one: 'Investment deleted.', other: '# investments deleted.' }),
                      ).then(() => setSelected(new Set()))
                  }}
                >
                  {ask.kind === 'delete' ? t`Delete` : t`Decline`}
                </button>
                <button type="button" className="su-btn ghost" onClick={() => setAsk(null)}>
                  {t`Cancel`}
                </button>
              </div>
            )}
          </div>

          <CapexList
            view={view}
            items={shown}
            locked={locked}
            selected={selected}
            onSelect={setSelected}
            defaultCostCenter={defaultCostCenter}
            actions={{
              save,
              openMenu: (item, anchor) => setMenu({ item, anchor, kind: 'row' }),
              openStatus: (item, anchor) => setMenu({ item, anchor, kind: 'status' }),
              openCashOut: setCashFor,
              openNotes: (item) => setNotesFor({ item, thread: null }),
              error: (text) => setMessage({ kind: 'error', text }),
            }}
          />
        </>
      )}
      {view.on && tab === 'overview' && (
        <CapexOverview
          key={JSON.stringify(view.items.map((i) => [i.item_id, i.row_version]))}
          version={version}
          onWaiting={() => {
            setWaiting(true)
            setTab('list')
          }}
        />
      )}
      {view.on && tab === 'types' && <CapexTypes onSaved={load} />}

      {menu && (
        <Select
          key={menu.kind}
          label={
            menu.kind === 'row'
              ? t`Actions for ${{ name: menu.item.name }}`
              : menu.kind === 'move'
                ? t`Move ${{ name: menu.item.name }} into a large project`
                : t`Confirmation of ${{ name: menu.item.name }}`
          }
          anchor={menu.anchor}
          value=""
          searchable={menu.kind === 'move' ? undefined : false}
          options={
            menu.kind === 'row'
              ? rowOptions(menu.item)
              : menu.kind === 'move'
                ? projectsFor(menu.item).map((p) => ({ value: String(p.item_id), label: p.name }))
                : statusOptions(menu.item)
          }
          onClose={() => setMenu(null)}
          onChange={(value) => {
            if (menu.kind === 'row') onRowMenu(menu.item, value)
            else if (menu.kind === 'status') onStatusMenu(menu.item, value)
            else {
              setMenu(null)
              void run(
                () => api.capexMove(version, menu.item.item_id, Number(value)),
                t`${{ name: menu.item.name }} moved into the large project.`,
              )
            }
          }}
        />
      )}
      {cashFor && (
        <CapexCashOut
          view={view}
          item={byId.get(cashFor.item_id) ?? cashFor}
          readOnly={locked || !cashFor.can_write}
          onSave={async (periods) => {
            const next = await api.capexCashOut(version, cashFor.item_id, periods)
            setView(next)
            if (next.batch_id) {
              setUndoStack((s) => [...s, next.batch_id!])
              setRedoStack([])
            }
          }}
          onClose={() => setCashFor(null)}
        />
      )}
      {notesOpen && (
        <NotesPanel
          display="dialog"
          notepad={false}
          version={version}
          line={{ module: 'capex', investment: notesOpen.item.item_id, cost_center: notesOpen.item.cost_center_code }}
          title={`${notesOpen.item.item_id} · ${notesOpen.item.name}`}
          sub={`${notesOpen.item.cost_center_code} ${notesOpen.item.cost_center_name} · ${STATUS_TEXT[notesOpen.item.status]}${notesOpen.item.status_by ? ` ${t`by ${{ status_by: notesOpen.item.status_by }}`}` : ''}`}
          focusThread={notesOpen.thread}
          onChanged={load}
          onClose={() => {
            setNotesFor(null)
            onFocused?.()
          }}
        />
      )}
    </div>
  )
}

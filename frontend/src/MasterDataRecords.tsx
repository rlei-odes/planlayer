import { useCallback, useEffect, useState } from 'react'
import { useBusy } from './busy'
import ConfirmButton from './ConfirmButton'
import { useLatest } from './latest'
import { api, type MemberDataset, type MemberRow, errorText } from './api'
import FilterBar, { FilterSearch } from './FilterBar'
import Select, { type Option } from './Select'
import { FIELD } from './limits'
import { type Note, DAY } from './masterData'

// Master data: the member tree with manual members and local overrides, which also builds master
// data from scratch (ADR 0012).

const DIMENSIONS: Option<MemberDataset>[] = [
  { value: 'cost_centers', label: 'Cost centers' },
  { value: 'accounts', label: 'Accounts' },
  { value: 'entities', label: 'Entities' },
  { value: 'work_centers', label: 'Work centers' },
  { value: 'activity_types', label: 'Activity types' },
  { value: 'staff_types', label: 'Staff types' },
  { value: 'staff_categories', label: 'Staff categories' },
]

const ATTRIBUTE_HEAD: Partial<Record<MemberDataset, string>> = {
  accounts: 'Type',
  cost_centers: 'Entity · owner',
  work_centers: 'Cost center',
  activity_types: 'Credited account',
  staff_types: 'Kind',
}

function attributes(dataset: MemberDataset, r: MemberRow): string {
  switch (dataset) {
    case 'accounts':
      return r.account_type ?? ''
    case 'work_centers':
      return r.cost_center_code ?? ''
    case 'activity_types':
      return [r.account_code, r.variable_account_code && `variable: ${r.variable_account_code}`].filter(Boolean).join(' · ')
    case 'staff_types':
      return r.external ? 'external (contract % optional)' : 'internal'
    case 'staff_categories':
      return ''

    default:
      return [r.entity_code, r.owner].filter(Boolean).join(' · ')
  }
}

const BLANK = {
  code: '',
  name: '',
  parent: '',
  is_group: false,
  entity_code: '',
  owner: '',
  account_type: '',
  cost_center_code: '',
  account_code: '',
  external: false,
}

export default function Records() {
  const [dataset, setDataset] = useState<MemberDataset>('cost_centers')
  // Rows with the dataset they are of: another dataset's stay out of view (and out of reach of
  // the edits, which name the dataset) while the chosen one loads.
  const [loaded, setLoaded] = useState<{ dataset: MemberDataset; rows: MemberRow[] } | null>(null)
  const rows = loaded?.dataset === dataset ? loaded.rows : []
  const latest = useLatest()
  const [note, setNote] = useState<Note | null>(null)
  const [query, setQuery] = useState('')
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<{ code: string; name: string } | null>(null)
  const [draft, setDraft] = useState(BLANK)

  const load = useCallback(() => {
    latest(api.members(dataset)).then(
      (found) => setLoaded({ dataset, rows: found }),
      (e: unknown) => setNote({ kind: 'error', text: errorText(e) }),
    )
  }, [dataset, latest])
  useEffect(load, [load])

  const { lock } = useBusy()
  const run = async (task: () => Promise<unknown>, done?: string) =>
    (await lock(async () => {
      try {
        await task()
        setNote(done ? { kind: 'ok', text: done } : null)
        load()
        return true
      } catch (e) {
        setNote({ kind: 'error', text: errorText(e) })
        return false
      }
    })) ?? false

  const tree = dataset === 'cost_centers' || dataset === 'accounts'
  const groups = rows.filter((r) => r.is_group)
  const parentOptions = (except?: string): Option[] => [
    { value: '', label: '(top level)' },
    ...groups.filter((g) => g.code !== except).map((g) => ({ value: g.code, label: g.name, hint: g.code, depth: g.depth })),
  ]
  const q = query.trim().toLowerCase()
  const shown = q ? rows.filter((r) => `${r.code} ${r.name} ${r.owner ?? ''}`.toLowerCase().includes(q)) : rows
  const manual = rows.filter((r) => r.origin === 'manual').length
  const changed = rows.filter((r) => r.renamed || r.moved).length

  return (
    <div className="su-col">
      <FilterBar>
        <div className="seg" role="group" aria-label="Dimension">
          {DIMENSIONS.map((d) => (
            <button
              key={d.value}
              type="button"
              aria-pressed={dataset === d.value}
              onClick={() => {
                setDataset(d.value)
                setQuery('')
                setEditing(null)
              }}
            >
              {d.label}
            </button>
          ))}
        </div>
        <FilterSearch value={query} onChange={setQuery} placeholder="Filter by code, name or owner" label="Filter members" />
        <span className="ink-3 md-counts">
          {rows.length} members · {manual} entered here · {changed} changed here
        </span>
        <button type="button" className="su-btn primary" onClick={() => setAdding((a) => !a)}>
          Add member
        </button>
      </FilterBar>

      {adding && (
        <form
          className="su-card md-add"
          onSubmit={(e) => {
            e.preventDefault()
            void run(
              () =>
                api.addMember(dataset, {
                  code: draft.code,
                  name: draft.name,
                  parent: draft.parent || null,
                  is_group: draft.is_group,
                  entity_code: draft.entity_code || null,
                  owner: draft.owner || null,
                  account_type: draft.account_type || null,
                  cost_center_code: draft.cost_center_code || null,
                  account_code: draft.account_code || null,
                  external: dataset === 'staff_types' ? draft.external : null,
                }),
              `${draft.code} added.`,
            ).then((ok) => ok && setDraft({ ...draft, code: '', name: '' }))
          }}
        >
          <h3>New member</h3>
          <div className="su-row md-add-row">
            <label className="su-field">
              Code
              <input
                maxLength={FIELD.code}
                className="su-input md-w-code"
                value={draft.code}
                onChange={(e) => setDraft({ ...draft, code: e.target.value })}
                required
              />
            </label>
            <label className="su-field md-grow">
              Name
              <input
                maxLength={FIELD.title}
                className="su-input"
                value={draft.name}
                onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                required
              />
            </label>
            {tree && (
              <div className="su-field md-w-parent">
                Parent
                <Select value={draft.parent} options={parentOptions()} onChange={(v) => setDraft({ ...draft, parent: v })} label="Parent" />
              </div>
            )}
            {dataset === 'cost_centers' && (
              <>
                <label className="su-field">
                  Entity
                  <input
                    maxLength={FIELD.code}
                    className="su-input md-w-code"
                    value={draft.entity_code}
                    onChange={(e) => setDraft({ ...draft, entity_code: e.target.value })}
                  />
                </label>
                <label className="su-field md-grow">
                  Owner (e-mail)
                  <input
                    maxLength={FIELD.email}
                    className="su-input"
                    value={draft.owner}
                    onChange={(e) => setDraft({ ...draft, owner: e.target.value })}
                  />
                </label>
              </>
            )}
            {dataset === 'work_centers' && (
              <label className="su-field">
                Cost center
                <input
                  maxLength={FIELD.code}
                  className="su-input md-w-code"
                  value={draft.cost_center_code}
                  onChange={(e) => setDraft({ ...draft, cost_center_code: e.target.value })}
                />
              </label>
            )}
            {dataset === 'activity_types' && (
              <label className="su-field">
                Credited account
                <input
                  maxLength={FIELD.code}
                  className="su-input md-w-code"
                  value={draft.account_code}
                  onChange={(e) => setDraft({ ...draft, account_code: e.target.value })}
                />
              </label>
            )}
            {dataset === 'accounts' && (
              <div className="su-field md-w-parent">
                Type
                <Select
                  value={draft.account_type}
                  options={[
                    { value: '', label: 'none' },
                    { value: 'cost', label: 'cost' },
                    { value: 'revenue', label: 'revenue' },
                  ]}
                  onChange={(v) => setDraft({ ...draft, account_type: v })}
                  label="Account type"
                />
              </div>
            )}
          </div>
          <div className="su-row md-add-foot">
            {dataset === 'staff_types' && (
              <label className="md-check">
                <input type="checkbox" checked={draft.external} onChange={(e) => setDraft({ ...draft, external: e.target.checked })} />
                External staff, e.g. freelancers: the contract percentage is optional
              </label>
            )}
            {tree && (
              <label className="md-check">
                <input type="checkbox" checked={draft.is_group} onChange={(e) => setDraft({ ...draft, is_group: e.target.checked })} />A
                group: holds other members
              </label>
            )}
            <span className="md-grow" />
            <button type="button" className="su-btn ghost" onClick={() => setAdding(false)}>
              Cancel
            </button>
            <button type="submit" className="su-btn primary">
              Add member
            </button>
          </div>
        </form>
      )}

      {note && <div className={`su-note ${note.kind}`}>{note.text}</div>}

      <div className="tbl-card">
        <div className="tbl-scroll">
          <table className="tbl">
            <thead>
              <tr>
                <th>Member</th>
                <th>Origin</th>
                {tree && <th>Parent</th>}
                <th>{ATTRIBUTE_HEAD[dataset] ?? ''}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.code} className={r.is_group ? 'node' : undefined}>
                  <td style={{ paddingLeft: 14 + (q ? 0 : r.depth * 18) }}>
                    {editing?.code === r.code ? (
                      <form
                        className="md-rename"
                        onSubmit={(e) => {
                          e.preventDefault()
                          void run(() => api.changeMember(dataset, r.code, { name: editing.name }), `${r.code} renamed.`).then(
                            (ok) => ok && setEditing(null),
                          )
                        }}
                      >
                        <span className="code">{r.code}</span>
                        <input
                          maxLength={FIELD.title}
                          className="su-input"
                          value={editing.name}
                          onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                          onKeyDown={(e) => e.key === 'Escape' && setEditing(null)}
                          aria-label={`New name of ${r.code}`}
                          autoFocus
                        />
                        <button type="submit" className="su-btn primary sm">
                          Save
                        </button>
                        <button type="button" className="su-btn ghost sm" onClick={() => setEditing(null)}>
                          Cancel
                        </button>
                      </form>
                    ) : (
                      <span>
                        <span className="code">{r.code}</span>
                        {r.name}
                        {r.renamed && <span className="md-was"> was “{r.source_name}”</span>}
                      </span>
                    )}
                  </td>
                  <td>
                    <span className="btn-row md-left">
                      <span className={`su-pill ${r.origin === 'manual' ? 'submitted' : 'neutral'}`}>
                        {r.origin === 'manual' ? 'Entered here' : 'Source'}
                      </span>
                      {(r.renamed || r.moved) && <span className="su-pill in_progress">Changed here</span>}
                      {!r.offered && (
                        <span
                          className="su-pill neutral"
                          title="One of Planlayer’s seeded staff types. The source delivers its own, and nothing uses this one, so it is not offered."
                        >
                          Not offered
                        </span>
                      )}
                      {r.missing_since && (
                        <span
                          className="su-pill overdue"
                          title={`The source hasn’t delivered it since the sync of ${DAY.format(new Date(r.missing_since))}`}
                        >
                          No longer delivered
                        </span>
                      )}
                    </span>
                  </td>
                  {tree && (
                    <td className="md-parent">
                      <Select
                        variant="compact"
                        value={r.parent ?? ''}
                        label={`Parent of ${r.code}`}
                        options={parentOptions(r.code)}
                        searchable
                        onChange={(v) => void run(() => api.changeMember(dataset, r.code, { parent: v || null }), `${r.code} moved.`)}
                      />
                      {r.moved && <span className="md-was">source: {r.source_parent ?? 'top level'}</span>}
                    </td>
                  )}
                  <td className="muted">{attributes(dataset, r)}</td>
                  <td className="right">
                    <span className="btn-row">
                      <button type="button" className="su-btn ghost sm" onClick={() => setEditing({ code: r.code, name: r.name })}>
                        Rename
                      </button>
                      {(r.renamed || r.moved) && (
                        <button
                          type="button"
                          className="su-btn ghost sm"
                          onClick={() => void run(() => api.resetMember(dataset, r.code), `${r.code} follows the source again.`)}
                        >
                          Back to source
                        </button>
                      )}
                      {r.origin === 'manual' && (
                        <ConfirmButton
                          label="Delete"
                          confirmLabel={`Delete ${r.code}`}
                          className="su-btn ghost sm danger"
                          onConfirm={() => run(() => api.deleteMember(dataset, r.code), `${r.code} deleted.`)}
                        />
                      )}
                    </span>
                  </td>
                </tr>
              ))}
              {shown.length === 0 && (
                <tr>
                  <td colSpan={5} className="st-empty">
                    {rows.length === 0 ? 'No members yet: sync them from the source, or add them here.' : `Nothing matches “${query}”.`}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

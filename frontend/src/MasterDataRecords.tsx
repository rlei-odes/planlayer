import { plural, t } from '@lingui/core/macro'
import { number } from './amounts'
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
  { value: 'cost_centers', label: t`Cost centers` },
  { value: 'accounts', label: t`Accounts` },
  { value: 'entities', label: t`Entities` },
  { value: 'work_centers', label: t`Work centers` },
  { value: 'activity_types', label: t`Activity types` },
  { value: 'staff_types', label: t`Staff types` },
  { value: 'staff_categories', label: t`Staff categories` },
]

const ATTRIBUTE_HEAD: Partial<Record<MemberDataset, string>> = {
  accounts: t`Type`,
  cost_centers: 'Entity · owner',
  work_centers: t`Cost center`,
  activity_types: t`Credited account`,
  staff_types: t`Kind`,
}

function attributes(dataset: MemberDataset, r: MemberRow): string {
  switch (dataset) {
    case 'accounts':
      return r.account_type ?? ''
    case 'work_centers':
      return r.cost_center_code ?? ''
    case 'activity_types':
      return [r.account_code, r.variable_account_code && t`variable: ${{ account: r.variable_account_code }}`].filter(Boolean).join(' · ')
    case 'staff_types':
      return r.external ? t`external (contract % optional)` : t`internal`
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
    { value: '', label: t`(top level)` },
    ...groups.filter((g) => g.code !== except).map((g) => ({ value: g.code, label: g.name, hint: g.code, depth: g.depth })),
  ]
  const q = query.trim().toLowerCase()
  const shown = q ? rows.filter((r) => `${r.code} ${r.name} ${r.owner ?? ''}`.toLowerCase().includes(q)) : rows
  const manual = rows.filter((r) => r.origin === 'manual').length
  const changed = rows.filter((r) => r.renamed || r.moved).length

  return (
    <div className="su-col">
      <FilterBar>
        <div className="seg" role="group" aria-label={t`Dimension`}>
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
        <FilterSearch value={query} onChange={setQuery} placeholder={t`Filter by code, name or owner`} label={t`Filter members`} />
        <span className="ink-3 md-counts">
          {[
            plural(
              { count: rows.length },
              { one: `${{ number: number(rows.length) }} member`, other: `${{ number: number(rows.length) }} members` },
            ),
            plural(manual, { one: '# entered here', other: '# entered here' }),
            plural(changed, { one: '# changed here', other: '# changed here' }),
          ].join(' · ')}
        </span>
        <button type="button" className="su-btn primary" onClick={() => setAdding((a) => !a)}>
          {t`Add member`}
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
              t`${{ code: draft.code }} added.`,
            ).then((ok) => ok && setDraft({ ...draft, code: '', name: '' }))
          }}
        >
          <h3>{t`New member`}</h3>
          <div className="su-row md-add-row">
            <label className="su-field">
              {t`Code`}
              <input
                maxLength={FIELD.code}
                className="su-input md-w-code"
                value={draft.code}
                onChange={(e) => setDraft({ ...draft, code: e.target.value })}
                required
              />
            </label>
            <label className="su-field md-grow">
              {t`Name`}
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
                {t`Parent`}
                <Select
                  value={draft.parent}
                  options={parentOptions()}
                  onChange={(v) => setDraft({ ...draft, parent: v })}
                  label={t`Parent`}
                />
              </div>
            )}
            {dataset === 'cost_centers' && (
              <>
                <label className="su-field">
                  {t`Entity`}
                  <input
                    maxLength={FIELD.code}
                    className="su-input md-w-code"
                    value={draft.entity_code}
                    onChange={(e) => setDraft({ ...draft, entity_code: e.target.value })}
                  />
                </label>
                <label className="su-field md-grow">
                  {t`Owner (e-mail)`}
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
                {t`Cost center`}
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
                {t`Credited account`}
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
                {t`Type`}
                <Select
                  value={draft.account_type}
                  options={[
                    { value: '', label: t`none` },
                    { value: 'cost', label: t`cost` },
                    { value: 'revenue', label: t`revenue` },
                  ]}
                  onChange={(v) => setDraft({ ...draft, account_type: v })}
                  label={t`Account type`}
                />
              </div>
            )}
          </div>
          <div className="su-row md-add-foot">
            {dataset === 'staff_types' && (
              <label className="md-check">
                <input type="checkbox" checked={draft.external} onChange={(e) => setDraft({ ...draft, external: e.target.checked })} />
                {t`External staff, e.g. freelancers: the contract percentage is optional`}
              </label>
            )}
            {tree && (
              <label className="md-check">
                <input type="checkbox" checked={draft.is_group} onChange={(e) => setDraft({ ...draft, is_group: e.target.checked })} />
                {t`A group: holds other members`}
              </label>
            )}
            <span className="md-grow" />
            <button type="button" className="su-btn ghost" onClick={() => setAdding(false)}>
              {t`Cancel`}
            </button>
            <button type="submit" className="su-btn primary">
              {t`Add member`}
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
                <th>{t`Member`}</th>
                <th>{t`Origin`}</th>
                {tree && <th>{t`Parent`}</th>}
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
                          void run(() => api.changeMember(dataset, r.code, { name: editing.name }), t`${{ code: r.code }} renamed.`).then(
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
                          aria-label={t`New name of ${{ code: r.code }}`}
                          autoFocus
                        />
                        <button type="submit" className="su-btn primary sm">
                          {t`Save`}
                        </button>
                        <button type="button" className="su-btn ghost sm" onClick={() => setEditing(null)}>
                          {t`Cancel`}
                        </button>
                      </form>
                    ) : (
                      <span>
                        <span className="code">{r.code}</span>
                        {r.name}
                        {r.renamed && <span className="md-was"> {t`was “${{ name: r.source_name ?? '' }}”`}</span>}
                      </span>
                    )}
                  </td>
                  <td>
                    <span className="btn-row md-left">
                      <span className={`su-pill ${r.origin === 'manual' ? 'submitted' : 'neutral'}`}>
                        {r.origin === 'manual' ? t`Entered here` : t`Source`}
                      </span>
                      {(r.renamed || r.moved) && <span className="su-pill in_progress">{t`Changed here`}</span>}
                      {!r.offered && (
                        <span className="su-pill neutral" title={t`Seeded staff type, not in use.`}>
                          {t`Not offered`}
                        </span>
                      )}
                      {r.missing_since && (
                        <span
                          className="su-pill overdue"
                          title={t`The source hasn’t delivered it since the sync of ${{ missing_since: DAY.format(new Date(r.missing_since)) }}`}
                        >
                          {t`No longer delivered`}
                        </span>
                      )}
                    </span>
                  </td>
                  {tree && (
                    <td className="md-parent">
                      <Select
                        variant="compact"
                        value={r.parent ?? ''}
                        label={t`Parent of ${{ code: r.code }}`}
                        options={parentOptions(r.code)}
                        searchable
                        onChange={(v) =>
                          void run(() => api.changeMember(dataset, r.code, { parent: v || null }), t`${{ code: r.code }} moved.`)
                        }
                      />
                      {r.moved && (
                        <span className="md-was">{r.source_parent ? t`source: ${{ parent: r.source_parent }}` : t`source: top level`}</span>
                      )}
                    </td>
                  )}
                  <td className="muted">{attributes(dataset, r)}</td>
                  <td className="right">
                    <span className="btn-row">
                      <button type="button" className="su-btn ghost sm" onClick={() => setEditing({ code: r.code, name: r.name })}>
                        {t`Rename`}
                      </button>
                      {(r.renamed || r.moved) && (
                        <button
                          type="button"
                          className="su-btn ghost sm"
                          onClick={() => void run(() => api.resetMember(dataset, r.code), t`${{ code: r.code }} follows the source again.`)}
                        >
                          {t`Back to source`}
                        </button>
                      )}
                      {r.origin === 'manual' && (
                        <ConfirmButton
                          label={t`Delete`}
                          confirmLabel={t`Delete ${{ code: r.code }}`}
                          className="su-btn ghost sm danger"
                          onConfirm={() => run(() => api.deleteMember(dataset, r.code), t`${{ code: r.code }} deleted.`)}
                        />
                      )}
                    </span>
                  </td>
                </tr>
              ))}
              {shown.length === 0 && (
                <tr>
                  <td colSpan={5} className="st-empty">
                    {rows.length === 0 ? t`No members yet: sync them from the source, or add them here.` : t`Nothing matches “${query}”.`}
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

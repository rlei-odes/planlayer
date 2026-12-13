import { useCallback, useEffect, useState } from 'react'
import { api, type Responsibilities, type Responsibility, type Version, errorText } from './api'
import FilterBar, { FilterSearch } from './FilterBar'
import PageHeader from './PageHeader'
import Select, { type Option } from './Select'
import RoundPrep, { type PrepPage } from './RoundPrep'
import SalesResponsibilities from './ResponsibilitiesSales'

// Responsibilities (ADR 0009), for the controller: per cost center the owner matched from the
// source and the planner it gives, which the controller can override; deputies on cost centers
// and nodes; capacity planners (ADR 0013); approvers on nodes. Sales planners and approvers per
// entity on their own tab (ADR 0043).

const TABS = [
  ['cost_centers', 'Cost centers'],
  ['sales', 'Sales'],
] as const
const MATCHED = '__matched__'
const NOBODY = '__nobody__'
type Note = { kind: 'ok' | 'error'; text: string }

export default function ResponsibilitiesPage({
  rounds,
  onGo,
  onRoundsChanged,
}: {
  rounds: Version[]
  onGo: (round: string, page: PrepPage) => void
  onRoundsChanged: () => void
}) {
  const [data, setData] = useState<Responsibilities | null>(null)
  const [note, setNote] = useState<Note | null>(null)
  const [query, setQuery] = useState('')
  const [tab, setTab] = useState<'cost_centers' | 'sales'>('cost_centers')

  const load = useCallback(() => {
    api.responsibilities().then(setData, (e: unknown) => setNote({ kind: 'error', text: errorText(e) }))
  }, [])

  useEffect(load, [load])

  async function run(task: () => Promise<unknown>, done: string) {
    try {
      await task()
      setNote({ kind: 'ok', text: done })
      load()
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    }
  }

  if (!data) return note ? <div className="su-note error">{note.text}</div> : null

  function setPlanner(row: Responsibility, choice: string) {
    if (choice === MATCHED) void run(() => api.clearOwner(row.code), `${row.code} is planned by its owner from the source again.`)
    else
      void run(
        () => api.setOwner(row.code, choice === NOBODY ? null : choice),
        choice === NOBODY ? `${row.code} has no planner now.` : `${choice} plans ${row.code}.`,
      )
  }

  const plannerValue = (row: Responsibility) => (!row.overridden ? MATCHED : (row.planner ?? NOBODY))
  const plannerOptions = (row: Responsibility): Option[] => [
    { value: MATCHED, label: row.matched ?? 'nobody', hint: 'from the source' },
    { value: NOBODY, label: 'nobody' },
    ...data.users.map((u) => ({ value: u, label: u })),
  ]
  const q = query.trim().toLowerCase()
  const shown = q
    ? data.rows.filter((r) =>
        [r.code, r.name, r.owner, r.planner, ...r.deputies, ...r.capacity_planners, ...r.approvers].join(' ').toLowerCase().includes(q),
      )
    : data.rows
  const overrides = data.rows.filter((r) => r.overridden).length

  return (
    <div className="su rs">
      <PageHeader
        eyebrow="Responsibilities"
        title="Who plans and who approves"
        sub="Owners come from the source and plan their cost centers. Overrides, deputies, capacity planners and approvers are kept here, and who plans and approves each entity's sales."
        tabs={
          <div className="seg" role="tablist" aria-label="Responsibilities">
            {TABS.map(([value, label]) => (
              <button
                key={value}
                type="button"
                role="tab"
                aria-selected={tab === value}
                onClick={() => {
                  setTab(value)
                  setNote(null)
                }}
              >
                {label}
              </button>
            ))}
          </div>
        }
      />

      {data.unmatched_owners.length > 0 && (
        <div className="su-note warn rs-gap">
          <strong>Owners without a user:</strong> {data.unmatched_owners.join(', ')}. Their cost centers have no planner until a user exists
          or you choose one below.
        </div>
      )}
      {note && <div className={`su-note ${note.kind} rs-gap`}>{note.text}</div>}
      {/* Responsibilities are the last check before a round opens: it opens from here too. */}
      {rounds
        .filter((r) => r.status === 'setup')
        .map((r) => (
          <div key={r.code} className="rs-gap">
            <RoundPrep
              round={r}
              here="responsibilities"
              unplanned={data.rows.filter((x) => x.kind === 'cost_center' && !x.planner).length}
              onGo={onGo}
              onOpened={() => {
                onRoundsChanged()
                setNote({ kind: 'ok', text: `${r.name} is open: planners can enter values.` })
              }}
            />
          </div>
        ))}

      {tab === 'sales' ? (
        <SalesResponsibilities users={data.users} />
      ) : (
        <>
          <FilterBar>
            <FilterSearch value={query} onChange={setQuery} placeholder="Filter by cost center or person" label="Filter" />
            <span className="ink-3 md-counts">
              {overrides} planner override{overrides === 1 ? '' : 's'}
            </span>
          </FilterBar>

          <div className="tbl-card">
            <div className="tbl-scroll">
              <table className="tbl">
                <thead>
                  <tr>
                    <th>Cost center · owner in the source</th>
                    <th>Planner</th>
                    <th>Deputies</th>
                    <th title="Plan the hours and rates of productive cost centers, not their costs">Capacity planners</th>
                    <th>Approvers</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((row) => (
                    <tr key={row.code} className={row.kind === 'node' ? 'node' : undefined}>
                      <td style={{ paddingLeft: 14 + (q ? 0 : row.depth * 18) }}>
                        {row.kind === 'cost_center' ? (
                          <div className="st-cc">
                            <span>
                              <span className="code">{row.code}</span>
                              {row.name}
                            </span>
                            <span className="st-owner">{row.owner ?? 'no owner in the source'}</span>
                          </div>
                        ) : (
                          row.name
                        )}
                      </td>
                      <td>
                        {row.kind === 'cost_center' && (
                          <span className="rs-planner">
                            <Select
                              variant="compact"
                              value={plannerValue(row)}
                              label={`Planner of ${row.code}`}
                              options={plannerOptions(row)}
                              searchable
                              onChange={(v) => setPlanner(row, v)}
                            />
                            {row.overridden && <span className="su-pill in_progress">Override</span>}
                          </span>
                        )}
                      </td>
                      <td>
                        <People
                          people={row.deputies}
                          users={data.users}
                          label={`Add a deputy for ${row.code}`}
                          onAdd={(u) => void run(() => api.addDeputy(row.code, u), `${u} may now plan ${row.code}.`)}
                          onRemove={(u) => void run(() => api.removeDeputy(row.code, u), `${u} no longer plans ${row.code}.`)}
                        />
                      </td>
                      <td>
                        <People
                          people={row.capacity_planners}
                          users={data.users}
                          label={`Add a capacity planner for ${row.code}`}
                          onAdd={(u) =>
                            void run(() => api.addCapacityPlanner(row.code, u), `${u} may now plan the capacity of ${row.code}.`)
                          }
                          onRemove={(u) =>
                            void run(() => api.removeCapacityPlanner(row.code, u), `${u} no longer plans the capacity of ${row.code}.`)
                          }
                        />
                      </td>
                      <td>
                        {row.kind === 'node' && (
                          <People
                            people={row.approvers}
                            users={data.users}
                            label={`Add an approver for ${row.code}`}
                            onAdd={(u) => void run(() => api.addApprover(row.code, u), `${u} approves below ${row.name}.`)}
                            onRemove={(u) => void run(() => api.removeApprover(row.code, u), `${u} no longer approves below ${row.name}.`)}
                          />
                        )}
                      </td>
                    </tr>
                  ))}
                  {shown.length === 0 && (
                    <tr>
                      <td colSpan={5} className="st-empty">
                        Nothing matches “{query}”.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  )
}

export function People(props: {
  people: string[]
  users: string[]
  label: string
  disabled?: boolean
  onAdd: (login: string) => void
  onRemove: (login: string) => void
}) {
  const free = props.users.filter((u) => !props.people.includes(u))
  return (
    <span className="rs-people">
      {props.people.map((p) => (
        <span key={p} className="su-chip">
          {p}
          <button type="button" aria-label={`Remove ${p}`} disabled={props.disabled} onClick={() => props.onRemove(p)}>
            ✕
          </button>
        </span>
      ))}
      <Select
        variant="compact"
        className="rs-add"
        value=""
        display="Add"
        label={props.label}
        icon={<span className="pl-plus">+</span>}
        options={free.map((u) => ({ value: u, label: u }))}
        searchable
        disabled={props.disabled || free.length === 0}
        onChange={props.onAdd}
      />
    </span>
  )
}

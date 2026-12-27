import { plural, t } from '@lingui/core/macro'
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
  ['cost_centers', t`Cost centers`],
  ['sales', t`Sales`],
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
    if (choice === MATCHED)
      void run(() => api.clearOwner(row.code), t`${{ code: row.code }} is planned by its owner from the source again.`)
    else
      void run(
        () => api.setOwner(row.code, choice === NOBODY ? null : choice),
        choice === NOBODY ? t`${{ code: row.code }} has no planner now.` : t`${choice} plans ${{ code: row.code }}.`,
      )
  }

  const plannerValue = (row: Responsibility) => (!row.overridden ? MATCHED : (row.planner ?? NOBODY))
  const plannerOptions = (row: Responsibility): Option[] => [
    { value: MATCHED, label: row.matched ?? t`nobody`, hint: t`from the source` },
    { value: NOBODY, label: t`nobody` },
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
        eyebrow={t`Responsibilities`}
        title={t`Who plans and who approves`}
        sub={t`Planners, deputies and approvers per cost center and entity. Owners come from the source.`}
        tabs={
          <div className="seg" role="tablist" aria-label={t`Responsibilities`}>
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
          <strong>{t`Owners without a user:`}</strong> {data.unmatched_owners.join(', ')}.{' '}
          {t`Their cost centers have no planner until a user exists or you choose one below.`}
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
                setNote({ kind: 'ok', text: t`${{ name: r.name }} is open: planners can enter values.` })
              }}
            />
          </div>
        ))}

      {tab === 'sales' ? (
        <SalesResponsibilities users={data.users} />
      ) : (
        <>
          <FilterBar>
            <FilterSearch value={query} onChange={setQuery} placeholder={t`Filter by cost center or person`} label={t`Filter`} />
            <span className="ink-3 md-counts">{plural(overrides, { one: '# planner override', other: '# planner overrides' })}</span>
          </FilterBar>

          <div className="tbl-card">
            <div className="tbl-scroll">
              <table className="tbl">
                <thead>
                  <tr>
                    <th>{t`Cost center · owner in the source`}</th>
                    <th>{t`Planner`}</th>
                    <th>{t`Deputies`}</th>
                    <th title={t`Plan the hours and rates of productive cost centers, not their costs`}>{t`Capacity planners`}</th>
                    <th>{t`Approvers`}</th>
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
                            <span className="st-owner">{row.owner ?? t`no owner in the source`}</span>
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
                              label={t`Planner of ${{ code: row.code }}`}
                              options={plannerOptions(row)}
                              searchable
                              onChange={(v) => setPlanner(row, v)}
                            />
                            {row.overridden && (
                              <span className="su-pill in_progress">
                                {t({ message: 'Override', comment: 'the planner was set here, against the source' })}
                              </span>
                            )}
                          </span>
                        )}
                      </td>
                      <td>
                        <People
                          people={row.deputies}
                          users={data.users}
                          label={t`Add a deputy for ${{ code: row.code }}`}
                          onAdd={(u) => void run(() => api.addDeputy(row.code, u), t`${u} may now plan ${{ code: row.code }}.`)}
                          onRemove={(u) => void run(() => api.removeDeputy(row.code, u), t`${u} no longer plans ${{ code: row.code }}.`)}
                        />
                      </td>
                      <td>
                        <People
                          people={row.capacity_planners}
                          users={data.users}
                          label={t`Add a capacity planner for ${{ code: row.code }}`}
                          onAdd={(u) =>
                            void run(() => api.addCapacityPlanner(row.code, u), t`${u} may now plan the capacity of ${{ code: row.code }}.`)
                          }
                          onRemove={(u) =>
                            void run(
                              () => api.removeCapacityPlanner(row.code, u),
                              t`${u} no longer plans the capacity of ${{ code: row.code }}.`,
                            )
                          }
                        />
                      </td>
                      <td>
                        {row.kind === 'node' && (
                          <People
                            people={row.approvers}
                            users={data.users}
                            label={t`Add an approver for ${{ code: row.code }}`}
                            onAdd={(u) => void run(() => api.addApprover(row.code, u), t`${u} approves below ${{ name: row.name }}.`)}
                            onRemove={(u) =>
                              void run(() => api.removeApprover(row.code, u), t`${u} no longer approves below ${{ name: row.name }}.`)
                            }
                          />
                        )}
                      </td>
                    </tr>
                  ))}
                  {shown.length === 0 && (
                    <tr>
                      <td colSpan={5} className="st-empty">
                        {t`Nothing matches “${query}”.`}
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
          <button type="button" aria-label={t`Remove ${p}`} disabled={props.disabled} onClick={() => props.onRemove(p)}>
            ✕
          </button>
        </span>
      ))}
      <Select
        variant="compact"
        className="rs-add"
        value=""
        display={t`Add`}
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

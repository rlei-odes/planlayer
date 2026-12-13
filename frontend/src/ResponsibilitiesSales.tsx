import { useCallback, useEffect, useState } from 'react'
import { api, errorText, type SalesResponsibility } from './api'
import { useBusy } from './busy'
import { useLatest } from './latest'
import { People } from './ResponsibilitiesPage'

// Who plans and approves an entity's sales (ADR 0043): sales planners write the entity's sales
// sheet and submit it, together; sales approvers approve or reject it. Controllers do both.

type Kind = 'planners' | 'approvers'
type Note = { kind: 'ok' | 'error'; text: string }

export default function SalesResponsibilities({ users }: { users: string[] }) {
  const [rows, setRows] = useState<SalesResponsibility[] | null>(null)
  const [note, setNote] = useState<Note | null>(null)
  const latest = useLatest()
  const { busy, lock } = useBusy()
  const load = useCallback(() => {
    latest(api.salesResponsibilities()).then(setRows, (e: unknown) => setNote({ kind: 'error', text: errorText(e) }))
  }, [latest])
  useEffect(load, [load])

  function change(entity: string, kind: Kind, login: string, add: boolean) {
    void lock(async () => {
      try {
        await (add ? api.addSalesResponsible(entity, kind, login) : api.removeSalesResponsible(entity, kind, login))
        const role = kind === 'planners' ? 'plans' : 'approves'
        setNote({
          kind: 'ok',
          text: add ? `${login} ${role} the sales of ${entity}.` : `${login} no longer ${role} the sales of ${entity}.`,
        })
        load()
      } catch (e) {
        setNote({ kind: 'error', text: errorText(e) })
      }
    })
  }

  if (!rows) return note ? <div className="su-note error">{note.text}</div> : null
  return (
    <>
      {note && <div className={`su-note ${note.kind} rs-gap`}>{note.text}</div>}
      <div className="tbl-card">
        <div className="tbl-scroll">
          <table className="tbl">
            <thead>
              <tr>
                <th>Entity</th>
                <th title="Write the entity's sales sheet and submit it, together">Sales planners</th>
                <th title="Approve or reject the entity's sales; never someone who plans them">Sales approvers</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.code}>
                  <td>
                    <span className="code">{row.code}</span>
                    {row.name}
                  </td>
                  {(['planners', 'approvers'] as const).map((kind) => (
                    <td key={kind}>
                      <People
                        people={row[kind]}
                        users={users}
                        disabled={busy}
                        label={`Add a sales ${kind === 'planners' ? 'planner' : 'approver'} for ${row.code}`}
                        onAdd={(u) => change(row.code, kind, u, true)}
                        onRemove={(u) => change(row.code, kind, u, false)}
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  )
}

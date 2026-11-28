import { useCallback, useEffect, useState } from 'react'
import { api } from './api'
import type { ConnectionOut } from './schema'

// The settings page's Connections tab (T-14): the three databases Planlayer uses, what each is
// for, whether it answers, and what to change at the server when one is missing or fails. They
// are set by environment variables only: the app store can't be set from inside the app, and
// the warehouse's credentials stay out of the app store and its backups.

const ROLE: Record<ConnectionOut['role'], { label: string; env: string; use: string }> = {
  app: {
    label: 'App store',
    env: 'PLANLAYER_APP_DATABASE_URL',
    use: 'Planlayer’s own data: rounds, plan values, users, settings and the audit.',
  },
  source: {
    label: 'Source',
    env: 'PLANLAYER_SOURCE_DATABASE_URL',
    use: 'Master data and actuals, read through the queries on the Master data page. Read only.',
  },
  output: {
    label: 'Output',
    env: 'PLANLAYER_OUTPUT_DATABASE_URL',
    use: 'Published plan values, for BI and analytics tools to read.',
  },
}

/** What the admin should know or change, from the connections' state. */
function Notes({ rows }: { rows: ConnectionOut[] }) {
  const by = Object.fromEntries(rows.map((c) => [c.role, c])) as Record<ConnectionOut['role'], ConnectionOut>
  const failing = rows.filter((c) => !c.ok)
  const bundled = by.app.bundled
  return (
    <>
      {failing.map((c) => (
        <div key={c.role} className="su-note error fw-gap">
          The {ROLE[c.role].label.toLowerCase()} doesn’t answer. Check <code>{ROLE[c.role].env}</code> in{' '}
          <code>planlayer.env</code> (host, user, password, database), then restart the app.
        </div>
      ))}
      {bundled && (
        <div className="su-note fw-gap">
          The app store runs on the Postgres bundled with Planlayer (host <code>db</code>). Its data lives in the{' '}
          <code>pgdata</code> volume; turn the backup on under Schedules.
        </div>
      )}
      {by.source.shared &&
        (bundled ? (
          <div className="su-note warn fw-gap">
            The source reads the bundled Postgres, which holds no warehouse. Set <code>PLANLAYER_SOURCE_DATABASE_URL</code> to
            your warehouse, or load the source tables into a schema of this database for the queries on Master data to read.
          </div>
        ) : (
          <div className="su-note fw-gap">
            The source reads the app store’s database. That fits when the warehouse views are in it; otherwise set{' '}
            <code>PLANLAYER_SOURCE_DATABASE_URL</code>.
          </div>
        ))}
      {by.output.shared && (
        <div className="su-note fw-gap">
          Published values go to the schema <code>{by.output.schema_name}</code> in the app store’s database. To write them to the
          warehouse, set <code>PLANLAYER_OUTPUT_DATABASE_URL</code>.
        </div>
      )}
    </>
  )
}

/** The app store, the source and the output database, and whether each answers. */
export default function Connections() {
  const [rows, setRows] = useState<ConnectionOut[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const fetchRows = useCallback(() => {
    api.connections().then(setRows, (e: unknown) => setError(e instanceof Error ? e.message : String(e)))
  }, [])
  useEffect(fetchRows, [fetchRows])
  const load = () => {
    setRows(null)
    fetchRows()
  }
  if (error) return <div className="su-note error">{error}</div>
  return (
    <div className="su-card">
      <p className="su-hint">
        Set in <code>planlayer.env</code> at the server; a change takes effect when the app restarts. An unset source or output
        URL uses the app store’s database.
      </p>
      <div className="tbl-card fw-gap">
        <div className="tbl-scroll">
          <table className="tbl cn-table">
            <thead>
              <tr>
                <th>Connection</th>
                <th>Host</th>
                <th>Database</th>
                <th>User</th>
                <th>Schema</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {rows === null && (
                <tr>
                  <td colSpan={6} className="ink-3">
                    Connecting…
                  </td>
                </tr>
              )}
              {rows?.map((c) => (
                <tr key={c.role}>
                  <td title={ROLE[c.role].env}>
                    <strong>{ROLE[c.role].label}</strong>
                    {c.shared && <span className="ink-3"> · the app store’s</span>}
                    <div className="cn-use">{ROLE[c.role].use}</div>
                  </td>
                  <td>
                    <code>
                      {c.host ?? 'local socket'}
                      {c.port ? `:${c.port}` : ''}
                    </code>
                  </td>
                  <td>
                    <code>{c.database}</code>
                  </td>
                  <td>
                    <code>{c.user}</code>
                  </td>
                  <td>
                    <code>{c.schema_name}</code>
                  </td>
                  <td className={c.ok ? 'set-ok' : 'set-fail'}>{c.ok ? `Connected, ${c.server}` : c.error}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {rows && <Notes rows={rows} />}
      <div className="fw-buttons">
        <button type="button" className="su-btn" disabled={rows === null} onClick={load}>
          Check
        </button>
      </div>
    </div>
  )
}

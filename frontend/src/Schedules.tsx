import { useEffect, useState } from 'react'
import { api } from './api'
import type { JobRunOut, ScheduleIn, ScheduleOut, SchedulesOut } from './schema'

// The scheduled sync and backup (ADR 0039), on the settings page: on or off, every day or on
// weekdays, at a time in this browser's time zone; and the latest scheduled runs.

type Job = ScheduleOut['job']
type Note = { kind: 'ok' | 'error'; text: string }

const BROWSER_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone
const WHEN = new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const OUTCOME: Record<NonNullable<JobRunOut['outcome']>, { label: string; pill: string }> = {
  done: { label: 'Done', pill: 'approved' },
  stopped: { label: 'Stopped', pill: 'in_progress' },
  failed: { label: 'Failed', pill: 'overdue' },
}
const JOB: Record<Job, { label: string; hint: string }> = {
  sync: {
    label: 'Sync',
    hint: 'Members and actuals of the default years, as a sync without a filter. It stops and writes nothing when the preview would ask for something: problems, matches to confirm, or a year the source no longer delivers.',
  },
  backup: {
    label: 'Backup',
    hint: 'The app store into the server’s backup directory, keeping the newest backups.',
  },
}

function errorText(e: unknown) {
  return e instanceof Error ? e.message : String(e)
}

function draftOf(s: ScheduleOut): ScheduleIn {
  return { enabled: s.enabled, days: s.days, at: s.at.slice(0, 5), time_zone: s.time_zone }
}

export default function Schedules() {
  const [data, setData] = useState<SchedulesOut | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api.schedules().then(setData, (e: unknown) => setError(errorText(e)))
  }, [])
  if (error) return <div className="su-note error">{error}</div>
  if (!data) return null
  return (
    <>
      {data.schedules.map((s) => (
        <ScheduleCard key={s.job} schedule={s} backupConfigured={data.backup_configured} onSaved={setData} />
      ))}
      <Runs runs={data.runs} />
    </>
  )
}

function ScheduleCard({
  schedule,
  backupConfigured,
  onSaved,
}: {
  schedule: ScheduleOut
  backupConfigured: boolean
  onSaved: (d: SchedulesOut) => void
}) {
  const [draft, setDraft] = useState<ScheduleIn>(() => draftOf(schedule))
  const [note, setNote] = useState<Note | null>(null)
  const [busy, setBusy] = useState(false)
  const saved = draftOf(schedule)
  // Times are kept in a time zone; saving takes this browser's.
  const changed =
    draft.enabled !== saved.enabled ||
    draft.days !== saved.days ||
    draft.at !== saved.at ||
    (draft.enabled && saved.time_zone !== BROWSER_ZONE)
  const unavailable = schedule.job === 'backup' && !backupConfigured
  const job = JOB[schedule.job]

  async function save() {
    setBusy(true)
    try {
      const next = await api.setSchedule(schedule.job, { ...draft, at: `${draft.at}:00`, time_zone: BROWSER_ZONE })
      const mine = next.schedules.find((x) => x.job === schedule.job)
      if (mine) setDraft(draftOf(mine))
      onSaved(next)
      setNote({ kind: 'ok', text: mine?.enabled ? `Saved. Next run ${WHEN.format(new Date(mine.next_due ?? ''))}.` : 'Saved. Off.' })
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="su-card">
      <h3>{job.label}</h3>
      <p className="su-hint">{job.hint}</p>
      {unavailable ? (
        <p className="su-hint">Needs PLANLAYER_BACKUP_DATABASE_URL and PLANLAYER_BACKUP_DIR at the server.</p>
      ) : (
        <div className="sch-row">
          <div className="seg" role="group" aria-label={`${job.label} on or off`}>
            {[true, false].map((on) => (
              <button key={String(on)} type="button" aria-pressed={draft.enabled === on} onClick={() => setDraft({ ...draft, enabled: on })}>
                {on ? 'On' : 'Off'}
              </button>
            ))}
          </div>
          <div className="seg" role="group" aria-label="Days">
            {(['daily', 'weekdays'] as const).map((d) => (
              <button key={d} type="button" disabled={!draft.enabled} aria-pressed={draft.days === d} onClick={() => setDraft({ ...draft, days: d })}>
                {d === 'daily' ? 'Every day' : 'Weekdays'}
              </button>
            ))}
          </div>
          <label className="sch-time">
            at
            <input
              type="time"
              className="su-input"
              value={draft.at}
              disabled={!draft.enabled}
              onChange={(e) => e.target.value && setDraft({ ...draft, at: e.target.value })}
            />
          </label>
          <span className="ink-3">{BROWSER_ZONE}</span>
        </div>
      )}
      {!unavailable && schedule.enabled && (
        <p className="su-hint">
          Next run {WHEN.format(new Date(schedule.next_due ?? ''))}
          {schedule.time_zone !== BROWSER_ZONE && ` · saved in ${schedule.time_zone}; saving again uses ${BROWSER_ZONE}`}
          {schedule.changed_by && ` · set by ${schedule.changed_by}`}
        </p>
      )}
      {note && <div className={`su-note ${note.kind} fw-gap`}>{note.text}</div>}
      {!unavailable && (
        <div className="fw-buttons">
          <button type="button" className="su-btn primary" disabled={!changed || busy} onClick={() => void save()}>
            Save
          </button>
        </div>
      )}
    </section>
  )
}

function Runs({ runs }: { runs: JobRunOut[] }) {
  return (
    <section className="su-card">
      <h3>Latest runs</h3>
      <p className="su-hint">Scheduled runs only. A sync from the Master data page or a backup from the command line isn’t listed.</p>
      {runs.length === 0 ? (
        <p className="ink-3">No scheduled run yet.</p>
      ) : (
        <div className="tbl-card fw-gap">
          <div className="tbl-scroll">
            <table className="tbl">
              <thead>
                <tr>
                  <th>Job</th>
                  <th>Started</th>
                  <th>Outcome</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={`${r.job}${r.started_at}`}>
                    <td>{JOB[r.job].label}</td>
                    <td className="sch-when">{WHEN.format(new Date(r.started_at))}</td>
                    <td>
                      {r.outcome ? (
                        <span className={`su-pill ${OUTCOME[r.outcome].pill}`}>{OUTCOME[r.outcome].label}</span>
                      ) : (
                        <span className="su-pill neutral">Running</span>
                      )}
                    </td>
                    <td className="sch-message">{r.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  )
}

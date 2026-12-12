import { useEffect, useState } from 'react'
import { api, errorText } from './api'
import SaveBar from './SaveBar'
import type { JobRunOut, ScheduleIn, ScheduleOut, SchedulesOut } from './schema'

// The scheduled sync, checks and backup (ADR 0039), on the settings page: on or off, every day or on
// weekdays, at a time in this browser's time zone; and the latest scheduled runs.

type Job = ScheduleOut['job']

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
    hint: 'Members and actuals of the default years, as a sync without a filter. It stops and writes nothing when the preview would ask for something: problems, warnings, matches to confirm, or a year the source no longer delivers. Set up the sources and run a first sync on the Master data page before turning it on.',
  },
  check: {
    label: 'Checks',
    hint: 'The rules the stored data keeps, as on the Checks page. A run that finds problems shows on Home for admins and controllers. Changes nothing, but recomputes personnel costs and forwardings to compare: best outside working hours.',
  },
  backup: {
    label: 'Backup',
    hint: 'A copy of the app store in the server’s backup directory, for restoring after a failure or a mistake. The newest 14 are kept (PLANLAYER_BACKUP_KEEP). A restore needs the same pay key.',
  },
}

function draftOf(s: ScheduleOut): ScheduleIn {
  return { enabled: s.enabled, days: s.days, at: s.at.slice(0, 5), time_zone: s.time_zone }
}

function same(a: ScheduleIn, b: ScheduleIn) {
  return a.enabled === b.enabled && a.days === b.days && a.at === b.at
}

export default function Schedules({ onDirty }: { onDirty: (dirty: boolean) => void }) {
  const [data, setData] = useState<SchedulesOut | null>(null)
  const [drafts, setDrafts] = useState<Partial<Record<Job, ScheduleIn>>>({})
  const [error, setError] = useState<string | null>(null)
  // The jobs whose schedule was just saved: their cards say so until the next change.
  const [saved, setSaved] = useState<Job[]>([])
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const load = (d: SchedulesOut) => {
    setData(d)
    setDrafts(Object.fromEntries(d.schedules.map((s) => [s.job, draftOf(s)])))
  }
  useEffect(() => {
    api.schedules().then(load, (e: unknown) => setError(errorText(e)))
  }, [])
  // The jobs whose draft differs from what is saved. A time saved in another time zone is no
  // change by itself: the hint says saving again moves it to this browser's.
  const changed = (data?.schedules ?? []).filter((s) => {
    const d = drafts[s.job]
    return d && !same(d, draftOf(s))
  })
  const dirty = changed.length > 0
  useEffect(() => onDirty(dirty), [dirty, onDirty])

  if (error) return <div className="su-note error">{error}</div>
  if (!data) return null

  async function save() {
    setSaving(true)
    setSaveError(null)
    try {
      let next: SchedulesOut | null = null
      for (const s of changed) {
        const d = drafts[s.job]
        if (d) next = await api.setSchedule(s.job, { ...d, at: `${d.at}:00`, time_zone: BROWSER_ZONE })
      }
      if (next) {
        load(next)
        setSaved(changed.map((s) => s.job))
      }
    } catch (e) {
      setSaveError(errorText(e))
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      {data.schedules.map((s) => {
        const d = drafts[s.job]
        return (
          d && (
            <ScheduleCard
              key={s.job}
              schedule={s}
              draft={d}
              backupConfigured={data.backup_configured}
              saved={saved.includes(s.job)}
              onChange={(next) => {
                setDrafts({ ...drafts, [s.job]: next })
                setSaved([])
              }}
            />
          )
        )
      })}
      <Runs runs={data.runs} />
      <SaveBar
        dirty={dirty}
        label={`Unsaved changes to the ${changed.map((s) => JOB[s.job].label.toLowerCase()).join(' and ')} schedule`}
        saving={saving}
        error={saveError}
        onDiscard={() => {
          load(data)
          setSaveError(null)
        }}
        onSave={() => void save()}
      />
    </>
  )
}

function ScheduleCard({
  schedule,
  draft,
  backupConfigured,
  saved,
  onChange,
}: {
  schedule: ScheduleOut
  draft: ScheduleIn
  backupConfigured: boolean
  saved: boolean
  onChange: (d: ScheduleIn) => void
}) {
  const unavailable = schedule.job === 'backup' && !backupConfigured
  const job = JOB[schedule.job]
  return (
    <section className="su-card">
      <h3>{job.label}</h3>
      <p className="su-hint">{job.hint}</p>
      {unavailable ? (
        <div className="su-note warn fw-gap">
          Not set up at the server. Add <code>PLANLAYER_BACKUP_DATABASE_URL</code> to <code>planlayer.env</code>: the backup role’s
          connection, which <code>install.sql</code> creates (the bundled Postgres creates it on its first start). The shipped compose file
          sets <code>PLANLAYER_BACKUP_DIR</code> to its backups volume; without it, set that too. Then restart the app.
        </div>
      ) : (
        <div className="sch-row">
          <div className="seg" role="group" aria-label={`${job.label} on or off`}>
            {[true, false].map((on) => (
              <button
                key={String(on)}
                type="button"
                aria-pressed={draft.enabled === on}
                onClick={() => onChange({ ...draft, enabled: on })}
              >
                {on ? 'On' : 'Off'}
              </button>
            ))}
          </div>
          <div className="seg" role="group" aria-label="Days">
            {(['daily', 'weekdays'] as const).map((d) => (
              <button
                key={d}
                type="button"
                disabled={!draft.enabled}
                aria-pressed={draft.days === d}
                onClick={() => onChange({ ...draft, days: d })}
              >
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
              onChange={(e) => e.target.value && onChange({ ...draft, at: e.target.value })}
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
      {saved && <div className="su-note ok fw-gap">Saved.</div>}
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

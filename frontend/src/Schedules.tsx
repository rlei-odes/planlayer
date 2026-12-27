import { t } from '@lingui/core/macro'
import { Trans } from '@lingui/react/macro'
import { useEffect, useState } from 'react'
import { api, errorText } from './api'
import SaveBar from './SaveBar'
import type { JobRunOut, ScheduleIn, ScheduleOut, SchedulesOut } from './schema'
import { DATE_LOCALE } from './locale'

// The scheduled sync, checks and backup (ADR 0039), on the settings page: on or off, every day or on
// weekdays, at a time in this browser's time zone; and the latest scheduled runs.

type Job = ScheduleOut['job']

const BROWSER_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone
const WHEN = new Intl.DateTimeFormat(DATE_LOCALE, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const OUTCOME: Record<NonNullable<JobRunOut['outcome']>, { label: string; pill: string }> = {
  done: { label: t`Done`, pill: 'approved' },
  stopped: { label: t`Stopped`, pill: 'in_progress' },
  failed: { label: t`Failed`, pill: 'overdue' },
}
const JOB: Record<Job, { label: string; hint: string }> = {
  sync: {
    label: t`Sync`,
    hint: t`Members and actuals of the default years. Writes nothing when the preview finds problems, warnings, matches to confirm or a missing year.`,
  },
  check: {
    label: t`Checks`,
    hint: t`The checks of the Checks page. Recomputes personnel costs and forwardings: best outside working hours.`,
  },
  backup: {
    label: t`Backup`,
    hint: t`A copy of the app store in the server’s backup directory, for restoring after a failure or a mistake. The newest 14 are kept (PLANLAYER_BACKUP_KEEP). A restore needs the same pay key.`,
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
        label={t`Unsaved changes to the schedules: ${{ list: changed.map((s) => JOB[s.job].label).join(', ') }}`}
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
          <Trans>
            Not set up at the server. Add <code>PLANLAYER_BACKUP_DATABASE_URL</code> to <code>planlayer.env</code>: the backup role’s
            connection, which <code>install.sql</code> creates (the bundled Postgres creates it on its first start). The shipped compose
            file sets <code>PLANLAYER_BACKUP_DIR</code> to its backups volume; without it, set that too. Then restart the app.
          </Trans>
        </div>
      ) : (
        <div className="sch-row">
          <div className="seg" role="group" aria-label={t`${{ label: job.label }} on or off`}>
            {[true, false].map((on) => (
              <button
                key={String(on)}
                type="button"
                aria-pressed={draft.enabled === on}
                onClick={() => onChange({ ...draft, enabled: on })}
              >
                {on ? t`On` : t`Off`}
              </button>
            ))}
          </div>
          <div className="seg" role="group" aria-label={t`Days`}>
            {(['daily', 'weekdays'] as const).map((d) => (
              <button
                key={d}
                type="button"
                disabled={!draft.enabled}
                aria-pressed={draft.days === d}
                onClick={() => onChange({ ...draft, days: d })}
              >
                {d === 'daily' ? t`Every day` : t`Weekdays`}
              </button>
            ))}
          </div>
          <label className="sch-time">
            {t({ message: 'at', comment: 'before a time of day' })}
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
          {t`Next run ${{ date: WHEN.format(new Date(schedule.next_due ?? '')) }}`}
          {schedule.time_zone !== BROWSER_ZONE &&
            ` · ${t`saved in ${{ time_zone: schedule.time_zone }}; saving again uses ${BROWSER_ZONE}`}`}
          {schedule.changed_by && ` · ${t`set by ${{ changed_by: schedule.changed_by }}`}`}
        </p>
      )}
      {saved && <div className="su-note ok fw-gap">{t`Saved.`}</div>}
    </section>
  )
}

function Runs({ runs }: { runs: JobRunOut[] }) {
  return (
    <section className="su-card">
      <h3>{t`Latest runs`}</h3>
      <p className="su-hint">{t`Scheduled runs only. A sync from the Master data page or a backup from the command line isn’t listed.`}</p>
      {runs.length === 0 ? (
        <p className="ink-3">{t`No scheduled run yet.`}</p>
      ) : (
        <div className="tbl-card fw-gap">
          <div className="tbl-scroll">
            <table className="tbl">
              <thead>
                <tr>
                  <th>{t`Job`}</th>
                  <th>{t`Started`}</th>
                  <th>{t`Outcome`}</th>
                  <th>{t`Details`}</th>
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
                        <span className="su-pill neutral">{t`Running`}</span>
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

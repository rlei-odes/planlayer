import { plural, t } from '@lingui/core/macro'
import { useEffect, useState } from 'react'
import { api, type CheckRun, errorText } from './api'
import PageHeader from './PageHeader'
import { DATE_LOCALE } from './locale'

// The invariant checks (F-07) for admins and controllers: the latest run, from this page or the
// daily schedule, each check with its rule, its problems and what to do about them.

const WHEN = new Intl.DateTimeFormat(DATE_LOCALE, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

function seconds(run: CheckRun): string {
  const s = (new Date(run.finished_at).getTime() - new Date(run.started_at).getTime()) / 1000
  return s < 1 ? t`under a second` : `${Math.round(s)} s`
}

export default function ChecksPage() {
  const [run, setRun] = useState<CheckRun | null | undefined>(undefined) // undefined: loading
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.checks().then(setRun, (e: unknown) => setError(errorText(e)))
  }, [])

  async function runNow() {
    setRunning(true)
    setError(null)
    try {
      setRun(await api.runChecks())
    } catch (e) {
      setError(errorText(e))
    } finally {
      setRunning(false)
    }
  }

  const broken = run ? run.found.filter((f) => f.count > 0).length : 0
  return (
    <div className="su ck">
      <PageHeader
        eyebrow={t`Admin`}
        title={t`Checks`}
        sub={t`Consistency checks of the stored data, run daily or on demand.`}
        actions={
          <button type="button" className="su-btn primary" disabled={running} onClick={() => void runNow()}>
            {running ? t`Running…` : t`Run checks`}
          </button>
        }
      />
      {error && <div className="su-note error">{error}</div>}
      {run === null && <div className="su-note">{t`No run yet. Run the checks now, or wait for the schedule.`}</div>}
      {run && (
        <>
          <div className={`su-note ${broken ? 'warn' : 'ok'}`}>
            {broken
              ? plural(broken, {
                  one: `# of ${{ total: run.found.length }} checks found problems.`,
                  other: `# of ${{ total: run.found.length }} checks found problems.`,
                })
              : plural({ count: run.found.length }, { one: 'All # check holds.', other: 'All # checks hold.' })}{' '}
            {run.by_schedule
              ? t`Run ${{ date: WHEN.format(new Date(run.started_at)) }} by the schedule, in ${{ duration: seconds(run) }}.`
              : t`Run ${{ date: WHEN.format(new Date(run.started_at)) }} by ${{ name: run.actor ?? '' }}, in ${{ duration: seconds(run) }}.`}
          </div>
          <ul className="su-card ck-list">
            {run.found.map((f) => (
              <li key={f.name} className="ck-row">
                <div className="ck-head">
                  <span className={`su-pill ${f.count ? 'overdue' : 'approved'}`}>
                    {f.count
                      ? plural({ count: f.count }, { one: '# problem', other: '# problems' })
                      : t({ message: 'Holds', comment: 'a check that found no problem' })}
                  </span>
                  <strong className="ck-name">{f.name}</strong>
                  <span className="ink-3 ck-rule">{f.rule}</span>
                </div>
                {f.count > 0 && (
                  <div className="ck-found">
                    <ul>
                      {f.first.map((line) => (
                        <li key={line}>{line}</li>
                      ))}
                    </ul>
                    {f.count > f.first.length && <p className="ink-3">{t`and ${{ count: f.count - f.first.length }} more`}</p>}
                    <p className="su-hint">{f.hint}</p>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}

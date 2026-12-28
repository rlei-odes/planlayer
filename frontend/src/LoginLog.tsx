import { plural, t } from '@lingui/core/macro'
import { useCallback, useEffect, useState } from 'react'
import { api, errorText, type LoginEvent, type LoginLog as LoginLogData } from './api'
import { useLatest } from './latest'
import { FIELD } from './limits'
import { DATE_LOCALE } from './locale'

// Admin login and session log (E-15): every login attempt, logout and ended session, newest
// first, with repeated recent failures highlighted at the top.

type OutcomeFilter = '' | 'failures' | 'success' | 'sessions'

const WHEN = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' })

const METHOD_LABEL: Record<LoginEvent['method'], string> = {
  demo: t`Demo`,
  password: t`Password`,
  oidc: t`OpenID Connect`,
  setup: t`Setup`,
  session: t`Session`,
}

const OUTCOME_LABEL: Record<LoginEvent['outcome'], string> = {
  success: t`Signed in`,
  failed: t`Failed`,
  refused: t`Refused`,
  blocked: t`Blocked`,
  error: t`Error`,
  logout: t`Signed out`,
  ended: t`Session ended`,
}

function outcomeTone(outcome: LoginEvent['outcome']): string {
  switch (outcome) {
    case 'success':
      return 'approved'
    case 'logout':
    case 'ended':
      return 'neutral'
    case 'blocked':
      return 'overdue'
    default:
      return 'overdue-soft'
  }
}

export default function LoginLog() {
  const [data, setData] = useState<LoginLogData | null>(null)
  const [outcome, setOutcome] = useState<OutcomeFilter>('')
  const [login, setLogin] = useState('')
  const [error, setError] = useState<string | null>(null)
  const latest = useLatest()

  const load = useCallback(() => {
    latest(api.loginEvents({ outcome: outcome || undefined, login: login.trim() || undefined })).then(
      (d) => {
        setData(d)
        setError(null)
      },
      (e: unknown) => setError(errorText(e)),
    )
  }, [outcome, login, latest])

  useEffect(load, [load])

  return (
    <>
      {error && <div className="su-note error rs-gap">{error}</div>}

      {data && data.repeated_failures.length > 0 && (
        <div className="su-card us-repeated rs-gap" role="alert">
          <strong>{t`Repeated failed logins in the last 24 hours`}</strong>
          <div className="us-repeated-list">
            {data.repeated_failures.map((f) => (
              <button
                key={f.login}
                type="button"
                className="su-pill overdue-soft us-repeated-btn"
                title={t`Filter log to ${{ login: f.login }}`}
                onClick={() => {
                  setLogin(f.login)
                  setOutcome('failures')
                }}
              >
                <strong>{f.login}</strong>
                <span>
                  {plural(f.failures, { one: '# failure', other: '# failures' })}
                  {f.addresses > 1 && ` · ${plural(f.addresses, { one: '# address', other: '# addresses' })}`}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="us-log-tools rs-gap">
        <div className="seg" role="group" aria-label={t`Outcome`}>
          {(
            [
              ['', t`All`],
              ['failures', t`Failures`],
              ['success', t`Signed in`],
              ['sessions', t`Sessions`],
            ] as [OutcomeFilter, string][]
          ).map(([value, label]) => (
            <button key={value || 'all'} type="button" aria-pressed={outcome === value} onClick={() => setOutcome(value)}>
              {label}
            </button>
          ))}
        </div>
        <input
          maxLength={FIELD.search}
          className="su-input us-log-search"
          value={login}
          onChange={(e) => setLogin(e.target.value)}
          placeholder={t`Filter by login`}
          aria-label={t`Filter by login`}
        />
        {(outcome !== '' || login !== '') && (
          <button
            type="button"
            className="su-btn ghost sm"
            onClick={() => {
              setOutcome('')
              setLogin('')
            }}
          >
            {t`Reset`}
          </button>
        )}
        <button type="button" className="su-btn ghost sm" onClick={load}>
          {t`Refresh`}
        </button>
      </div>

      <div className="tbl-card">
        <div className="tbl-scroll">
          <table className="tbl">
            <thead>
              <tr>
                <th>{t`Time`}</th>
                <th>{t`Login`}</th>
                <th>{t`Method`}</th>
                <th>{t`Outcome`}</th>
                <th>{t`Address`}</th>
                <th>{t`Detail`}</th>
              </tr>
            </thead>
            <tbody>
              {(data?.events ?? []).map((ev) => (
                <tr key={ev.event_id}>
                  <td className="muted us-nowrap" title={new Date(ev.at).toLocaleString(DATE_LOCALE)}>
                    {WHEN.format(new Date(ev.at))}
                  </td>
                  <td>
                    {ev.display_name ? (
                      <span className="tb-who">
                        <strong>{ev.display_name}</strong>
                        <span>{ev.login}</span>
                      </span>
                    ) : (
                      <span className="code">{ev.login || '—'}</span>
                    )}
                  </td>
                  <td className="muted">{METHOD_LABEL[ev.method]}</td>
                  <td>
                    <span className={`su-pill ${outcomeTone(ev.outcome)}`}>{OUTCOME_LABEL[ev.outcome]}</span>
                  </td>
                  <td className="muted code">{ev.address ?? '—'}</td>
                  <td className="muted us-detail" title={ev.user_agent ?? undefined}>
                    {ev.detail && <div>{ev.detail}</div>}
                    {ev.user_agent && <div className="us-ua">{ev.user_agent}</div>}
                  </td>
                </tr>
              ))}
              {data && data.events.length === 0 && (
                <tr>
                  <td colSpan={6} className="st-empty">
                    {t`No matching login events.`}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </>
  )
}

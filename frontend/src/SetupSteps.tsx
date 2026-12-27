import { t } from '@lingui/core/macro'
import { useState } from 'react'
import { api, errorText } from './api'
import type { Page } from './App'
import type { SetupStepOut } from './schema'

// The admin's setup checklist on Home: what the installation still needs before planning starts,
// each step read from its state on the server and linked to the page where it is done. Home shows
// it while a step is open. The schedules and the pay key are optional: an admin can put them off,
// and Home stops asking for them.

const STEPS: Record<SetupStepOut['step'], { label: string; hint: string; page: Page; tab: string | null }> = {
  connections: {
    label: t`Connections`,
    hint: t`The app store, the source and the output database answer.`,
    page: 'settings',
    tab: 'connections',
  },
  login: {
    label: t`Login`,
    hint: t`Users log in through OpenID Connect or LDAP, or with local passwords.`,
    page: 'settings',
    tab: 'login',
  },
  users: {
    label: t`Users and roles`,
    hint: t`At least one controller and one HR user.`,
    page: 'users',
    tab: null,
  },
  // Its tab comes from the server: Sources while nothing is mapped, then Sync.
  sync: {
    label: t`First sync`,
    hint: t`Sources mapped, master data and actuals synced.`,
    page: 'masterdata',
    tab: null,
  },
  schedules: {
    label: t`Schedules`,
    hint: t`The sync and the backup run on their own.`,
    page: 'settings',
    tab: 'schedules',
  },
  pay_key: {
    label: t`Pay key`,
    hint: t`Set at the server, and HR keeps a copy.`,
    page: 'settings',
    tab: 'paykey',
  },
}

export default function SetupSteps({
  steps,
  onOpen,
  onChanged,
}: {
  steps: SetupStepOut[]
  onOpen: (page: Page, tab: string | null) => void
  onChanged: () => void
}) {
  const [error, setError] = useState<string | null>(null)
  const done = steps.filter((s) => s.done).length
  const later = (step: SetupStepOut['step'], value: boolean) =>
    api.setupLater(step, value).then(onChanged, (e: unknown) => setError(errorText(e)))
  return (
    <section className="su-card hm-section">
      <h3>
        {t`Setup`} <span className="hm-count">{t`${done} of ${{ total: steps.length }}`}</span>
      </h3>
      <p className="su-hint">{t`What this installation still needs before planning starts. Optional steps can wait.`}</p>
      <ol className="hm-list">
        {steps.map((s) => {
          const step = STEPS[s.step]
          return (
            <li key={s.step} className={`hm-task ss-step${s.done ? ' done' : ''}${s.later && !s.done ? ' later' : ''}`}>
              <span className="ss-mark" aria-label={s.done ? t`Done` : s.later ? t`Later` : t({ message: 'Open', context: 'status' })} />
              <span className="tr-line">
                <strong>
                  {step.label}
                  {s.optional && !s.done && <span className="su-pill neutral ss-tag">{s.later ? t`Later` : t`Optional`}</span>}
                </strong>
                <span className="ink-3">{step.hint}</span>
              </span>
              {!s.done && (
                <span className="tr-actions">
                  {s.optional && (
                    <button type="button" className="su-btn ghost sm" onClick={() => void later(s.step, !s.later)}>
                      {s.later ? t`Ask again` : t`Do later`}
                    </button>
                  )}
                  <button type="button" className="su-btn sm" onClick={() => onOpen(step.page, s.tab ?? step.tab)}>
                    {t`Open`}
                  </button>
                </span>
              )}
            </li>
          )
        })}
      </ol>
      {error && <div className="su-note error fw-gap">{error}</div>}
    </section>
  )
}

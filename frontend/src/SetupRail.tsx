import { plural, t } from '@lingui/core/macro'
import { Trans } from '@lingui/react/macro'
import type { ReactNode } from 'react'
import { Switch } from './ScopeTabs'
import type { StepId } from './setupGuide'

// The guided setup's step list and the pieces its steps share: a module's head with its switch,
// and the previous round's value beside a setting that differs from it.

export type RailStep = {
  id: StepId
  label: string
  summary: string
  off: boolean
  changed: boolean
  warn: number
}

export function Rail({ steps, current, onPick }: { steps: RailStep[]; current: StepId; onPick: (s: StepId) => void }) {
  return (
    <nav className="sg-rail" aria-label={t`Setup steps`}>
      <ol>
        {steps.map((s, i) => {
          const state = s.warn ? 'warn' : s.changed ? 'changed' : s.off ? 'off' : 'ok'
          return (
            <li key={s.id}>
              <button
                type="button"
                className={`sg-step ${state}`}
                aria-current={s.id === current ? 'step' : undefined}
                title={s.summary ? `${s.label}: ${s.summary}` : s.label}
                onClick={() => onPick(s.id)}
              >
                <span className="sg-num">{i + 1}</span>
                <span className="sg-text">
                  <strong>{s.label}</strong>
                  {s.summary && <span>{s.summary}</span>}
                </span>
                <i
                  className="sg-dot"
                  title={
                    s.warn
                      ? plural({ count: s.warn }, { one: '# to check', other: '# to check' })
                      : s.changed
                        ? t`Changed, not saved`
                        : undefined
                  }
                  aria-label={
                    s.warn
                      ? plural({ count: s.warn }, { one: '# to check', other: '# to check' })
                      : s.changed
                        ? t`Changed, not saved`
                        : undefined
                  }
                />
              </button>
            </li>
          )
        })}
      </ol>
      <div className="sg-key">
        <span>
          <i className="sg-dot changed" /> <Trans>changed</Trans>
        </span>
        <span>
          <i className="sg-dot warn" /> <Trans>to check</Trans>
        </span>
      </div>
    </nav>
  )
}

/** The previous round's value of a setting, shown only where the draft differs from it. */
export function Was({ round, value }: { round: string | null | undefined; value: string | null }) {
  if (!round || value === null) return null
  return (
    <span className="su-was" title={t({ message: `${round} had: ${value}`, comment: 'the previous round’s value of a setting' })}>
      {round}: {value}
    </span>
  )
}

/** A step's head: title, hint, the warnings that point at it, and for a module its switch. */
export function StepHead({
  title,
  hint,
  warnings,
  module,
  children,
}: {
  title: string
  hint: ReactNode
  warnings: string[]
  module?: { on: boolean; onChange: (on: boolean) => void; was: ReactNode; fixed?: boolean }
  children?: ReactNode
}) {
  return (
    <header className="sg-head">
      <div className="sg-title">
        <h2>{title}</h2>
        {module && !module.fixed && (
          <label className="sg-switch">
            <Switch on={module.on} label={t`${title} in this round`} onChange={module.onChange} />
            {module.on ? t`On` : t`Off`}
          </label>
        )}
        {module?.was}
      </div>
      <p className="su-hint">{hint}</p>
      {warnings.map((w) => (
        <div key={w} className="su-note warn">
          {w}
        </div>
      ))}
      {children}
    </header>
  )
}

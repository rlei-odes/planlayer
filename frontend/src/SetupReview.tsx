import { plural, t } from '@lingui/core/macro'
import { Trans } from '@lingui/react/macro'
import type { RailStep } from './SetupRail'
import { type Difference, STEPS, type StepId, type Warning } from './setupGuide'

// The guided setup's last step: the round step by step, what the draft changes against the saved
// setup, what needs attention, and how the round differs from the previous one. Saving here is
// the save bar's save: one save for the whole draft, which in an open round first asks what it
// would clear.

const label = (s: StepId) => STEPS.find((x) => x.id === s)?.label

function Table({ rows, from, to, onOpen }: { rows: Difference[]; from: string; to: string; onOpen: (s: StepId) => void }) {
  return (
    <div className="tbl-scroll">
      <table className="tbl sg-diff">
        <thead>
          <tr>
            <th>{t`Step`}</th>
            <th>{t`Setting`}</th>
            <th>{from}</th>
            <th>{to}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((d) => (
            <tr key={`${d.step}-${d.setting}`}>
              <td>
                <button type="button" className="su-link" onClick={() => onOpen(d.step)}>
                  {label(d.step)}
                </button>
              </td>
              <td>{d.label}</td>
              <td className="ink-3">{d.from}</td>
              <td>{d.to}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const STATE: Record<'warn' | 'changed' | 'off' | 'ok', string> = {
  warn: t`To check`,
  changed: t`Changed`,
  off: t`Off`,
  ok: t`Ready`,
}

export function Review({
  steps,
  changes,
  warnings,
  reference,
  status,
  saving,
  saveLabel,
  onOpen,
  onSave,
}: {
  steps: RailStep[]
  changes: Difference[]
  warnings: Warning[]
  reference: { name: string; diffs: Difference[] } | null
  status: string
  saving: boolean
  saveLabel: string
  onOpen: (s: StepId) => void
  onSave: () => void
}) {
  const round = reference?.name
  const shown = steps.filter((s) => s.id !== 'review')
  return (
    <div className="sg-review">
      <section className={`su-card sg-save${changes.length ? ' dirty' : ''}`}>
        <div className="sg-save-head">
          <div>
            <h3>
              {changes.length ? plural({ count: changes.length }, { one: '# unsaved change', other: '# unsaved changes' }) : t`Saved`}
            </h3>
            <p className="su-hint">
              {changes.length === 0
                ? status === 'setup'
                  ? t`The draft is the saved setup. Open the round below when it is ready.`
                  : t`The draft is the saved setup. Planners work with it.`
                : status === 'open'
                  ? t`The round is open: a save that clears plan values says where first, and asks to confirm.`
                  : t`Saved at once, as one change.`}
              {changes.length > 0 &&
                warnings.length > 0 &&
                ` ${plural({ count: warnings.length }, { one: '# to check below; saving is possible anyway.', other: '# to check below; saving is possible anyway.' })}`}
            </p>
          </div>
          {changes.length > 0 && (
            <button type="button" className="su-btn primary" disabled={saving} onClick={onSave}>
              {saving ? t`Saving…` : saveLabel}
            </button>
          )}
        </div>
        {changes.length > 0 && <Table rows={changes} from={t`Saved`} to={t`Draft`} onOpen={onOpen} />}
      </section>

      <section className="su-card">
        <h3>{t`Steps`}</h3>
        <p className="su-hint">{t`The round as the draft sets it up.`}</p>
        <ol className="sg-steps">
          {shown.map((s, i) => {
            const state = s.warn ? 'warn' : s.changed ? 'changed' : s.off ? 'off' : 'ok'
            const own = warnings.filter((w) => w.step === s.id)
            return (
              <li key={s.id} className={`sg-steps-row ${state}`}>
                <span className="sg-num">{i + 1}</span>
                <span className="sg-steps-text">
                  <button type="button" className="su-link" onClick={() => onOpen(s.id)}>
                    {s.label}
                  </button>
                  <span className="ink-3">{s.summary}</span>
                  {own.map((w) => (
                    <span key={w.text} className="sg-steps-warn">
                      {w.text}
                    </span>
                  ))}
                </span>
                <span className={`sg-state ${state}`}>{STATE[state]}</span>
              </li>
            )
          })}
        </ol>
      </section>

      {reference && (
        <section className="su-card">
          <h3>
            <Trans>Compared with {round}</Trans>
          </h3>
          {reference.diffs.length === 0 ? (
            <p className="su-hint">
              <Trans>Set up like {round}.</Trans>
            </p>
          ) : (
            <>
              <p className="su-hint">{t`Where the draft differs from the previous round.`}</p>
              <Table rows={reference.diffs} from={reference.name} to={t`Draft`} onOpen={onOpen} />
            </>
          )}
        </section>
      )}
    </div>
  )
}

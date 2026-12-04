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
            <th>Step</th>
            <th>Setting</th>
            <th>{from}</th>
            <th>{to}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((d) => (
            <tr key={`${d.step}-${d.what}`}>
              <td>
                <button type="button" className="su-link" onClick={() => onOpen(d.step)}>
                  {label(d.step)}
                </button>
              </td>
              <td>{d.what}</td>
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
  warn: 'To check',
  changed: 'Changed',
  off: 'Off',
  ok: 'Ready',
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
  const shown = steps.filter((s) => s.id !== 'review')
  return (
    <div className="sg-review">
      <section className={`su-card sg-save${changes.length ? ' dirty' : ''}`}>
        <div className="sg-save-head">
          <div>
            <h3>{changes.length ? `${changes.length} unsaved ${changes.length === 1 ? 'change' : 'changes'}` : 'Saved'}</h3>
            <p className="su-hint">
              {changes.length === 0
                ? status === 'setup'
                  ? 'The draft is the saved setup. Open the round on the Status page when it is ready.'
                  : 'The draft is the saved setup. Planners work with it.'
                : status === 'open'
                  ? 'The round is open: a save that clears plan values says where first, and asks to confirm.'
                  : 'Saved at once, as one change.'}
              {changes.length > 0 && warnings.length > 0 && ` ${warnings.length} to check below; saving is possible anyway.`}
            </p>
          </div>
          {changes.length > 0 && (
            <button type="button" className="su-btn primary" disabled={saving} onClick={onSave}>
              {saving ? 'Saving…' : saveLabel}
            </button>
          )}
        </div>
        {changes.length > 0 && <Table rows={changes} from="Saved" to="Draft" onOpen={onOpen} />}
      </section>

      <section className="su-card">
        <h3>Steps</h3>
        <p className="su-hint">The round as the draft sets it up.</p>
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
          <h3>Compared with {reference.name}</h3>
          {reference.diffs.length === 0 ? (
            <p className="su-hint">Set up like {reference.name}.</p>
          ) : (
            <>
              <p className="su-hint">Where the draft differs from the previous round.</p>
              <Table rows={reference.diffs} from={reference.name} to="Draft" onOpen={onOpen} />
            </>
          )}
        </section>
      )}
    </div>
  )
}

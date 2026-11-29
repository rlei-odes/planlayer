import { type Difference, STEPS, type StepId } from './setupGuide'

// The guided setup's last step: what the draft changes against the saved setup, what needs
// attention, and how the round differs from the previous one. Saving here is the save bar's save:
// one save for the whole draft, which in an open round first asks what it would clear.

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
                  {STEPS.find((s) => s.id === d.step)?.label}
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

export function Review({
  changes,
  warnings,
  reference,
  status,
  saving,
  saveLabel,
  onOpen,
  onSave,
}: {
  changes: Difference[]
  warnings: { step: StepId; text: string }[]
  reference: { name: string; diffs: Difference[] } | null
  status: string
  saving: boolean
  saveLabel: string
  onOpen: (s: StepId) => void
  onSave: () => void
}) {
  return (
    <div className="sg-review">
      <section className="su-card">
        <h3>Unsaved changes</h3>
        {changes.length === 0 ? (
          <p className="su-hint">Nothing to save: the draft is the saved setup.</p>
        ) : (
          <>
            <p className="su-hint">
              {status === 'open'
                ? 'The round is open: a save that clears plan values says where first, and asks to confirm.'
                : 'Saved at once, as one change.'}
            </p>
            <Table rows={changes} from="Saved" to="Draft" onOpen={onOpen} />
            <div className="su-row" style={{ marginTop: 12 }}>
              <button type="button" className="su-btn primary" disabled={saving} onClick={onSave}>
                {saving ? 'Saving…' : saveLabel}
              </button>
            </div>
          </>
        )}
      </section>
      {warnings.length > 0 && (
        <section className="su-card">
          <h3>To check</h3>
          <ul className="su-list">
            {warnings.map((w) => (
              <li key={`${w.step}-${w.text}`}>
                <button type="button" className="su-link" onClick={() => onOpen(w.step)}>
                  {STEPS.find((s) => s.id === w.step)?.label}
                </button>
                <span className="grow">{w.text}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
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

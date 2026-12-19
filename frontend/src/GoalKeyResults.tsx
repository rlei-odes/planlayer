import { percent, shownProgress, type KeyResultDraft } from './goals'
import { FIELD, LIMIT } from './limits'

// A goal's key results in its dialog (ADR 0042): what measures it, from a start value to a target
// by a due month, and the value reached so far. Values are typed in the user's number format.

const EMPTY: KeyResultDraft = { key_result_id: null, name: '', unit: '', start: '0', target: '', current: '', due_month: '' }

export default function GoalKeyResults({
  rows,
  readOnly,
  onChange,
}: {
  rows: KeyResultDraft[]
  readOnly: boolean
  onChange: (rows: KeyResultDraft[]) => void
}) {
  const set = (n: number, patch: Partial<KeyResultDraft>) => onChange(rows.map((r, i) => (i === n ? { ...r, ...patch } : r)))
  return (
    <div className="gl-block">
      <div className="gl-block-head">
        <strong>Key results</strong>
        {!readOnly && (
          <button type="button" className="su-btn ghost sm" onClick={() => onChange([...rows, EMPTY])}>
            + Key result
          </button>
        )}
      </div>
      {rows.length === 0 ? (
        <p className="gl-note">No key results.</p>
      ) : (
        <table className="gl-krs">
          <thead>
            <tr>
              <th>Name</th>
              <th>Unit</th>
              <th className="num">Start</th>
              <th className="num">Target</th>
              <th className="num">Now</th>
              <th>Due</th>
              <th className="num">Progress</th>
              <th aria-label="Remove" />
            </tr>
          </thead>
          <tbody>
            {rows.map((r, n) => {
              const share = shownProgress(r)
              return (
                <tr key={r.key_result_id ?? `new-${n}`}>
                  <td>
                    <input
                      className="su-input"
                      aria-label="Name"
                      value={r.name}
                      maxLength={FIELD.title}
                      onChange={(e) => set(n, { name: e.target.value })}
                    />
                  </td>
                  <td>
                    <input
                      className="su-input"
                      aria-label="Unit"
                      value={r.unit}
                      maxLength={FIELD.unit}
                      onChange={(e) => set(n, { unit: e.target.value })}
                    />
                  </td>
                  {(['start', 'target', 'current'] as const).map((k) => (
                    <td key={k}>
                      <input
                        className={`su-input num${k === 'current' ? ' gl-now' : ''}`}
                        aria-label={k === 'current' ? 'Now' : k === 'start' ? 'Start' : 'Target'}
                        inputMode="decimal"
                        value={r[k]}
                        maxLength={LIMIT.number}
                        onChange={(e) => set(n, { [k]: e.target.value })}
                      />
                    </td>
                  ))}
                  <td>
                    <input
                      className="su-input"
                      type="month"
                      aria-label="Due"
                      value={r.due_month}
                      onChange={(e) => set(n, { due_month: e.target.value })}
                    />
                  </td>
                  <td className="num gl-kr-progress">
                    <span className="gl-meter" aria-hidden="true">
                      <i style={{ width: `${(share ?? 0) * 100}%` }} />
                    </span>
                    {percent(share)}
                  </td>
                  <td>
                    {!readOnly && (
                      <button
                        type="button"
                        className="su-icon"
                        aria-label={`Remove ${r.name || 'key result'}`}
                        title="Remove"
                        onClick={() => onChange(rows.filter((_, i) => i !== n))}
                      >
                        ×
                      </button>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}

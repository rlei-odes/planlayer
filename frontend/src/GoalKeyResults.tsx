import { t } from '@lingui/core/macro'
import { useState } from 'react'
import MonthPicker from './MonthPicker'
import Select from './Select'
import { newKeyResult, percent, shownProgress, type KeyResultDraft, type KeyResultKind } from './goals'
import { FIELD, LIMIT } from './limits'
import { LOCALE } from './locale'

// A goal's key results in its dialog (ADR 0042): measured ones from a start value to a target,
// the value reached typed in; estimated ones with their progress typed in percent. Each by a due
// month. Values are typed in the user's number format.

const MONTH = new Intl.DateTimeFormat(LOCALE, { month: 'short', year: 'numeric', timeZone: 'UTC' })

const KINDS: { value: KeyResultKind; label: string; hint: string }[] = [
  { value: 'measured', label: t`Measured`, hint: t`Start, target, now` },
  { value: 'estimated', label: t`Estimated`, hint: t`Progress in %` },
]

export default function GoalKeyResults({
  rows,
  readOnly,
  fiscalYear,
  onChange,
}: {
  rows: KeyResultDraft[]
  readOnly: boolean
  fiscalYear: number
  onChange: (rows: KeyResultDraft[]) => void
}) {
  const [picking, setPicking] = useState<{ row: number; anchor: DOMRect; trigger: HTMLButtonElement } | null>(null)
  const set = (n: number, patch: Partial<KeyResultDraft>) => onChange(rows.map((r, i) => (i === n ? { ...r, ...patch } : r)))
  const closePicker = () => {
    const trigger = picking?.trigger
    setPicking(null)
    trigger?.focus()
  }
  return (
    <div className="gl-block">
      <div className="gl-block-head">
        <strong>{t`Key results`}</strong>
        {!readOnly && (
          <Select
            variant="action"
            label={t`Add a key result`}
            value=""
            placeholder={t`+ Key result`}
            onChange={(kind) => onChange([...rows, newKeyResult(kind)])}
            options={KINDS}
          />
        )}
      </div>
      {rows.length === 0 ? (
        <p className="gl-note">{t`No key results.`}</p>
      ) : (
        <div className="gl-krs-wrap">
          <table className="gl-krs">
            <thead>
              <tr>
                <th>{t`Name`}</th>
                <th>{t`Unit`}</th>
                <th className="num">{t`Start`}</th>
                <th className="num">{t`Target`}</th>
                <th className="num">{t`Now`}</th>
                <th>{t`Due`}</th>
                <th className="num">{t`Progress`}</th>
                <th aria-label={t`Remove`} />
              </tr>
            </thead>
            <tbody>
              {rows.map((r, n) => {
                const share = shownProgress(r)
                return (
                  <tr key={r.key_result_id ?? `new-${n}`} className={`kr-${r.kind}`}>
                    <td>
                      <input
                        className="su-input"
                        aria-label={t`Name`}
                        value={r.name}
                        maxLength={FIELD.title}
                        onChange={(e) => set(n, { name: e.target.value })}
                      />
                    </td>
                    {r.kind === 'estimated' ? (
                      <td colSpan={4} className="gl-estimate">
                        <input
                          className="su-input num"
                          aria-label={t`Progress in percent`}
                          inputMode="decimal"
                          placeholder={t`Progress %`}
                          value={r.estimate}
                          maxLength={LIMIT.number}
                          onChange={(e) => set(n, { estimate: e.target.value })}
                        />
                        <span className="ink-3">%</span>
                      </td>
                    ) : (
                      <>
                        <td>
                          <input
                            className="su-input"
                            aria-label={t`Unit`}
                            value={r.unit}
                            maxLength={FIELD.unit}
                            onChange={(e) => set(n, { unit: e.target.value })}
                          />
                        </td>
                        {(['start', 'target', 'current'] as const).map((k) => (
                          <td key={k}>
                            <input
                              className={`su-input num${k === 'current' ? ' gl-now' : ''}`}
                              aria-label={k === 'current' ? t`Now` : k === 'start' ? t`Start` : t`Target`}
                              inputMode="decimal"
                              value={r[k]}
                              maxLength={LIMIT.number}
                              onChange={(e) => set(n, { [k]: e.target.value })}
                            />
                          </td>
                        ))}
                      </>
                    )}
                    <td>
                      <button
                        type="button"
                        className="su-input gl-due"
                        aria-label={t`Due`}
                        aria-haspopup="dialog"
                        disabled={readOnly}
                        onClick={(e) => setPicking({ row: n, anchor: e.currentTarget.getBoundingClientRect(), trigger: e.currentTarget })}
                      >
                        {r.due_month ? MONTH.format(new Date(r.due_month)) : <span className="ink-3">–</span>}
                      </button>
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
                          aria-label={r.name ? t`Remove ${{ name: r.name }}` : t`Remove key result`}
                          title={t`Remove`}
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
        </div>
      )}
      {picking && (
        <MonthPicker
          label={t`Due`}
          value={rows[picking.row]?.due_month || null}
          fallbackYear={fiscalYear}
          anchor={picking.anchor}
          onClose={closePicker}
          onChange={(value) => {
            set(picking.row, { due_month: value ?? '' })
            closePicker()
          }}
        />
      )}
    </div>
  )
}

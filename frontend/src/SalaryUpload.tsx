import { plural, t } from '@lingui/core/macro'
import { Trans } from '@lingui/react/macro'
import { useCallback, useEffect, useRef, useState } from 'react'
import { format, number } from './amounts'
import { api, type SalaryFormat, type SalaryUpload as Result, type SalaryUploadInfo, type SalaryUploadRow, errorText } from './api'
import Tile from './Tile'

// HR's salary upload (ADR 0025): while the sync doesn't read salaries, HR downloads a template of
// the round's people, fills in monthly salaries and yearly bonuses and uploads it. The check shows
// each row's outcome before anything is written; Apply writes HR's salary on the round's positions
// and in HR's staff list, the bonus on the positions, and recomputes the totals.

type Outcome = SalaryUploadRow['outcome']
type Filter = Outcome | 'all' | 'differs'

const OUTCOMES: { value: Outcome; label: string; tone: string; pill: string }[] = [
  { value: 'changed', label: t`Changed`, tone: 'chg', pill: 'in_progress' },
  { value: 'unchanged', label: t`Unchanged`, tone: 'same', pill: 'neutral' },
  { value: 'not_in_round', label: t`Not in the round`, tone: 'same', pill: 'submitted' },
  { value: 'blank', label: t`Nothing given`, tone: 'same', pill: 'neutral' },
  { value: 'unknown', label: t`Unknown number`, tone: 'rem', pill: 'overdue' },
  { value: 'failed', label: t`Failed`, tone: 'rem', pill: 'overdue' },
]
const LABEL = Object.fromEntries(OUTCOMES.map((o) => [o.value, o])) as Record<Outcome, (typeof OUTCOMES)[number]>
const FORMATS: [SalaryFormat, string][] = [
  ['xlsx', t`Excel`],
  ['csv', 'CSV'],
  ['parquet', t`Parquet`],
]

const money = (v: string | null) => (v === null ? '–' : format(v))
// A value from the file, in bold where it changes what is stored.
const changed = (old: string | null, value: string | null, outcome: Outcome) =>
  outcome === 'changed' && value !== null && value !== old ? <strong>{money(value)}</strong> : money(value)

export default function SalaryUpload({ version, onApplied }: { version: string; onApplied: () => void }) {
  const [info, setInfo] = useState<SalaryUploadInfo | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [result, setResult] = useState<Result | null>(null)
  const [filter, setFilter] = useState<Filter>('all')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  const load = useCallback(() => {
    api.salaryUpload(version).then(setInfo, (e: unknown) => setError(errorText(e)))
  }, [version])
  useEffect(load, [load])

  async function send(step: 'check' | 'apply') {
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      const r = await api.uploadSalaries(version, file, step)
      setResult(r)
      setFilter(r.applied ? 'changed' : 'all')
      if (r.applied) {
        load()
        onApplied()
      }
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  if (!info) return error ? <div className="su-note error">{error}</div> : null
  if (info.pay_from_source) {
    return (
      <div className="su-card empty-state">
        <h3>{t`Salaries come from the source`}</h3>
        <p className="su-hint">{t`Read from the source data; upload is switched off.`}</p>
      </div>
    )
  }

  const count = (o: Outcome) => result?.rows.filter((r) => r.outcome === o).length ?? 0
  const differs = result?.rows.filter((r) => r.file_cost_center !== null).length ?? 0
  const shown =
    result?.rows.filter((r) => (filter === 'all' ? true : filter === 'differs' ? r.file_cost_center !== null : r.outcome === filter)) ?? []
  const writes = result ? result.positions + result.staff_list : 0

  return (
    <div className="su-col su-upload">
      {info.reason && <div className="su-note">{info.reason}.</div>}

      <section className="su-card">
        <div className="fw-card-head">
          <h3>{t`Template`}</h3>
          <span className="su-hint">
            {t`${{ people: info.people }} people, salary and bonus blank. ${{ with_salary: info.with_salary }} positions have an HR salary.`}
          </span>
        </div>
        <div className="su-body su-row">
          {FORMATS.map(([f, label]) => (
            <a key={f} className="su-btn" href={api.salaryTemplate(version, f)} download>
              {label}
            </a>
          ))}
          <span className="su-hint">
            <Trans>
              Columns <code>number</code>, <code>name</code>, <code>title</code>, <code>cost_center</code>, <code>monthly_salary</code>,{' '}
              <code>bonus</code>.
            </Trans>
          </span>
        </div>
      </section>

      <section className="su-card">
        <div className="fw-card-head">
          <h3>{t`File`}</h3>
          <span className="su-hint">
            <Trans>
              Required: <code>number</code> and <code>monthly_salary</code> or <code>bonus</code>. Salary per month, bonus per year. Blank
              cells keep the current value.
            </Trans>
          </span>
        </div>
        <div className="su-body su-row">
          <input
            ref={input}
            type="file"
            accept=".csv,.txt,.xlsx,.xlsm,.parquet"
            hidden
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null)
              setResult(null)
              setError(null)
            }}
          />
          <button type="button" className="su-btn" onClick={() => input.current?.click()}>
            {t`Choose file`}
          </button>
          <span className={file ? 'su-file' : 'su-hint'}>{file ? file.name : t`CSV, Excel or Parquet`}</span>
          <button type="button" className="su-btn primary" disabled={!file || busy || !!info.reason} onClick={() => void send('check')}>
            {busy && !result ? t`Checking…` : t`Check`}
          </button>
        </div>
        {error && <div className="su-note error su-body">{error}</div>}
      </section>

      {result && (
        <section className="su-card">
          <div className="fw-card-head">
            <h3>{t`Result`}</h3>
            <span className="su-hint">
              {result.applied
                ? plural(
                    { positions: result.positions },
                    {
                      one: `Saved: # position, ${{ staff_list: result.staff_list }} in the staff list.`,
                      other: `Saved: # positions, ${{ staff_list: result.staff_list }} in the staff list.`,
                    },
                  )
                : t`Not saved yet.`}
            </span>
          </div>
          <div className="tiles su-upload-tiles">
            {OUTCOMES.map((o) => (
              <Tile
                key={o.value}
                value={count(o.value)}
                label={o.label}
                tone={o.tone}
                pressed={filter === o.value}
                onClick={() => setFilter(filter === o.value ? 'all' : o.value)}
              />
            ))}
          </div>
          <div className="su-body su-col">
            {differs > 0 && (
              <div className="su-note warn">
                {plural(
                  { count: differs },
                  {
                    one: `${{ number: number(differs) }} row with a different cost center; matched by number.`,
                    other: `${{ number: number(differs) }} rows with a different cost center; matched by number.`,
                  },
                )}{' '}
                <button type="button" className="su-link" onClick={() => setFilter('differs')}>
                  {t`Show`}
                </button>
              </div>
            )}
            {result.ignored.length > 0 && <div className="su-hint">{t`Ignored columns: ${{ value: result.ignored.join(', ') }}.`}</div>}
            {filter !== 'all' && (
              <div className="su-row">
                <span className="su-hint">
                  {filter === 'differs' ? t`Other cost center` : LABEL[filter].label}:{' '}
                  {plural(
                    { count: shown.length },
                    { one: `${{ number: number(shown.length) }} row`, other: `${{ number: number(shown.length) }} rows` },
                  )}
                </span>
                <button type="button" className="su-btn ghost sm" onClick={() => setFilter('all')}>
                  {t`Show all`}
                </button>
              </div>
            )}
          </div>
          {shown.length > 0 && (
            <div className="tbl-scroll su-upload-rows">
              <table className="tbl pc-table">
                <thead>
                  <tr>
                    <th className="num">{t`Line`}</th>
                    <th>{t`Number`}</th>
                    <th>{t`Name`}</th>
                    <th>{t`Cost center`}</th>
                    <th className="num">{t`HR salary now`}</th>
                    <th className="num">{t`In the file`}</th>
                    <th className="num">{t`Bonus now`}</th>
                    <th className="num">{t`In the file`}</th>
                    <th>{t`Result`}</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r) => (
                    <tr key={r.line}>
                      <td className="num muted">{r.line}</td>
                      <td>
                        <span className="code">{r.number ?? '–'}</span>
                      </td>
                      <td className={r.name ? undefined : 'muted'}>{r.name ?? '–'}</td>
                      <td>
                        {r.cost_center ?? <span className="muted">–</span>}
                        {r.file_cost_center !== null && (
                          <span className="su-pill in_progress su-upload-cc" title={t`The cost center in the file`}>
                            {t`file: ${{ file_cost_center: r.file_cost_center }}`}
                          </span>
                        )}
                      </td>
                      <td className="num muted">{money(r.old)}</td>
                      <td className="num">{changed(r.old, r.new, r.outcome)}</td>
                      <td className="num muted">{money(r.old_bonus)}</td>
                      <td className="num">{changed(r.old_bonus, r.new_bonus, r.outcome)}</td>
                      <td>
                        <span className={`su-pill ${LABEL[r.outcome].pill}`}>{LABEL[r.outcome].label}</span>
                        {r.message && <small className="su-upload-msg">{r.message}</small>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {!result.applied && (
            <div className="su-body su-row su-upload-apply">
              <button type="button" className="su-btn primary" disabled={busy || writes === 0} onClick={() => void send('apply')}>
                {busy ? t`Applying…` : t`Apply`}
              </button>
              <span className="su-hint">
                {writes === 0
                  ? t`No changes.`
                  : plural(
                      { positions: result.positions },
                      {
                        one: `# position, ${{ staff_list: result.staff_list }} in the staff list. Failed and unknown rows are skipped.`,
                        other: `# positions, ${{ staff_list: result.staff_list }} in the staff list. Failed and unknown rows are skipped.`,
                      },
                    )}
              </span>
            </div>
          )}
        </section>
      )}
    </div>
  )
}

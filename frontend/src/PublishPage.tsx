import { useCallback, useEffect, useState } from 'react'
import { detail, number } from './amounts'
import { api, checkSession, detailOf, fetchApi, type Overview, type Version, errorText } from './api'
import PageHeader from './PageHeader'
import Select from './Select'
import type * as S from './schema'
import Tile from './Tile'

// Publishing (ADR 0011): download a round's plan values, or preview and run a publish into
// planlayer_out. The preview shows every row added, changed and removed before anything is
// written; the run refuses if anything changed since.

type Scope = S.PublishRunIn['scope']
type Preview = S.PublishPreviewOut
type Run = S.PublishRunOut
type Download = 'amounts' | 'hours' | 'workforce' | 'investments' | 'cash_out' | 'sales' | 'master_data'

const TABLES: { value: Download; label: string; hint: string }[] = [
  { value: 'amounts', label: 'Amounts', hint: 'fact_plan_cost_center' },
  { value: 'hours', label: 'Hours', hint: 'fact_plan_capacity' },
  { value: 'workforce', label: 'Workforce', hint: 'fact_plan_workforce' },
  { value: 'investments', label: 'Investments', hint: 'fact_plan_capex' },
  { value: 'cash_out', label: 'Cash out', hint: 'fact_plan_cash_out' },
  { value: 'sales', label: 'Sales', hint: 'fact_plan_sales' },
  { value: 'master_data', label: 'Master data', hint: 'dim_ tables, zipped' },
]

const MONTH = new Intl.DateTimeFormat('en', { month: 'short', year: 'numeric', timeZone: 'UTC' })
const amount = (v: string | null) => (v === null ? '–' : detail(v))

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetchApi(url, { headers: { 'Content-Type': 'application/json' }, ...init })
  checkSession(response)
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(detailOf(body, response))
  }
  return response.json() as Promise<T>
}

type Approval = { approved: number; all: number }

/** What the controller should know before publishing: numbers of a round still open or in setup
 * can change, and cost centers or entities' sales not yet approved. Changing the status is the
 * Status page's. */
function finality(status: Version['status'], centers: Approval | null, sales: Approval | null): string | null {
  const open = (a: Approval | null) => a !== null && a.approved < a.all
  const parts = [
    open(centers) && centers ? `${centers.approved} of ${centers.all} cost centers` : '',
    open(sales) && sales ? `${sales.approved} of ${sales.all} ${sales.all === 1 ? 'entity’s' : 'entities’'} sales` : '',
  ].filter(Boolean)
  const pending = parts.length ? `${parts.join(' and ')} approved.` : ''
  switch (status) {
    case 'setup':
      return 'The round is in setup: these are draft numbers.'
    case 'open':
      return `The round is open: its numbers can still change. ${pending}`.trim()
    default:
      return pending ? `The round is closed with ${pending}` : null
  }
}

export default function PublishPage({ round }: { round: Version }) {
  const code = round.code
  const [scope, setScope] = useState<Scope>('approved')
  const [table, setTable] = useState<Download>('amounts')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [runs, setRuns] = useState<Run[]>([])
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ kind: 'ok' | 'error' | 'warn'; text: string } | null>(null)

  // How final the numbers are: the round's status, its approved cost centers (ADR 0037) and
  // entities' sales (ADR 0043).
  const [approval, setApproval] = useState<Approval | null>(null)
  const [salesApproval, setSalesApproval] = useState<Approval | null>(null)
  useEffect(() => {
    if (!code) return
    const counted = (rows: Overview['rows']): Approval => {
      const units = rows.filter((r) => r.kind !== 'node')
      return { approved: units.filter((r) => r.status === 'approved').length, all: units.length }
    }
    api.overview(code).then(
      (o) => setApproval(counted(o.rows)),
      () => setApproval(null),
    )
    api.salesStatus(code).then(
      (o) => setSalesApproval(counted(o.rows)),
      () => setSalesApproval(null),
    )
  }, [code])
  const warning = finality(round.status, approval, salesApproval)

  const loadRuns = useCallback(() => {
    if (code) request<Run[]>(`/api/rounds/${encodeURIComponent(code)}/publish/runs`).then(setRuns, () => setRuns([]))
  }, [code])
  useEffect(loadRuns, [loadRuns])

  function choose(next: { scope: Scope }) {
    setScope(next.scope)
    setPreview(null)
    setNote(null)
  }

  async function makePreview() {
    setBusy(true)
    try {
      setPreview(await request<Preview>(`/api/rounds/${encodeURIComponent(code)}/publish/preview?scope=${scope}`))
      setNote(null)
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  async function publish() {
    if (!preview) return
    setBusy(true)
    try {
      const done = await request<Preview>(`/api/rounds/${encodeURIComponent(code)}/publish`, {
        method: 'POST',
        body: JSON.stringify({ scope, fingerprint: preview.fingerprint }),
      })
      setNote({
        kind: 'ok',
        text: `Published ${done.rows} rows: ${done.added} added, ${done.changed} changed, ${done.removed} removed.`,
      })
      setPreview(null)
      loadRuns()
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
      setPreview(null)
    } finally {
      setBusy(false)
    }
  }

  // Investments change apart from the plan values (ADR 0028).
  const nothing = preview && preview.added + preview.changed + preview.removed === 0 && !preview.capex_changed && !preview.sales_changed
  const file = (fmt: string) =>
    `/api/rounds/${encodeURIComponent(code)}/export.${fmt}?scope=${scope}${table === 'amounts' ? '' : `&table=${table}`}`
  return (
    <div className="su">
      <PageHeader eyebrow="Publishing" title={round.name} />

      <div className="pb-layout">
        <div className="su-col">
          <section className="su-card">
            <h3>
              <span className="su-step">1</span> What to publish
            </h3>
            <p className="su-hint">
              {round.actuals_through
                ? `Forecast values of ${round.name}, and the closed months’ actuals as they are now, marked origin “actual”: together the full year. Filter origin “plan” for the forecast months only.`
                : `Plan values of ${round.name}. Actuals stay in the warehouse.`}
            </p>
            <div className="su-body">
              <div className="su-forms pb-scope" role="group" aria-label="Scope">
                <button type="button" aria-pressed={scope === 'approved'} onClick={() => choose({ scope: 'approved' })}>
                  Approved only
                </button>
                <button type="button" aria-pressed={scope === 'all'} onClick={() => choose({ scope: 'all' })}>
                  Whole round
                </button>
              </div>
              {warning && <div className="su-note warn pb-final">{warning}</div>}
              <p className="su-explain">
                {scope === 'approved'
                  ? 'Only approved cost centers and entities’ sales reach BI. One reopened since its last publish is removed.'
                  : 'Every current value, drafts included. Each row carries its cost center’s or entity’s status, so BI can filter.'}
              </p>
            </div>
          </section>

          <section className="su-card">
            <h3>
              <span className="su-step">2</span> Download
            </h3>
            <p className="su-hint">
              The rows of one published table as a file, in the scope above; master data as a zip of the dimension tables. Writes nothing.
            </p>
            <div className="su-body su-row">
              <Select<Download> variant="pill" label="Table" value={table} options={TABLES} onChange={setTable} />
              <a className="su-btn" href={file('csv')} download>
                CSV
              </a>
              <a className="su-btn" href={file('parquet')} download>
                Parquet
              </a>
            </div>
          </section>

          <section className="su-card">
            <h3>
              <span className="su-step">3</span> Publish to planlayer_out
            </h3>
            <p className="su-hint">Replaces this round’s rows in the output, where BI reads them. Preview first.</p>
            <div className="su-body su-row">
              <button type="button" className="su-btn" disabled={busy || !code} onClick={() => void makePreview()}>
                {preview ? 'Preview again' : 'Preview publish'}
              </button>
              <button type="button" className="su-btn primary" disabled={busy || !preview || !!nothing} onClick={() => void publish()}>
                {preview && !nothing
                  ? preview.added + preview.changed + preview.removed > 0
                    ? `Publish: +${preview.added} ~${preview.changed} −${preview.removed}`
                    : preview.sales_changed && preview.capex_changed
                      ? 'Publish changes'
                      : preview.sales_changed
                        ? 'Publish sales'
                        : 'Publish investments'
                  : 'Publish'}
              </button>
            </div>
            {note && (
              <div className={`su-note ${note.kind}`} style={{ margin: '12px 0 0 32px' }}>
                {note.text}
              </div>
            )}
          </section>

          <section className="su-card">
            <h3>Recent runs</h3>
            <ul className="su-list" style={{ marginTop: 10 }}>
              {runs.map((r) => (
                <li key={r.id}>
                  <span className="grow">
                    {new Date(r.started_at).toLocaleString()} · {r.scope === 'approved' ? 'approved' : 'whole round'}
                    <span className="pb-muted"> · {r.actor}</span>
                  </span>
                  {r.finished_at ? (
                    <span className="pb-counts">
                      {r.rows} rows · <b className="add">+{r.added}</b> <b className="chg">~{r.changed}</b>{' '}
                      <b className="rem">−{r.removed}</b>
                    </span>
                  ) : (
                    <span className="pb-failed">did not finish</span>
                  )}
                </li>
              ))}
              {runs.length === 0 && <li className="su-empty">Not published yet.</li>}
            </ul>
          </section>
        </div>

        <section className="pv pb-preview" aria-label="Publish preview">
          <div className="pv-label">
            <span className="su-eyebrow">What this run would do</span>
            <span className="pv-sample">{preview ? (preview.scope === 'approved' ? 'approved only' : 'whole round') : ''}</span>
          </div>
          {!preview && <div className="pb-empty">Preview a publish to see every row it adds, changes and removes.</div>}
          {preview && (
            <>
              <div className="tiles pb-tiles">
                <Tile label="added" value={number(preview.added)} tone="add" />
                <Tile label="changed" value={number(preview.changed)} tone="chg" />
                <Tile label="removed" value={number(preview.removed)} tone="rem" />
                <Tile label="unchanged" value={number(preview.unchanged)} tone="same" />
              </div>
              <div className="pv-notes">
                {nothing && <div className="su-note ok">The output already holds exactly these rows. Nothing to publish.</div>}
                {(preview.hours_rows > 0 ||
                  preview.workforce_rows > 0 ||
                  preview.capex_rows > 0 ||
                  preview.capex_changed ||
                  preview.sales_rows > 0 ||
                  preview.sales_changed) && (
                  <div className="su-hint">
                    With them:{' '}
                    {[
                      preview.hours_rows > 0 && `${number(preview.hours_rows)} rows of planned hours`,
                      preview.workforce_rows > 0 && `${number(preview.workforce_rows)} rows of FTE and headcount (no names)`,
                      (preview.capex_rows > 0 || preview.capex_changed) &&
                        (preview.capex_rows > 0
                          ? `${number(preview.capex_rows)} investments${preview.capex_changed ? ' (changed)' : ''}`
                          : 'investments removed'),
                      preview.cash_out_rows > 0 && `${number(preview.cash_out_rows)} rows of cash out`,
                      (preview.sales_rows > 0 || preview.sales_changed) &&
                        (preview.sales_rows > 0
                          ? `${number(preview.sales_rows)} rows of sales${preview.sales_changed ? ' (changed)' : ''}`
                          : 'sales removed'),
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                    .
                  </div>
                )}
                {preview.changed + preview.removed > 0 && (
                  <div className="su-note warn">
                    {preview.changed > 0 && `${preview.changed} existing row${preview.changed === 1 ? '' : 's'} will be overwritten`}
                    {preview.changed > 0 && preview.removed > 0 && ', '}
                    {preview.removed > 0 && `${preview.removed} removed`}. BI sees the change at once.
                  </div>
                )}
              </div>
              {preview.cost_centers.length > 0 && (
                <div className="pv-scroll">
                  <table className="pv-table pb-table">
                    <thead>
                      <tr>
                        <th className="acc">Cost center</th>
                        <th>added</th>
                        <th>changed</th>
                        <th>removed</th>
                        <th>unchanged</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...preview.cost_centers]
                        .sort((a, b) => b.added + b.changed + b.removed - (a.added + a.changed + a.removed))
                        .map((c) => (
                          <tr key={c.code}>
                            <td className="acc">{c.code}</td>
                            <td className="pv-num add">{c.added || ''}</td>
                            <td className="pv-num chg">{c.changed || ''}</td>
                            <td className="pv-num rem">{c.removed || ''}</td>
                            <td className="pv-num pb-muted">{c.unchanged || ''}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              )}
              {preview.changes.length > 0 && (
                <div className="pv-scroll">
                  <table className="pv-table pb-table">
                    <thead>
                      <tr>
                        <th className="acc">Row</th>
                        <th>Month</th>
                        <th>In the output</th>
                        <th>After publishing</th>
                      </tr>
                    </thead>
                    <tbody>
                      {preview.changes.map((c, i) => (
                        <tr key={i}>
                          <td className="acc">
                            <span className={`pb-kind ${c.kind}`}>{c.kind}</span> {c.cost_center_code} · {c.account_code}
                          </td>
                          <td className="pv-num">{MONTH.format(new Date(c.period))}</td>
                          <td className={`pv-num ${c.kind === 'added' ? 'pb-muted' : ''}`}>{amount(c.old)}</td>
                          <td className={`pv-num ${c.kind === 'removed' ? 'pb-muted' : ''}`}>{amount(c.new)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {preview.added + preview.changed + preview.removed > preview.changes.length && (
                    <div className="pb-empty">
                      Showing the first {preview.changes.length} of {preview.added + preview.changed + preview.removed} changes.
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  )
}

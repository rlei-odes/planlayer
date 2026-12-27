import { plural, t } from '@lingui/core/macro'
import { useCallback, useEffect, useState } from 'react'
import { detail, number } from './amounts'
import { api, checkSession, detailOf, fetchApi, type Overview, type Version, errorText } from './api'
import PageHeader from './PageHeader'
import Select from './Select'
import type * as S from './schema'
import Tile from './Tile'
import { DATE_LOCALE, LOCALE, andList } from './locale'

// Publishing (ADR 0011): download a round's plan values, or preview and run a publish into
// planlayer_out. The preview shows every row added, changed and removed before anything is
// written; the run refuses if anything changed since.

type Scope = S.PublishRunIn['scope']
type Preview = S.PublishPreviewOut
type Run = S.PublishRunOut
type Download = 'amounts' | 'hours' | 'workforce' | 'investments' | 'cash_out' | 'sales' | 'master_data'

const TABLES: { value: Download; label: string; hint: string }[] = [
  { value: 'amounts', label: t`Amounts`, hint: 'fact_plan_cost_center' },
  { value: 'hours', label: t`Hours`, hint: 'fact_plan_capacity' },
  { value: 'workforce', label: t`Workforce`, hint: 'fact_plan_workforce' },
  { value: 'investments', label: t`Investments`, hint: 'fact_plan_capex' },
  { value: 'cash_out', label: t`Cash out`, hint: 'fact_plan_cash_out' },
  { value: 'sales', label: t`Sales`, hint: 'fact_plan_sales' },
  { value: 'master_data', label: t`Master data`, hint: t`dim_ tables, zipped` },
]

const MONTH = new Intl.DateTimeFormat(LOCALE, { month: 'short', year: 'numeric', timeZone: 'UTC' })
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
    open(centers) && centers ? t`${{ approved: centers.approved }} of ${{ total: centers.all }} cost centers` : '',
    open(sales) && sales
      ? plural(
          { all: sales.all },
          { one: `sales of ${{ approved: sales.approved }} of # entity`, other: `sales of ${{ approved: sales.approved }} of # entities` },
        )
      : '',
  ].filter(Boolean)
  const pending = parts.length ? t`Approved: ${{ parts: andList(parts) }}.` : ''
  switch (status) {
    case 'setup':
      return t`The round is in setup: these are draft numbers.`
    case 'open':
      return [t`The round is open: its numbers can still change.`, pending].filter(Boolean).join(' ')
    default:
      return pending ? `${t`The round is closed.`} ${pending}` : null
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
        text: t`Published ${{ rows: number(done.rows) }} rows: ${{ added: number(done.added) }} added, ${{ changed: number(done.changed) }} changed, ${{ removed: number(done.removed) }} removed.`,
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
      <PageHeader eyebrow={t`Publishing`} title={round.name} />

      <div className="pb-layout">
        <div className="su-col">
          <section className="su-card">
            <h3>
              <span className="su-step">1</span> {t`What to publish`}
            </h3>
            <p className="su-hint">
              {round.actuals_through
                ? t`The forecast of ${{ name: round.name }} and the actuals of its closed months, marked by origin.`
                : t`Plan values of ${{ name: round.name }}. Actuals stay in the warehouse.`}
            </p>
            <div className="su-body">
              <div className="su-forms pb-scope" role="group" aria-label={t`Scope`}>
                <button type="button" aria-pressed={scope === 'approved'} onClick={() => choose({ scope: 'approved' })}>
                  {t`Approved only`}
                </button>
                <button type="button" aria-pressed={scope === 'all'} onClick={() => choose({ scope: 'all' })}>
                  {t`Whole round`}
                </button>
              </div>
              {warning && <div className="su-note warn pb-final">{warning}</div>}
              <p className="su-explain">
                {scope === 'approved'
                  ? t`Only approved cost centers and entities’ sales reach BI. One reopened since its last publish is removed.`
                  : t`Every current value, drafts included. Each row carries its cost center’s or entity’s status, so BI can filter.`}
              </p>
            </div>
          </section>

          <section className="su-card">
            <h3>
              <span className="su-step">2</span> {t`Download`}
            </h3>
            <p className="su-hint">
              {t`The rows of one published table as a file, in the scope above; master data as a zip of the dimension tables. Writes nothing.`}
            </p>
            <div className="su-body su-row">
              <Select<Download> variant="pill" label={t`Table`} value={table} options={TABLES} onChange={setTable} />
              <a className="su-btn" href={file('csv')} download>
                {t`CSV`}
              </a>
              <a className="su-btn" href={file('parquet')} download>
                {t`Parquet`}
              </a>
            </div>
          </section>

          <section className="su-card">
            <h3>
              <span className="su-step">3</span> {t`Publish to planlayer_out`}
            </h3>
            <p className="su-hint">{t`Replaces this round’s rows in the output, where BI reads them. Preview first.`}</p>
            <div className="su-body su-row">
              <button type="button" className="su-btn" disabled={busy || !code} onClick={() => void makePreview()}>
                {preview ? t`Preview again` : t`Preview publish`}
              </button>
              <button type="button" className="su-btn primary" disabled={busy || !preview || !!nothing} onClick={() => void publish()}>
                {preview && !nothing
                  ? preview.added + preview.changed + preview.removed > 0
                    ? `Publish: +${preview.added} ~${preview.changed} −${preview.removed}`
                    : preview.sales_changed && preview.capex_changed
                      ? t`Publish changes`
                      : preview.sales_changed
                        ? t`Publish sales`
                        : t`Publish investments`
                  : t`Publish`}
              </button>
            </div>
            {note && (
              <div className={`su-note ${note.kind}`} style={{ margin: '12px 0 0 32px' }}>
                {note.text}
              </div>
            )}
          </section>

          <section className="su-card">
            <h3>{t`Recent runs`}</h3>
            <ul className="su-list" style={{ marginTop: 10 }}>
              {runs.map((r) => (
                <li key={r.id}>
                  <span className="grow">
                    {new Date(r.started_at).toLocaleString(DATE_LOCALE)} ·{' '}
                    {r.scope === 'approved'
                      ? t({ message: 'approved', context: 'scope', comment: 'published: only what is approved' })
                      : t`whole round`}
                    <span className="pb-muted"> · {r.actor}</span>
                  </span>
                  {r.finished_at ? (
                    <span className="pb-counts">
                      {plural(
                        { count: r.rows ?? 0 },
                        { one: `${{ number: number(r.rows ?? 0) }} row`, other: `${{ number: number(r.rows ?? 0) }} rows` },
                      )}{' '}
                      · <b className="add">+{number(r.added ?? 0)}</b> <b className="chg">~{number(r.changed ?? 0)}</b>{' '}
                      <b className="rem">−{number(r.removed ?? 0)}</b>
                    </span>
                  ) : (
                    <span className="pb-failed">{t`did not finish`}</span>
                  )}
                </li>
              ))}
              {runs.length === 0 && <li className="su-empty">{t`Not published yet.`}</li>}
            </ul>
          </section>
        </div>

        <section className="pv pb-preview" aria-label={t`Publish preview`}>
          <div className="pv-label">
            <span className="su-eyebrow">{t`What this run would do`}</span>
            <span className="pv-sample">{preview ? (preview.scope === 'approved' ? t`approved only` : t`whole round`) : ''}</span>
          </div>
          {!preview && <div className="pb-empty">{t`Preview a publish to see every row it adds, changes and removes.`}</div>}
          {preview && (
            <>
              <div className="tiles pb-tiles">
                <Tile label={t`added`} value={number(preview.added)} tone="add" />
                <Tile label={t`changed`} value={number(preview.changed)} tone="chg" />
                <Tile label={t`removed`} value={number(preview.removed)} tone="rem" />
                <Tile label={t`unchanged`} value={number(preview.unchanged)} tone="same" />
              </div>
              <div className="pv-notes">
                {nothing && <div className="su-note ok">{t`The output already holds exactly these rows. Nothing to publish.`}</div>}
                {(preview.hours_rows > 0 ||
                  preview.workforce_rows > 0 ||
                  preview.capex_rows > 0 ||
                  preview.capex_changed ||
                  preview.sales_rows > 0 ||
                  preview.sales_changed) && (
                  <div className="su-hint">
                    {t`With them:`}{' '}
                    {[
                      preview.hours_rows > 0 && t`${{ hours_rows: number(preview.hours_rows) }} rows of planned hours`,
                      preview.workforce_rows > 0 &&
                        t`${{ workforce_rows: number(preview.workforce_rows) }} rows of FTE and headcount (no names)`,
                      (preview.capex_rows > 0 || preview.capex_changed) &&
                        (preview.capex_rows > 0
                          ? preview.capex_changed
                            ? t`${{ count: number(preview.capex_rows) }} investments (changed)`
                            : t`${{ count: number(preview.capex_rows) }} investments`
                          : t`investments removed`),
                      preview.cash_out_rows > 0 && t`${{ cash_out_rows: number(preview.cash_out_rows) }} rows of cash out`,
                      (preview.sales_rows > 0 || preview.sales_changed) &&
                        (preview.sales_rows > 0
                          ? preview.sales_changed
                            ? t`${{ count: number(preview.sales_rows) }} rows of sales (changed)`
                            : t`${{ count: number(preview.sales_rows) }} rows of sales`
                          : t`sales removed`),
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                    .
                  </div>
                )}
                {preview.changed + preview.removed > 0 && (
                  <div className="su-note warn">
                    {[
                      preview.changed > 0 &&
                        plural(
                          { count: preview.changed },
                          {
                            one: `${{ number: number(preview.changed) }} existing row will be overwritten`,
                            other: `${{ number: number(preview.changed) }} existing rows will be overwritten`,
                          },
                        ),
                      preview.removed > 0 &&
                        plural(
                          { count: preview.removed },
                          {
                            one: `${{ number: number(preview.removed) }} row removed`,
                            other: `${{ number: number(preview.removed) }} rows removed`,
                          },
                        ),
                    ]
                      .filter(Boolean)
                      .join(', ')}
                    . {t`BI sees the change at once.`}
                  </div>
                )}
              </div>
              {preview.cost_centers.length > 0 && (
                <div className="pv-scroll">
                  <table className="pv-table pb-table">
                    <thead>
                      <tr>
                        <th className="acc">{t`Cost center`}</th>
                        <th>{t`added`}</th>
                        <th>{t`changed`}</th>
                        <th>{t`removed`}</th>
                        <th>{t`unchanged`}</th>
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
                        <th className="acc">{t`Row`}</th>
                        <th>{t`Month`}</th>
                        <th>{t`In the output`}</th>
                        <th>{t`After publishing`}</th>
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
                      {t`Showing the first ${{ count: number(preview.changes.length) }} of ${{ total: number(preview.added + preview.changed + preview.removed) }} changes.`}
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

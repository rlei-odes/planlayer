import { plural, t } from '@lingui/core/macro'
import { Trans } from '@lingui/react/macro'
import { Suspense, lazy, useCallback, useEffect, useMemo, useState } from 'react'
import ConfirmButton from './ConfirmButton'
import { api, type Dataset, type DatasetInfo, type Hierarchy, type Mapping, type Preview, errorText } from './api'
import { CheckIcon, RobotIcon } from './icons'
import Select, { type Option } from './Select'
import type { SourceTable } from './SqlEditor'
import { LIMIT } from './limits'
import { useUnsaved } from './unsaved'
import type * as S from './schema'
import { sourcePrompt } from './sourcePrompt'
import { type Note, DAY, DATASET_LABEL } from './masterData'
import { DATE_LOCALE } from './locale'

// Master data: the admin's query per dataset with named columns, and the source's status (ADR 0012).

// Datasets grouped by the module that needs them, so the admin sees what a setup requires.
const DATASET_GROUPS: { title: string; hint: string; datasets: Dataset[] }[] = [
  {
    title: t`Master data`,
    hint: t`Used by every planning module. Members the source stops delivering are kept.`,
    datasets: ['entities', 'cost_centers', 'accounts'],
  },
  {
    title: t`Cost center planning`,
    hint: t`Actuals for the comparison columns and as the reference for spreading year totals.`,
    datasets: ['actuals'],
  },
  {
    title: t`Capacity planning`,
    hint: t`Only needed when productive cost centers plan their work centers’ hours.`,
    datasets: ['activity_types', 'work_centers', 'work_center_rates', 'capacity_actuals'],
  },
  {
    title: t`Workforce planning`,
    hint: t`Only needed when a round plans FTE, headcount or positions. Staff types come seeded (Employee, Apprentice, Temporary, Freelancer); map them only if HR has its own.`,
    datasets: ['staff_types', 'staff_categories', 'staff', 'workforce_actuals'],
  },
  {
    title: t`Sales planning`,
    hint: t`Only needed when a round plans sales or order intake. Map the dimensions its lines are planned by.`,
    datasets: ['business_lines', 'customers', 'products', 'countries', 'sales_actuals'],
  },
]

// Values per period: synced for a window of fiscal years, chosen on Sync.
const PERIOD_DATASETS: Dataset[] = ['actuals', 'capacity_actuals', 'workforce_actuals', 'sales_actuals']

export default function Sources() {
  const [datasets, setDatasets] = useState<DatasetInfo[]>([])
  const [error, setError] = useState<string | null>(null)
  // The connection, for the query prompts: which database and schemas the source role reads.
  const [source, setSource] = useState<S.SourceStatusOut | null>(null)
  const load = useCallback(() => {
    api.datasets().then(setDatasets, (e: unknown) => setError(errorText(e)))
  }, [])
  useEffect(load, [load])
  // The tables and views queries can read, for the list and the query editors; read again with
  // each connection check.
  const [tables, setTables] = useState<S.SourceTableOut[] | null>(null)
  const [tablesError, setTablesError] = useState<string | null>(null)
  useEffect(() => {
    if (!source?.ok) return
    api.sourceTables().then(
      (entry) => {
        setTables(entry.tables ?? [])
        setTablesError(entry.error ?? null)
      },
      (e: unknown) => setTablesError(errorText(e)),
    )
  }, [source])
  // Postgres's default search path: the schema named as the role, then public.
  const user = source?.user
  const searchPath = useMemo(() => (user ? [user, 'public'] : ['public']), [user])
  const sql = useMemo(() => ({ tables: tables ?? [], searchPath }), [tables, searchPath])
  return (
    <div className="su-col">
      {error && <div className="su-note error">{error}</div>}
      <SourceStatus onStatus={setSource} />
      <div className="su-note">
        {t`Map each query's result columns to their fields. Every dataset is optional: without a source, add records by hand under Records.`}
      </div>
      {source?.ok && <SourceTables tables={tables} error={tablesError} />}
      {DATASET_GROUPS.map((g) => (
        <div className="md-group" key={g.title}>
          <div className="md-group-head">
            <h3>{g.title}</h3>
            <span className="ink-3">{g.hint}</span>
          </div>
          {datasets
            .filter((d) => g.datasets.includes(d.dataset))
            .map((d) => (
              <DatasetEditor key={d.dataset} info={d} source={source} sql={sql} onSaved={load} />
            ))}
        </div>
      ))}
    </div>
  )
}

/** Whether the source connection works, and where it lands. */

const CHECKED_AT = new Intl.DateTimeFormat(DATE_LOCALE, { hour: '2-digit', minute: '2-digit' })

function SourceStatus({ onStatus }: { onStatus: (s: S.SourceStatusOut) => void }) {
  const [status, setStatus] = useState<S.SourceStatusOut | null>(null)
  const [error, setError] = useState<string | null>(null)
  // A check asked for by the button keeps the last result shown and says when it ran.
  const [checking, setChecking] = useState(false)
  const [checkedAt, setCheckedAt] = useState<Date | null>(null)
  const fetchStatus = useCallback(
    () =>
      api.sourceStatus().then(
        (s) => {
          setStatus(s)
          onStatus(s)
        },
        (e: unknown) => setError(errorText(e)),
      ),
    [onStatus],
  )
  useEffect(() => void fetchStatus(), [fetchStatus])
  const check = () => {
    setChecking(true)
    void fetchStatus().finally(() => {
      setChecking(false)
      setCheckedAt(new Date())
    })
  }
  if (error) return <div className="su-note error">{error}</div>
  // The output schema is listed last, as the destination: publishing writes there, nothing reads it.
  const schemas = [...(status?.schemas ?? [])].sort((a, b) => Number(a.destination) - Number(b.destination))
  const readable = schemas.some((s) => !s.destination && s.relations > 0)
  const state = status === null ? '' : !status.ok || status.reaches_own ? 'error' : readable ? 'ok' : 'warn'
  return (
    <div className={`su-note md-source ${state}`}>
      <span>
        {status === null && t`Connecting to the source…`}
        {status?.ok && (
          <>
            <strong>{readable ? t`Connected` : t`Connected, nothing to read`}</strong>:{' '}
            <Trans>
              database <code>{status.database}</code> as <code>{status.user}</code>
            </Trans>
            , {status.server}
            {status.app_store && (
              <>
                <Trans>
                  , the app store’s own database (<code>PLANLAYER_SOURCE_DATABASE_URL</code> is unset)
                </Trans>
              </>
            )}
            . {t`Schemas:`}{' '}
            {schemas.length
              ? schemas.map((s, i) => (
                  <span key={s.name}>
                    {i > 0 && ', '}
                    <code>{s.name}</code> (
                    {s.destination
                      ? t`destination`
                      : s.relations
                        ? plural({ count: s.relations }, { one: '# table or view', other: '# tables or views' })
                        : t`empty`}
                    )
                  </span>
                ))
              : t`none`}
            .{!readable && ` ${t`Grant this role SELECT on the tables or views to read.`}`}
            {status.reaches_own && (
              <>
                <Trans>
                  {' '}
                  <strong>Queries are refused:</strong> this role can read Planlayer’s own data. Connect{' '}
                  <code>PLANLAYER_SOURCE_DATABASE_URL</code> as a role that reads only the source, such as the source role of{' '}
                  <code>install.sql</code>.
                </Trans>
              </>
            )}
          </>
        )}
        {status && !status.ok && (
          <>
            <strong>{t`No connection to the source:`}</strong> {status.error}.{' '}
            <Trans>
              It comes from <code>PLANLAYER_SOURCE_DATABASE_URL</code>, or the app store’s connection when that is unset.
            </Trans>
          </>
        )}
      </span>
      <span className="md-check">
        {checkedAt && !checking && (
          <span>
            {status?.ok ? '✓ ' : ''}
            {t`Checked ${{ time: CHECKED_AT.format(checkedAt) }}`}
          </span>
        )}
        <button type="button" className="su-btn" disabled={status === null || checking} onClick={check}>
          {checking ? t`Checking…` : t`Check`}
        </button>
      </span>
    </div>
  )
}

/** The tables and views a query can read, by schema. */

function SourceTables({ tables, error }: { tables: S.SourceTableOut[] | null; error: string | null }) {
  const schemas = new Map<string, S.SourceTableOut[]>()
  for (const entry of tables ?? []) schemas.set(entry.schema, [...(schemas.get(entry.schema) ?? []), entry])
  return (
    <div className="md-group">
      <div className="md-group-head">
        <h3>{t`Source tables`}</h3>
        <span className="ink-3">{t`The tables and views queries can read. Write them as schema.table.`}</span>
      </div>
      <section className="su-card md-tables">
        {error && <div className="su-note error">{error}</div>}
        {tables === null && !error && <span className="ink-3">{t`Reading the source…`}</span>}
        {tables?.length === 0 && <span className="ink-3">{t`None: this role may not read any table or view yet.`}</span>}
        {[...schemas].map(([schema, list]) => (
          <details key={schema} className="md-changes" open={schemas.size === 1}>
            <summary>
              {schema} <span className="ink-3">{list.length}</span>
            </summary>
            <ul className="md-table-list">
              {list.map((entry) => (
                <li key={entry.name}>
                  <code>{entry.name}</code>
                  {entry.view && <span className="su-pill neutral">{t`view`}</span>}
                </li>
              ))}
            </ul>
          </details>
        ))}
      </section>
    </div>
  )
}

// The query editor (CodeMirror) loads with the first open dataset, not with the app: only admins
// on Sources use it.
const SqlEditor = lazy(() => import('./SqlEditor'))

const EMPTY: Mapping = { query: '', fields: {}, hierarchy: null }

/** A mapping as saved: unmapped fields dropped, fields in a fixed order, so an edit and its undo
 * compare equal. */

function normal(m: Mapping): string {
  const fields = Object.fromEntries(
    Object.entries(m.fields)
      .filter(([, c]) => c)
      .sort(([a], [b]) => a.localeCompare(b)),
  )
  return JSON.stringify({ query: m.query.trim(), fields, hierarchy: m.hierarchy })
}

// What a field must hold, where the type alone doesn't say.
const FIELD_HINT: Record<string, string> = {
  period: t`any day counts as its month`,
  valid_from: t`a date, a timestamp or text like 2026-01-01`,
  valid_to: t`a date, a timestamp or text like 2026-12-31`,
}

function DatasetEditor({
  info,
  source,
  sql,
  onSaved,
}: {
  info: DatasetInfo
  source: S.SourceStatusOut | null
  sql: { tables: SourceTable[]; searchPath: string[] }
  onSaved: () => void
}) {
  const [open, setOpen] = useState(!info.mapping)
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    if (!copied) return
    const entry = window.setTimeout(() => setCopied(false), 2000)
    return () => window.clearTimeout(entry)
  }, [copied])
  const copyPrompt = () =>
    void navigator.clipboard.writeText(sourcePrompt(info, source, m.query)).then(
      () => setCopied(true),
      () => setNote({ kind: 'error', text: t`The browser didn’t allow copying to the clipboard.` }),
    )
  const [m, setM] = useState<Mapping>(info.mapping ?? EMPTY)
  const dirty = normal(m) !== normal(info.mapping ?? EMPTY)
  // A dataset not mapped yet starts as a draft: it counts once something is typed.
  useUnsaved(dirty)
  const [columns, setColumns] = useState<string[]>(() => columnsOf(info.mapping))
  const [preview, setPreview] = useState<Preview | null>(null)
  const [note, setNote] = useState<Note | null>(null)

  async function run(mapped: boolean) {
    try {
      const p = await api.preview(info.dataset, m, mapped)
      setPreview(p)
      if (p.error) return setNote({ kind: 'error', text: p.error })
      setNote(null)
      if (mapped) return
      setColumns(p.columns)
      // Fields still unmapped take the column of their own name; nothing chosen is changed.
      const named = (name: string) => p.columns.find((c) => c.toLowerCase() === name)
      const added: Record<string, string> = {}
      for (const f of info.fields) {
        const c = m.fields[f.name] ? undefined : named(f.name)
        if (c) added[f.name] = c
      }
      const parent = m.hierarchy && 'parent' in m.hierarchy && !m.hierarchy.parent ? named('parent_code') : undefined
      const found = [...Object.keys(added), ...(parent ? ['parent'] : [])]
      if (!found.length) return
      // On the mapping as it is now: what was chosen while the preview ran stays.
      setM((cur) => {
        const fields = { ...cur.fields }
        for (const [f, c] of Object.entries(added)) if (!fields[f]) fields[f] = c
        const keep = !(cur.hierarchy && 'parent' in cur.hierarchy && !cur.hierarchy.parent)
        return { ...cur, fields, hierarchy: parent && !keep ? { parent } : cur.hierarchy }
      })
      setNote({ kind: 'ok', text: t`Mapped by name: ${{ value: found.join(', ') }}.` })
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    }
  }

  async function save() {
    try {
      await api.saveMapping(info.dataset, m)
      setNote({ kind: 'ok', text: t`Mapping saved. The next sync reads it.` })
      onSaved()
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    }
  }

  const columnOptions = (value: string): Option[] => [
    { value: '', label: t`– not mapped` },
    ...[...new Set([...columns, value].filter(Boolean))].map((c) => ({ value: c, label: c })),
  ]
  const choose = (value: string, onChange: (v: string) => void, label: string, disabled = false) => (
    <Select
      value={value}
      options={columnOptions(value)}
      onChange={onChange}
      label={label}
      placeholder={t`– not mapped`}
      disabled={disabled}
    />
  )
  // Staff (ADR 0025): pay is read from the source only while the admin switches it on.
  const payOff = info.pay_from_source === false
  async function switchPay(on: boolean) {
    try {
      await api.setPayFromSource(on)
      setNote({
        kind: 'ok',
        text: on
          ? t`Salaries from the source. The next sync replaces HR’s salaries.`
          : t`Salaries by HR upload. The sync no longer reads them.`,
      })
      onSaved()
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    }
  }
  const h = m.hierarchy
  const setH = (next: Hierarchy | null) => setM({ ...m, hierarchy: next })
  const mappedCount = info.fields.filter((f) => m.fields[f.name]).length

  return (
    <section className="su-card md-dataset">
      {open && (
        <button
          type="button"
          className="su-icon md-prompt"
          title={copied ? t`Prompt copied` : t`Copy a prompt for an AI agent that writes this query`}
          aria-label={t`Copy query prompt for ${{ dataset: DATASET_LABEL[info.dataset] }}`}
          onClick={copyPrompt}
        >
          {copied ? <CheckIcon /> : <RobotIcon />}
        </button>
      )}
      <button type="button" className="md-dataset-head" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <strong>{DATASET_LABEL[info.dataset]}</strong>
        <span className={`su-pill ${info.mapping ? 'approved' : 'neutral'}`}>{info.mapping ? t`Mapped` : t`Not mapped`}</span>
        {info.pay_from_source !== null && (
          <span className="su-pill neutral">{info.pay_from_source ? t`Salaries from the source` : t`Salaries by HR`}</span>
        )}
        {dirty && <span className="su-pill in_progress">{t`Unsaved changes`}</span>}
        <span className="ink-3">{t`${mappedCount} of ${{ count: info.fields.length }} fields`}</span>
        <svg className="md-chev" width="12" height="8" viewBox="0 0 10 6" aria-hidden="true">
          <path d="m1 1 4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
        </svg>
      </button>
      {open && (
        <div className="md-dataset-body">
          <div className="su-field">
            {t`Query`}
            <Suspense fallback={<div className="md-query-loading" />}>
              <SqlEditor
                maxLength={LIMIT.query}
                ariaLabel={t`Query for ${{ dataset: DATASET_LABEL[info.dataset] }}`}
                value={m.query}
                placeholder={'SELECT … FROM schema.table' /* not translated: SQL */}
                tables={sql.tables}
                searchPath={sql.searchPath}
                onChange={(query) => setM((prev) => ({ ...prev, query }))}
              />
            </Suspense>
          </div>
          {PERIOD_DATASETS.includes(info.dataset) && <PeriodFilter info={info} column={m.fields.period ?? ''} />}
          {info.dataset === 'actuals' && <NaturalSigns column={m.fields.amount ?? ''} />}
          <div className="su-row">
            <button type="button" className="su-btn" disabled={!m.query.trim()} onClick={() => void run(false)}>
              {t`Show columns`}
            </button>
            <span className="ink-3">
              {columns.length
                ? plural({ count: columns.length }, { one: '# column found', other: '# columns found' })
                : t`Run the query once to choose its columns below.`}
            </span>
          </div>

          {info.pay_from_source !== null && (
            <label className={`wf-mode md-pay${info.pay_from_source ? ' on' : ''}`}>
              <input type="checkbox" checked={info.pay_from_source} onChange={(e) => void switchPay(e.target.checked)} />
              <span>
                <strong>{t`Salaries from the source`}</strong>
                <span className="su-hint">
                  {info.pay_from_source
                    ? t`The sync reads ${{ value: info.pay_fields.join(', ') }}.`
                    : t`Off: HR uploads salaries on the Personnel costs page.`}
                </span>
              </span>
            </label>
          )}
          <div className="md-fields">
            {info.fields.map((f) => (
              <div className={`md-field${payOff && info.pay_fields.includes(f.name) ? ' md-off' : ''}`} key={f.name}>
                <span className="md-field-name">
                  {f.name}
                  {f.required && (
                    <span className="md-req" title={t`required`}>
                      *
                    </span>
                  )}
                  <span className="md-type" title={FIELD_HINT[f.name]}>
                    {f.type}
                  </span>
                  {FIELD_HINT[f.name] && <span className="md-field-hint">{FIELD_HINT[f.name]}</span>}
                  {payOff && info.pay_fields.includes(f.name) && <span className="md-field-hint">{t`not read`}</span>}
                </span>
                {choose(
                  m.fields[f.name] ?? '',
                  (v) => setM({ ...m, fields: { ...m.fields, [f.name]: v } }),
                  `${info.dataset} ${f.name}`,
                  payOff && info.pay_fields.includes(f.name),
                )}
              </div>
            ))}
            {info.has_hierarchy && (
              <div className="md-field md-hier">
                <span className="md-field-name">{t`hierarchy`}</span>
                <div>
                  <div className="seg" role="group" aria-label={t`${{ dataset: DATASET_LABEL[info.dataset] }} hierarchy form`}>
                    <button type="button" aria-pressed={!h} onClick={() => setH(null)}>
                      {t`None`}
                    </button>
                    <button type="button" aria-pressed={!!h && 'parent' in h} onClick={() => setH({ parent: '' })}>
                      {t`Parent column`}
                    </button>
                    <button type="button" aria-pressed={!!h && 'levels' in h} onClick={() => setH({ levels: [{ code: '', name: '' }] })}>
                      {t`Level columns`}
                    </button>
                  </div>
                  {h && 'parent' in h && (
                    <div className="md-levels">
                      {choose(h.parent, (v) => setH({ parent: v }), t`${{ dataset: DATASET_LABEL[info.dataset] }} parent`)}
                    </div>
                  )}
                  {h && 'levels' in h && (
                    <div className="md-levels">
                      {h.levels.map((lv, i) => (
                        <div className="md-level" key={i}>
                          <span className="ink-3">{t`Level ${{ level: i + 1 }}`}</span>
                          {choose(
                            lv.code,
                            (v) => setH({ levels: h.levels.map((x, j) => (j === i ? { ...x, code: v } : x)) }),
                            t`level ${{ level: i + 1 }} code`,
                          )}
                          {choose(
                            lv.name,
                            (v) => setH({ levels: h.levels.map((x, j) => (j === i ? { ...x, name: v } : x)) }),
                            t`level ${{ level: i + 1 }} name`,
                          )}
                          <button
                            type="button"
                            className="su-icon"
                            aria-label={t`Remove level ${{ level: i + 1 }}`}
                            onClick={() => setH({ levels: h.levels.filter((_, j) => j !== i) })}
                          >
                            ✕
                          </button>
                        </div>
                      ))}
                      <button type="button" className="su-btn sm" onClick={() => setH({ levels: [...h.levels, { code: '', name: '' }] })}>
                        {t`Add level`}
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>

          <div className="su-row md-actions">
            <button type="button" className="su-btn" disabled={!m.query.trim()} onClick={() => void run(true)}>
              {t`Preview as synced`}
            </button>
            <button type="button" className="su-btn primary" disabled={!dirty} onClick={() => void save()}>
              {t`Save mapping`}
            </button>
            <span className="ink-3">{dirty ? t`Unsaved changes: the sync reads the saved mapping.` : info.mapping ? t`Saved.` : ''}</span>
            {info.mapping && (
              <ConfirmButton
                label={t`Remove mapping`}
                confirmLabel={t`Remove the mapping`}
                className="su-btn ghost danger"
                onConfirm={() =>
                  api.deleteMapping(info.dataset).then(onSaved, (e: unknown) => setNote({ kind: 'error', text: errorText(e) }))
                }
              />
            )}
          </div>
          {note && <div className={`su-note ${note.kind}`}>{note.text}</div>}
          {preview && !preview.error && (
            <div className="tbl-card">
              <div className="tbl-scroll md-preview">
                <table className="tbl">
                  <thead>
                    <tr>
                      {/* A query may name two columns alike (SELECT a.code, b.code). */}
                      {preview.columns.map((c, i) => (
                        <th key={i}>{c}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {preview.rows.map((r, i) => (
                      <tr key={i}>
                        {r.map((v, j) => (
                          <td key={j}>{v ?? <span className="ink-3">null</span>}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

/** Actuals arrive in natural signs (T-7); a ledger-signed source turns them around in the query. */

function NaturalSigns({ column }: { column: string }) {
  const col = column || 'amount'
  return (
    <div className="su-hint md-period-hint">
      {t`Amounts in natural signs: costs, revenue and credits positive, a correction negative. A ledger in debit-positive signs turns revenue and credit accounts around in the query, by their type or number range:`}
      {/* not translated: SQL */}
      <pre className="md-filter">{`CASE WHEN account_type = 'revenue' OR account_code LIKE '89%'
     THEN -${col} ELSE ${col} END AS ${col}`}</pre>
    </div>
  )
}

/** The filter the sync adds to a query of values per period, on the column mapped to period. */

function PeriodFilter({ info, column }: { info: DatasetInfo; column: string }) {
  const w = info.window
  const col = column || t`‹period column›`
  return (
    <div className="su-hint md-period-hint">
      <Trans>
        Synced for a window of fiscal years; the years outside it stay as stored. Leave the years out of the query: the sync adds the filter
        on the column mapped to <strong>period</strong>, and the warehouse applies it.
      </Trans>
      {w ? (
        <>
          {' '}
          {t`With the default window, fiscal years ${{ first: w.first }} to ${{ last: w.last }}:`}
          <pre className="md-filter">
            {/* not translated: SQL */}
            {`SELECT … FROM (${t`your query`}) q
WHERE ${col} >= '${DAY.format(new Date(w.period_from))}' AND ${col} < '${DAY.format(new Date(w.before))}'`}
          </pre>
          {t`Other years are chosen on Sync.`}{' '}
        </>
      ) : (
        ` ${t`No round is in setup or open, so a sync replaces every year the query delivers.`} `
      )}
      <Trans>
        Multiple rows per month (for example journal or invoice lines) are summed in Planlayer; on large tables, aggregating by month with{' '}
        <code>GROUP BY</code> in the query is faster.
      </Trans>
    </div>
  )
}

function columnsOf(m: Mapping | null): string[] {
  if (!m) return []
  const h = m.hierarchy
  const fromH = !h ? [] : 'parent' in h ? [h.parent] : h.levels.flatMap((lv) => [lv.code, lv.name])
  return [...new Set([...Object.values(m.fields), ...fromH].filter(Boolean))]
}

// --- Sync ---------------------------------------------------------------------------------------

/** A long step in progress: what it does, and for how long it has been running. */

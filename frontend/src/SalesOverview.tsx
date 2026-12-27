import { plural, t } from '@lingui/core/macro'
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { useLatest } from './latest'
import { display, fromCents, numberFormat, toCents } from './amounts'
import {
  api,
  errorText,
  STATUS_LABEL,
  statusCount,
  type SalesDimension,
  type SalesFigure,
  type SalesOverview as Data,
  type SalesReviewRow,
  type SalesUnit,
  type Status,
} from './api'
import { useScale } from './numberContext'
import { SheetScale } from './NumberFormat'
import { Decisions } from './OverviewPage'
import PageHeader from './PageHeader'
import { percentText } from './review'
import Select from './Select'
import { inSentence } from './locale'

// The Overview for sales (ADR 0043): one figure's year totals of every entity the user reads, or
// of one, by a dimension of the round's lines, against last year's actuals. Clicking a row opens
// the entities behind it beside the table, with the reviewer's decisions on each.

type Note = { kind: 'ok' | 'error'; text: string }

const ALL = ''
const FIGURE_LABEL: Record<SalesFigure, string> = { sales: t`Sales`, order_intake: t`Order intake` }
const DIMENSION_LABEL: Record<SalesDimension, string> = {
  business_line: t`Business line`,
  customer: t`Customer`,
  product: t`Product`,
  country: t`Country`,
}

/** More sales than last year is favourable. */
function tone(deviation: string | null): string {
  if (deviation === null || /^-?0(\.0+)?$/.test(deviation)) return ''
  return deviation.startsWith('-') ? 'rv-bad' : 'rv-good'
}

export default function SalesOverview({
  version,
  onOpenSheet,
  moduleSwitch,
}: {
  version: string
  onOpenSheet: (entity: string) => void
  moduleSwitch?: ReactNode
}) {
  useScale() // re-render when the scale changes
  const [units, setUnits] = useState<SalesUnit[]>([])
  const [entity, setEntity] = useState(ALL)
  const [figure, setFigure] = useState<SalesFigure | null>(null)
  const [by, setBy] = useState<SalesDimension | null>(null)
  const [data, setData] = useState<Data | null>(null)
  const [note, setNote] = useState<Note | null>(null)
  const [picked, setPicked] = useState<string | null>(null)
  const latest = useLatest()

  useEffect(() => {
    api.salesEntities(version).then(setUnits, (e: unknown) => setNote({ kind: 'error', text: errorText(e) }))
  }, [version])
  const load = useCallback(() => {
    latest(api.salesOverview(version, { entity: entity || null, figure, by })).then(setData, (e: unknown) =>
      setNote({ kind: 'error', text: errorText(e) }),
    )
  }, [version, entity, figure, by, latest])
  useEffect(load, [load])

  if (!data) return note ? <div className="su-note error">{note.text}</div> : null
  const shown = numberFormat()
  const amount = (v: string | null) => display(v, shown)
  const fy = data.round.fiscal_year
  const planLabel = `${data.round.kind === 'forecast' ? t`Forecast` : t`Plan`} ${fy}`
  const single = data.entity !== null ? data.entities[0] : null
  const statusOf = new Map(data.entities.map((e) => [e.code, e]))
  const counts = data.entities.reduce<Partial<Record<Status, number>>>((c, e) => ({ ...c, [e.status]: (c[e.status] ?? 0) + 1 }), {})
  const act = (code: string) => (action: Parameters<typeof api.salesAct>[1]['action'], comment: string | null) =>
    api.salesAct(version, { action, entities: [code], comment })
  const done = (text: string) => {
    setNote({ kind: 'ok', text })
    load()
  }
  const failed = (text: string) => setNote({ kind: 'error', text })
  const row = (r: SalesReviewRow, total = false) => (
    <tr key={total ? ':total' : r.code} className={total ? 'rv-tot rv-tot-sum rv-tot-first' : picked === r.code ? 'rv-picked' : undefined}>
      <td className="rv-name" title={total ? undefined : `${r.code} ${r.name}`}>
        {!total && !r.code.startsWith('-') && <span className="pl-code">{r.code}</span>}
        {r.name}
      </td>
      <td className="num rv-cmp rv-ref">{amount(r.prior)}</td>
      <td className={`num rv-plan${total ? '' : ' rv-pick'}`} onClick={total ? undefined : () => setPicked(r.code)}>
        {total ? (
          amount(r.plan)
        ) : (
          <button type="button" className="tbl-open" aria-pressed={picked === r.code} onClick={() => setPicked(r.code)}>
            {amount(r.plan)}
          </button>
        )}
      </td>
      <td className={`num rv-dev ${tone(r.deviation)}`}>{amount(r.deviation)}</td>
      <td className={`num rv-pct ${tone(r.deviation)}`}>{percentText(r.percent)}</td>
    </tr>
  )
  const pickedRow = data.rows.find((r) => r.code === picked) ?? null

  return (
    <div className="su rv rv-ov">
      <PageHeader
        eyebrow={t`Overview · ${{ name: data.round.name }}`}
        title={
          <Select
            variant="title"
            label={t`Entity`}
            value={entity}
            options={[
              { value: ALL, label: t`All entities`, strong: true },
              ...units.map((u) => ({ value: u.code, label: `${u.code} ${u.name}`, depth: 1 })),
            ]}
            onChange={(code) => {
              setPicked(null)
              setEntity(code)
            }}
          />
        }
        sub={
          single ? (
            <span className="rv-count first">
              <i className={`su-dot ${single.status}`} />
              {STATUS_LABEL[single.status]}
            </span>
          ) : (
            <>
              {plural({ count: data.entities.length }, { one: '# entity', other: '# entities' })}
              {(Object.entries(counts) as [Status, number][]).map(([s, n]) => (
                <span key={s} className="rv-count">
                  <i className={`su-dot ${s}`} />
                  {statusCount(s, n)}
                </span>
              ))}
            </>
          )
        }
        actions={
          <>
            {moduleSwitch}
            {single && (
              <Decisions
                key={single.code}
                cc={single.code}
                actions={single.actions}
                act={act(single.code)}
                onDone={done}
                onError={failed}
              />
            )}
            <SheetScale />
          </>
        }
        tabs={
          <>
            {data.figures.length > 1 && (
              <div className="seg" role="group" aria-label={t`Figure`}>
                {data.figures.map((f) => (
                  <button key={f} type="button" aria-pressed={data.figure === f} onClick={() => setFigure(f)}>
                    {FIGURE_LABEL[f]}
                  </button>
                ))}
              </div>
            )}
            {data.dimensions.length > 1 && (
              <div className="seg" role="group" aria-label={t`Rows`}>
                {data.dimensions.map((d) => (
                  <button
                    key={d}
                    type="button"
                    aria-pressed={data.by === d}
                    onClick={() => {
                      setPicked(null)
                      setBy(d)
                    }}
                  >
                    {t`By ${{ dimension: inSentence(DIMENSION_LABEL[d]) }}`}
                  </button>
                ))}
              </div>
            )}
          </>
        }
      />
      <p className="su-hint rv-hint">{t`Year totals of the sales sheets you read, against last year’s actuals.`}</p>
      {note && <div className={`su-note ${note.kind} rv-note`}>{note.text}</div>}
      <div className="rv-layout">
        <div className="su-card rv-card">
          <div className="rv-scroll">
            <table className="tbl rv-table">
              <thead>
                <tr>
                  <th className="rv-name-col">{DIMENSION_LABEL[data.by]}</th>
                  <th className="num rv-cmp rv-ref">{t`Actuals ${{ year: fy - 1 }}`}</th>
                  <th className="num rv-plan">{planLabel}</th>
                  <th className="num rv-dev">{t`Deviation`}</th>
                  <th className="num rv-pct">%</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.map((r) => row(r))}
                {data.rows.length === 0 && (
                  <tr>
                    <td colSpan={5} className="su-empty">
                      {t`No sales values yet.`}
                    </td>
                  </tr>
                )}
                {row(data.total, true)}
              </tbody>
            </table>
          </div>
        </div>
        {pickedRow && (
          <aside
            className="su-card rv-panel"
            aria-label={t({ message: `Entities behind ${{ line: pickedRow.name }}`, comment: 'the entities that make up a figure' })}
          >
            <div className="rv-panel-head">
              <div>
                <div className="su-eyebrow">{planLabel}</div>
                <h3>{pickedRow.name}</h3>
              </div>
              <button type="button" className="su-btn ghost sm" aria-label={t`Close`} onClick={() => setPicked(null)}>
                ✕
              </button>
            </div>
            <ul className="rv-shares">
              {pickedRow.shares.map((s) => {
                const e = statusOf.get(s.code)
                const dev = s.plan === null && s.prior === null ? null : fromCents(toCents(s.plan ?? '0') - toCents(s.prior ?? '0'))
                return (
                  <li key={s.code}>
                    <div className="rv-share-row">
                      <button type="button" className="rv-cc" title={t`Open its sheet`} onClick={() => onOpenSheet(s.code)}>
                        <span className="pl-code">{s.code}</span>
                        {s.name}
                      </button>
                      <span className="rv-share-dev">{amount(s.plan)}</span>
                    </div>
                    <div className="rv-share-row rv-share-sub">
                      {e && (
                        <span className="rv-status">
                          <i className={`su-dot ${e.status}`} />
                          {STATUS_LABEL[e.status]}
                        </span>
                      )}
                      <span>
                        {t`Actuals ${{ year: fy - 1 }}`} {amount(s.prior) || '–'}
                        {dev !== null && <span className={tone(dev)}> · {t`Deviation ${{ amount: amount(dev) }}`}</span>}
                      </span>
                    </div>
                    {e && <Decisions cc={s.code} actions={e.actions} act={act(s.code)} onDone={done} onError={failed} />}
                  </li>
                )
              })}
            </ul>
          </aside>
        )}
      </div>
    </div>
  )
}

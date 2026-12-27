import { number } from './amounts'
import { Fragment } from 'react'
import type { MemberRow } from './api'
import type { SetupDraft } from './setupTypes'
import { DATE_LOCALE, LOCALE } from './locale'

// A designed mock-up of the workforce sheet a planner gets with the draft setup (ADR 0020, 0022,
// 0027): FTE, headcount or both per staff type × category as month-end levels, entered or rolled up
// from positions, with the round's comparison columns. Values are examples, not real data.

type Props = {
  draft: SetupDraft
  roundName: string
  fiscalYear: number
  periods: string[]
  sampleCostCenter: string | null
  versionNames: Record<string, string>
  staffTypes: MemberRow[]
  staffCategories: MemberRow[]
}

const MONTH = new Intl.DateTimeFormat(LOCALE, { month: 'short', timeZone: 'UTC' })
const DAY = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })

type Measure = 'fte' | 'headcount'

/** Example lines: two staff types with up to two categories each; one line gains a person in
 * April, one loses one in October. */
function lines(types: MemberRow[], categories: MemberRow[]) {
  const t = types.length
    ? types.slice(0, 2)
    : [
        { code: 'EMP', name: 'Employee' },
        { code: 'APP', name: 'Apprentice' },
      ]
  const c = categories.length
    ? categories.slice(0, 2)
    : [
        { code: 'ADM', name: 'Administration' },
        { code: 'TECH', name: 'Technicians' },
      ]
  const heads = [5, 2, 1, 1]
  return t.map((type, i) => ({
    type,
    rows: c.slice(0, i === 0 ? 2 : 1).map((cat, j) => {
      const n = heads[i * 2 + j] ?? 1
      const join = i === 0 && j === 0 ? 3 : null // April
      const leave = i === 0 && j === 1 ? 9 : null // end of September
      const headcount = Array.from(
        { length: 12 },
        (_, m) => n + (join !== null && m >= join ? 1 : 0) - (leave !== null && m >= leave ? 1 : 0),
      )
      // A part-time contract in the first line: FTE below heads.
      const fte = headcount.map((h) => (i === 0 && j === 0 ? h - 0.2 : h))
      return { cat, values: { fte, headcount } as Record<Measure, number[]> }
    }),
  }))
}

export default function WorkforcePreview(p: Props) {
  const mode = p.draft.workforce_mode
  const positions = mode === 'positions'
  const measures: Measure[] = mode === 'fte' ? ['fte'] : mode === 'headcount' ? ['headcount'] : ['fte', 'headcount']
  const quarters = p.draft.grain === 'quarter'
  const months = p.periods.length === 12 ? p.periods.map((d) => MONTH.format(new Date(d))) : []
  // Levels at month end: a quarter shows its last month.
  const cols = quarters ? [2, 5, 8, 11].map((m, q) => ({ label: `Q${q + 1}`, m })) : months.map((label, m) => ({ label, m }))
  // The seeded Employee type leads, as on most sheets.
  const types = p.staffTypes.filter((t) => !t.is_group && t.offered).sort((a, b) => Number(b.code === 'EMP') - Number(a.code === 'EMP'))
  const sheet = lines(
    types,
    p.staffCategories.filter((c) => !c.is_group),
  )
  const comparisons = p.draft.comparisons
  const label = (i: number) => {
    const c = comparisons[i]
    if (c.kind === 'prior_year_actuals') return `Actual ${p.fiscalYear - 1}`
    if (c.kind === 'actuals') return `Actual ${p.fiscalYear} · YTD`
    if (c.kind === 'projection') return 'Projection'
    return p.versionNames[c.version_code ?? ''] ?? c.version_code ?? 'Version'
  }
  const fmt = (m: Measure, v: number) => (m === 'fte' ? v.toFixed(2) : String(v))
  const sum = (xs: number[][]) => xs[0].map((_, m) => xs.reduce((a, x) => a + x[m], 0))
  const compareOf = (values: number[], i: number) => {
    const c = comparisons[i]
    return c.kind === 'version' ? values[11] : values[0] - (i % 2 ? 0 : 1)
  }
  const nCols = 2 + comparisons.length + cols.length
  const hours = Number(p.draft.fte_hours ?? '')
  const capacity = positions && (p.draft.capacity_workforce ?? []).length > 0 && hours > 0
  const fteDec = sum(sheet.flatMap((g) => g.rows.map((r) => r.values.fte)))[11]

  if (!mode)
    return (
      <aside className="pv" aria-label="Workforce preview">
        <div className="pv-label">
          <span className="su-eyebrow">What planners will see</span>
        </div>
        <div className="pv-notes">
          <div className="su-note">No workforce sheet in this round.</div>
        </div>
      </aside>
    )

  return (
    <aside className="pv" aria-label="Workforce preview">
      <div className="pv-label">
        <span className="su-eyebrow">
          <i className="pv-live" /> What planners will see
        </span>
        <span className="pv-sample">example values</span>
      </div>
      <div className="pv-head">
        <div>
          <div className="pv-cc">{p.sampleCostCenter ?? 'Cost center'}</div>
          <div className="pv-sub">
            Workforce · {p.roundName} · {positions ? 'positions, rolled up into FTE and headcount' : 'month-end levels'}
          </div>
        </div>
        <div className="pv-pills">
          <span className="pv-pill">In progress</span>
          <span className="pv-pill action">Submit for approval</span>
        </div>
      </div>
      <div className="pv-scroll">
        <table
          className={`pv-table${quarters ? ' quarters' : ''}`}
          style={{ minWidth: 200 + 52 * (comparisons.length + 1) + (quarters ? 52 : 40) * cols.length }}
        >
          <colgroup>
            <col className="acc" />
            {comparisons.map((_, i) => (
              <col key={i} className="year" />
            ))}
            <col className="year" />
            {cols.map((c) => (
              <col key={c.label} />
            ))}
          </colgroup>
          <thead>
            <tr>
              <th className="acc">Staff type · category</th>
              {comparisons.map((_, i) => (
                <th key={i} className="cmp">
                  {label(i)}
                </th>
              ))}
              <th className="plan">Plan {p.fiscalYear}</th>
              {cols.map((c) => (
                <th key={c.label}>{c.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {measures.map((m) => {
              const total = sum(sheet.flatMap((g) => g.rows.map((r) => r.values[m])))
              return (
                <Fragment key={m}>
                  <tr className="pv-section">
                    <td className="acc" colSpan={nCols}>
                      {m === 'fte' ? 'FTE' : 'Headcount'}
                    </td>
                  </tr>
                  {sheet.map((g) => {
                    const groupValues = sum(g.rows.map((r) => r.values[m]))
                    return (
                      <Fragment key={`${m}-${g.type.code}`}>
                        <tr className="pv-group">
                          <td className="acc">{g.type.name}</td>
                          {comparisons.map((_, i) => (
                            <td key={i} className={`pv-num pv-cmp${i === comparisons.length - 1 ? ' last' : ''}`}>
                              {fmt(m, compareOf(groupValues, i))}
                            </td>
                          ))}
                          <td className="pv-num">{fmt(m, groupValues[11])}</td>
                          {cols.map((c) => (
                            <td key={c.label} className="pv-num">
                              {fmt(m, groupValues[c.m])}
                            </td>
                          ))}
                        </tr>
                        {g.rows.map((r) => (
                          <tr
                            key={r.cat.code}
                            title={
                              positions ? 'Rolled up from the positions.' : 'Entered per month; a year value entered fills every month.'
                            }
                          >
                            <td className="acc">
                              <span className="pv-acc">
                                <span className="name">
                                  <span className="code">{r.cat.code}</span>
                                  {r.cat.name}
                                </span>
                                {positions && <span className="pv-form">Positions</span>}
                              </span>
                            </td>
                            {comparisons.map((_, i) => (
                              <td key={i} className={`pv-num pv-cmp${i === comparisons.length - 1 ? ' last' : ''}`}>
                                {fmt(m, compareOf(r.values[m], i))}
                              </td>
                            ))}
                            <td className={`pv-num ${positions ? 'pv-calc' : 'pv-edit total'}`}>{fmt(m, r.values[m][11])}</td>
                            {cols.map((c) => (
                              <td key={c.label} className={`pv-num ${positions ? 'pv-calc' : 'pv-edit'}`}>
                                {fmt(m, r.values[m][c.m])}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </Fragment>
                    )
                  })}
                  <tr className="pv-group pv-total">
                    <td className="acc">Total {m === 'fte' ? 'FTE' : 'headcount'}</td>
                    {comparisons.map((_, i) => (
                      <td key={i} className={`pv-num pv-cmp${i === comparisons.length - 1 ? ' last' : ''}`}>
                        {fmt(m, compareOf(total, i))}
                      </td>
                    ))}
                    <td className="pv-num">{fmt(m, total[11])}</td>
                    {cols.map((c) => (
                      <td key={c.label} className="pv-num">
                        {fmt(m, total[c.m])}
                      </td>
                    ))}
                  </tr>
                </Fragment>
              )
            })}
          </tbody>
        </table>
      </div>
      {positions && <PositionsSample fiscalYear={p.fiscalYear} sheet={sheet} />}
      <div className="pv-notes">
        <div className="su-note">
          Levels at month end: the year {quarters ? 'and each quarter show their' : 'shows its'} last month.
          {positions ? ' A position counts in a month when it is active on its last day.' : ' A year value entered fills every month.'}
        </div>
        {positions && p.draft.personnel_costs && (
          <div className="su-note">
            Personnel costs: each position’s pay, with the round’s rules, written to the personnel accounts of the cost sheet. Pay shows to
            HR and the cost center’s owner only.
          </div>
        )}
        {capacity && (
          <div className="su-note">
            Capacity from the workforce: {fteDec.toFixed(2)} FTE × {number(hours)} hours a year give{' '}
            {number(Math.round((fteDec * hours) / 12))} hours a month on productive cost centers.
          </div>
        )}
      </div>
      <div className="pv-foot">
        <span className="pv-key">
          <i className={positions ? 'k-calc' : 'k-edit'} /> {positions ? 'from the positions' : 'entered'}
        </span>
        {comparisons.length > 0 && (
          <span className="pv-key">
            <i className="k-cmp" /> comparison
          </span>
        )}
      </div>
    </aside>
  )
}

/** Three example positions of the sheet's first lines: a part-time one, a leaver, a new hire. */
function PositionsSample({ fiscalYear, sheet }: { fiscalYear: number; sheet: ReturnType<typeof lines> }) {
  const first = sheet[0]
  const kind = (j: number) => `${first.type.name} · ${first.rows[Math.min(j, first.rows.length - 1)].cat.name}`
  const rows = [
    { id: 'P00101', name: 'Machine operator', kind: kind(0), entry: null, leave: null, contract: 80, months: 12 },
    { id: 'P00102', name: 'Service technician', kind: kind(1), entry: null, leave: `${fiscalYear}-09-30`, contract: 100, months: 9 },
    { id: 'N00001', name: 'Machine operator', kind: kind(0), entry: `${fiscalYear}-04-01`, leave: null, contract: 100, months: -9 },
  ]
  return (
    <div className="pv-scroll wfp-positions">
      <table className="pv-table">
        <thead>
          <tr>
            <th className="acc">Position</th>
            <th className="acc">Type · category</th>
            <th>Entry</th>
            <th>Leave</th>
            <th>Contract</th>
            <th className="acc">Counted</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td className="acc">
                <span className="pv-acc">
                  <span className="name">
                    <span className="code">{r.id}</span>
                    {r.name}
                  </span>
                </span>
              </td>
              <td className="acc wfp-kind">{r.kind}</td>
              <td className="pv-num">{r.entry ? DAY.format(new Date(r.entry)) : <span className="ink-3">before</span>}</td>
              <td className="pv-num">{r.leave ? DAY.format(new Date(r.leave)) : <span className="ink-3">stays</span>}</td>
              <td className="pv-num">{r.contract} %</td>
              <td className="acc">
                <span className="wfp-counted" aria-label={`counted ${Math.abs(r.months)} months`}>
                  {Array.from({ length: 12 }, (_, m) => (
                    <i key={m} className={(r.months > 0 ? m < r.months : m >= 12 + r.months) ? 'on' : undefined} />
                  ))}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

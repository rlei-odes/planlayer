import { plural, t } from '@lingui/core/macro'
import { Fragment } from 'react'
import { thousands } from './amounts'
import type { EntryForm, MemberRow } from './api'
import { closedCount, quarterly, quarterLabel } from './periods'
import type { Profile, SetupDraft } from './setupTypes'
import { LOCALE } from './locale'

// A designed mock-up of the sheet a planner gets with the draft setup (E-03): the forms decide
// which cells are entered, which are calculated and which months are hidden; the comparison
// columns come first. Values are examples, derived from the account code, not real data. A round
// planned by quarter shows Q1–Q4; a forecast's closed months show actuals (ADR 0015).

// Example values in thousands, so the account column, comparisons, plan and all twelve months fit
// beside the settings, in the user's separators.
const FMT = { format: (v: number) => thousands(v.toFixed(2)) }
const MONTH = new Intl.DateTimeFormat(LOCALE, { month: 'short', timeZone: 'UTC' })

type Props = {
  draft: SetupDraft
  accounts: MemberRow[]
  profiles: Profile[]
  versionNames: Record<string, string>
  roundName: string
  fiscalYear: number
  periods: string[]
  sampleCostCenter: string | null
  actualsAvailable: boolean
  forecast: boolean
}

type Resolved = { form: EntryForm; profile: string | null; reference: string | null; even: boolean }

/** The planning sheet's badge: how a line is entered, then what a year total does there. */
function badge(r: Resolved, fallback: boolean, quarters: boolean): { full: string; short: string } {
  if (r.form === 'annual') return { full: t`Year only`, short: t`Year` }
  const spread =
    fallback || r.form === 'annual_even' || r.even
      ? t`even`
      : r.form === 'annual_profile' || (r.form === 'monthly' && r.profile)
        ? t`season`
        : (r.reference ?? t`actuals`)
  const warn = fallback ? ' ⚠' : ''
  const entry = r.form === 'monthly' ? (quarters ? t`Quarterly` : t`Monthly`) : t`Year`
  return { full: `${entry} · ${spread}${warn}`, short: `${entry.charAt(0)} · ${spread}${warn}` }
}

function hash(text: string): number {
  let h = 2166136261
  for (const ch of text) h = Math.imul(h ^ ch.charCodeAt(0), 16777619)
  return Math.abs(h)
}

/** Example prior-year months for an account: a base size with a gentle season and an August dip. */
function priorYear(code: string): number[] {
  const h = hash(code)
  const base = 800 + (h % 9000)
  return Array.from({ length: 12 }, (_, m) => {
    const season = 1 + 0.18 * Math.sin((m + (h % 5)) / 1.9) + (m === 7 ? -0.25 : 0) + (m === 11 ? 0.2 : 0)
    return Math.round(base * season)
  })
}

const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0)

function spread(total: number, weights: number[]): number[] {
  const w = sum(weights)
  if (w <= 0) return weights.map(() => Math.round(total / weights.length))
  return weights.map((x) => Math.round((total * x) / w))
}

export default function PlannerPreview(p: Props) {
  const byCode = new Map(p.accounts.map((a) => [a.code, a]))
  const rules = new Map(p.draft.entry_forms.map((r) => [r.account_code, r]))
  const hidden = new Set(p.draft.not_planned_accounts)
  // Accounts outside the module's groups aren't on the sheet (ADR 0038); none ticked: all.
  const moduleGroups = new Set(p.draft.module_accounts ?? [])
  const inModule = (code: string) => {
    if (moduleGroups.size === 0) return true
    for (let c: string | null = code; c; c = byCode.get(c)?.parent ?? null) if (moduleGroups.has(c)) return true
    return false
  }

  function resolve(code: string): Resolved {
    for (let c: string | null = code; c; c = byCode.get(c)?.parent ?? null) {
      const r = rules.get(c)
      if (r) return { form: r.form, profile: r.profile_code ?? null, reference: r.reference_version_code ?? null, even: !!r.even }
    }
    return {
      form: p.draft.default_form,
      profile: p.draft.default_profile_code ?? null,
      reference: p.draft.default_reference_version_code ?? null,
      even: !!p.draft.default_even,
    }
  }

  // A sample sheet: groups that hold accounts, those with their own forms first; three accounts each.
  const leafGroups = new Map<string, MemberRow[]>()
  for (const a of p.accounts) {
    if (a.is_group || !a.parent || hidden.has(a.code) || !inModule(a.code)) continue
    leafGroups.set(a.parent, [...(leafGroups.get(a.parent) ?? []), a])
  }
  const distinct = (g: string) => ((leafGroups.get(g) ?? []).some((a) => resolve(a.code).form !== p.draft.default_form) ? 0 : 1)
  const groups = [...leafGroups.keys()].sort((a, b) => distinct(a) - distinct(b)).slice(0, 4)
  groups.sort((a, b) => p.accounts.findIndex((x) => x.code === a) - p.accounts.findIndex((x) => x.code === b))

  const months = p.periods.length === 12 ? p.periods.map((d) => MONTH.format(new Date(d))) : []
  const closed = p.forecast ? closedCount(p.periods, p.draft.actuals_through) : 0
  const quarters = p.draft.grain === 'quarter'
  // The period columns: twelve months, or four quarters of three months each.
  const cols =
    months.length === 0
      ? []
      : quarters
        ? [0, 1, 2, 3].map((q) => ({ label: quarterLabel(q), ms: [3 * q, 3 * q + 1, 3 * q + 2] }))
        : months.map((label, m) => ({ label, ms: [m] }))
  const isClosed = (c: { ms: number[] }) => c.ms[0] < closed
  const openCols = cols.filter((c) => !isClosed(c)).length
  const profileOf = (code: string | null) => p.profiles.find((x) => x.code === code)

  type Line = {
    code: string
    name: string
    r: Resolved
    compare: number[]
    total: number
    months: number[]
    fallback: boolean
  }
  function line(a: MemberRow): Line {
    const r = resolve(a.code)
    const py = priorYear(a.code)
    const pyTotal = sum(py)
    const total = Math.round((pyTotal * 1.03) / 100) * 100
    const compare = p.draft.comparisons.map((c) =>
      c.kind === 'prior_year_actuals'
        ? pyTotal
        : c.kind === 'actuals'
          ? Math.round(pyTotal * 0.62)
          : c.kind === 'projection'
            ? Math.round(pyTotal * 1.02)
            : Math.round(pyTotal * 1.04),
    )
    let fallback = false
    let values: number[]
    switch (r.form) {
      case 'monthly':
        values = py.map((v) => Math.round(v * 1.03))
        break
      case 'annual_profile': {
        const prof = profileOf(r.profile)
        values = spread(total, prof ? prof.values.map(Number) : py.map(() => 1))
        break
      }
      case 'annual_reference':
        fallback = !r.reference && !p.actualsAvailable
        values = spread(total, fallback ? py.map(() => 1) : py)
        break
      default:
        values = spread(
          total,
          py.map(() => 1),
        )
    }
    if (closed > 0) {
      // A forecast's closed months show actuals; the year is actuals plus the forecast.
      values = values.map((v, m) => (m < closed ? Math.round(py[m] * 1.01) : v))
      return { code: a.code, name: a.name, r, compare, total: sum(values), months: values, fallback }
    }
    return { code: a.code, name: a.name, r, compare, total: r.form === 'monthly' ? sum(values) : total, months: values, fallback }
  }

  const sheet = groups.map((g) => ({ group: byCode.get(g), lines: (leafGroups.get(g) ?? []).slice(0, 3).map(line) }))
  const nComp = p.draft.comparisons.length
  const compareLabel = (i: number) => {
    const c = p.draft.comparisons[i]
    if (c.kind === 'prior_year_actuals') return t`Actual ${{ year: p.fiscalYear - 1 }}`
    if (c.kind === 'actuals')
      return closed > 0
        ? t({
            message: `YTD ${{ period: quarters ? quarterLabel(closed / 3 - 1) : months[closed - 1] }} ${{ year: p.fiscalYear }}`,
            comment: 'YTD: the year to date',
          })
        : t`Actual ${{ year: p.fiscalYear }} · YTD`
    if (c.kind === 'projection') return t`Projection ${{ year: closed > 0 ? p.fiscalYear : p.fiscalYear - 1 }}`
    return p.versionNames[c.version_code ?? ''] ?? c.version_code ?? t`Version`
  }
  const usesActualsWithoutSource =
    !p.actualsAvailable &&
    (p.draft.comparisons.some((c) => c.kind !== 'version') ||
      sheet.some((s) => s.lines.some((l) => l.fallback || (l.r.form === 'monthly' && !l.r.profile && !l.r.reference))))

  return (
    <aside className="pv" aria-label={t`Planner preview`}>
      <div className="pv-label">
        <span className="su-eyebrow">
          <i className="pv-live" /> {t`What planners will see`}
        </span>
        <span className="pv-sample">{t`example values, in thousands`}</span>
      </div>
      <div className="pv-head">
        <div>
          <div className="pv-cc">{p.sampleCostCenter ?? t`Cost center`}</div>
          <div className="pv-sub">{t`${{ roundName: p.roundName }} · fiscal year ${{ fiscalYear: p.fiscalYear }}`}</div>
        </div>
        <div className="pv-pills">
          <span className="pv-pill">{t`In progress`}</span>
          {p.draft.deadline && <span className="pv-pill neutral">{t`Due ${{ deadline: p.draft.deadline }}`}</span>}
          <span className="pv-pill action">{t`Submit for approval`}</span>
        </div>
      </div>
      <div className="pv-scroll">
        <table
          className={`pv-table${quarters ? ' quarters' : ''}`}
          style={{ minWidth: 160 + 48 * (nComp + 1) + (quarters ? 52 : 36) * cols.length }}
        >
          <colgroup>
            <col className="acc" />
            {p.draft.comparisons.map((_, i) => (
              <col key={i} className="year" />
            ))}
            <col className="year" />
            {cols.map((c) => (
              <col key={c.label} />
            ))}
          </colgroup>
          <thead>
            <tr>
              <th className="acc">{t`Account`}</th>
              {p.draft.comparisons.map((_, i) => (
                <th key={i} className="cmp">
                  {compareLabel(i)}
                </th>
              ))}
              <th className="plan">
                {/* The preview's year column is narrow: a forecast is "FC". */}
                {p.forecast ? 'FC' : t`Plan`} {p.fiscalYear}
              </th>
              {cols.map((c) => (
                <th key={c.label} className={isClosed(c) ? 'act' : undefined}>
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sheet.map(({ group, lines }) => renderGroup(group?.code ?? '?', group?.name ?? '', lines))}
            {sheet.length === 0 && (
              <tr>
                <td className="acc" colSpan={2 + nComp + cols.length}>
                  {t`No accounts yet: sync them or add them under Master data.`}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="pv-notes">
        {nComp === 0 && <div className="su-note">{t`No comparison columns: planners see only their plan.`}</div>}
        {usesActualsWithoutSource && (
          <div className="su-note warn">
            {t`Some settings use actuals, but no actuals are mapped yet: those year totals spread evenly until a sync brings them in.`}
          </div>
        )}
        {closed > 0 && (
          <div className="su-note">
            {closed}+{12 - closed}:{' '}
            {quarters
              ? plural(
                  { count: closed / 3 },
                  {
                    one: 'the first quarter shows actuals, read only. A year total entered is the full year; the open quarters take what the actuals leave.',
                    other:
                      'the first # quarters show actuals, read only. A year total entered is the full year; the open quarters take what the actuals leave.',
                  },
                )
              : plural(closed, {
                  one: 'the first month shows actuals, read only. A year total entered is the full year; the open months take what the actuals leave.',
                  other:
                    'the first # months show actuals, read only. A year total entered is the full year; the open months take what the actuals leave.',
                })}
          </div>
        )}
        {quarters && (
          <div className="su-note">
            {t`Planned by quarter: a quarter entered spreads over its three months like a year total does; months are stored as before.`}
          </div>
        )}
        {hidden.size > 0 && (
          <div className="su-note">
            {plural(
              { count: hidden.size },
              { one: '# account hidden from every sheet in this round.', other: '# accounts hidden from every sheet in this round.' },
            )}
          </div>
        )}
      </div>
      <div className="pv-foot">
        <span className="pv-key">
          <i className="k-edit" /> {t`entered`}
        </span>
        {closed > 0 && (
          <span className="pv-key">
            <i className="k-act" /> {t`actuals`}
          </span>
        )}
        <span className="pv-key">
          <i className="k-calc" /> {t`calculated from the year total`}
        </span>
        <span className="pv-key">
          <i className="k-hidden" /> {t`months not shown`}
        </span>
        <span className="pv-key">
          <i className="k-cmp" /> {t`comparison`}
        </span>
      </div>
    </aside>
  )

  function renderGroup(key: string, name: string, lines: Line[]) {
    const compare = Array.from({ length: nComp }, (_, i) => sum(lines.map((l) => l.compare[i])))
    const colTotals = cols.map((c) => sum(lines.map((l) => sum(c.ms.map((m) => l.months[m])))))
    return (
      <Fragment key={key}>
        <tr className="pv-group">
          <td className="acc">{name}</td>
          {compare.map((v, i) => (
            <td key={i} className={`pv-num pv-cmp${i === nComp - 1 ? ' last' : ''}`}>
              {FMT.format(v)}
            </td>
          ))}
          <td className="pv-num">{FMT.format(sum(lines.map((l) => l.total)))}</td>
          {colTotals.map((v, i) => (
            <td key={i} className={`pv-num${isClosed(cols[i]) ? ' pv-act' : ''}`}>
              {FMT.format(v)}
            </td>
          ))}
        </tr>
        {lines.map(renderRow)}
      </Fragment>
    )
  }

  function renderRow(l: Line) {
    const prof = l.r.form === 'annual_profile' ? profileOf(l.r.profile) : undefined
    const likeRef = l.r.reference
      ? t`spread like ${{ name: p.versionNames[l.r.reference] ?? l.r.reference }}`
      : t`spread like last year’s actuals`
    const { full, short } = badge(l.r, l.fallback, quarters)
    const monthlyBasis = l.r.profile ? t`spread by the profile ${{ name: profileOf(l.r.profile)?.name ?? l.r.profile }}` : likeRef
    const basis =
      l.r.form === 'monthly'
        ? `${t`Months are entered.`} ${t`Year total`}: ${monthlyBasis}.`
        : l.r.form === 'annual'
          ? t`Only the year total is entered; it is stored as 12 equal months.`
          : l.r.form === 'annual_even'
            ? `${t`Year total`}: ${t`spread evenly over the months`}.`
            : l.r.form === 'annual_profile'
              ? prof
                ? `${t`Year total`}: ${t`spread by the profile ${{ name: prof.name }}`}.`
                : t`Year total: no profile chosen yet.`
              : l.fallback
                ? t`No reference values yet: the year total spreads evenly.`
                : `${t`Year total`}: ${likeRef}.`
    return (
      <tr key={l.code} title={`${full}: ${basis}`}>
        <td className="acc">
          <span className="pv-acc">
            <span className="name">
              <span className="code">{l.code}</span>
              {l.name}
            </span>
            {prof && <Bars values={quarters ? quarterly(prof.values.map(Number)) : prof.values.map(Number)} />}
            <span className={`pv-form ${l.r.form === 'monthly' ? 'monthly' : ''} ${l.fallback ? 'fallback' : ''}`}>
              <span className="full">{full}</span>
              <span className="short">{short}</span>
            </span>
          </span>
        </td>
        {l.compare.map((v, i) => (
          <td key={i} className={`pv-num pv-cmp${i === nComp - 1 ? ' last' : ''}`}>
            {FMT.format(v)}
          </td>
        ))}
        <td className="pv-num pv-edit total">{FMT.format(l.total)}</td>
        {cols.filter(isClosed).map((c) => (
          <td key={c.label} className="pv-num pv-act">
            {FMT.format(sum(c.ms.map((m) => l.months[m])))}
          </td>
        ))}
        {openCols > 0 &&
          (l.r.form === 'annual' ? (
            <td className="pv-hidden" colSpan={openCols}>
              {t`entered as a full-year value`}
            </td>
          ) : (
            cols
              .filter((c) => !isClosed(c))
              .map((c) => (
                <td key={c.label} className={`pv-num ${l.r.form === 'monthly' ? 'pv-edit' : 'pv-calc'}`}>
                  {FMT.format(sum(c.ms.map((m) => l.months[m])))}
                </td>
              ))
          ))}
      </tr>
    )
  }
}

export function Bars({ values, height = 14 }: { values: number[]; height?: number }) {
  const max = Math.max(...values, 0) || 1
  return (
    <span className="pv-bars" style={{ height }} aria-hidden="true">
      {values.map((v, i) => (
        <i key={i} style={{ height: `${Math.max(1, (v / max) * height)}px` }} />
      ))}
    </span>
  )
}

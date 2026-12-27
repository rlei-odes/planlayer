import { t } from '@lingui/core/macro'
import { LOCALE } from './locale'
// Fiscal months for the setup page (T-18, ADR 0015): periods are first-of-month ISO dates.

export type Grain = 'month' | 'quarter'

/** The first day of each of the fiscal year's twelve months, as ISO dates. */
export function fiscalPeriods(year: number, startMonth: number): string[] {
  return Array.from({ length: 12 }, (_, i) => {
    const index = year * 12 + startMonth - 1 + i
    const month = String((index % 12) + 1).padStart(2, '0')
    // Four digits even while a year is half typed: "202" would not be a date.
    return `${String(Math.floor(index / 12)).padStart(4, '0')}-${month}-01`
  })
}

/** How many of the year's months a forecast's actuals through closes. */
export function closedCount(periods: string[], through: string | null | undefined): number {
  return through ? periods.filter((p) => p <= through).length : 0
}

/** The months a forecast can close: any but the last, or quarter ends when planned by quarter. */
export function closable(periods: string[], grain: Grain): string[] {
  return periods.slice(0, -1).filter((_, i) => grain === 'month' || i % 3 === 2)
}

/** Actuals through that fits the grain: by quarter, the latest quarter end at or before it. */
export function fitThrough(periods: string[], grain: Grain, through: string | null): string | null {
  if (!through) return null
  return (
    closable(periods, grain)
      .filter((p) => p <= through)
      .at(-1) ?? null
  )
}

/** How a sheet's period columns are laid out: by quarter or by month, and the months closed. */
export type Layout = { quarters: boolean; closed: number }

export const monthProp = (m: number) => `m${m}`
export const quarterProp = (q: number) => `q${q}`

/** The months a period column covers: one month, or a quarter's three; null for other columns. */
export function monthsOf(prop: string): number[] | null {
  const n = Number(prop.slice(1))
  if (/^m\d+$/.test(prop)) return [n]
  if (/^q\d+$/.test(prop)) return [3 * n, 3 * n + 1, 3 * n + 2]
  return null
}

/** A forecast's closed months hold actuals (ADR 0015). */
export function isClosed(prop: string, layout: Layout): boolean {
  const months = monthsOf(prop)
  return months !== null && months[0] < layout.closed
}

const MONTH_SHORT = new Intl.DateTimeFormat(LOCALE, { month: 'short', timeZone: 'UTC' })
const MONTH_YEAR_SHORT = new Intl.DateTimeFormat(LOCALE, { month: 'short', year: 'numeric', timeZone: 'UTC' })

/** A period's label, empty for a date that is not one (a year being typed): Intl throws on it. */
function label(format: Intl.DateTimeFormat, iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? '' : format.format(date)
}

/** "Jan–Jun 2026": a run of the year's months. */
export function span(periods: string[], from: number, to: number): string {
  const first = label(MONTH_SHORT, periods[from])
  const last = label(MONTH_YEAR_SHORT, periods[to])
  return from === to ? last : `${first}–${last}`
}

/** "Q1" for the first quarter, 0. */
export function quarterLabel(q: number): string {
  return t({ message: `Q${{ quarter: q + 1 }}`, comment: 'a quarter, as short as possible' })
}

/** The period columns' labels: months or quarters, closed ones marked "Act". */
export function periodColumns(periods: string[], layout: Layout): { prop: string; label: string; closed: boolean }[] {
  const columns = layout.quarters
    ? [0, 1, 2, 3].map((q) => ({
        prop: quarterProp(q),
        label: quarterLabel(q),
      }))
    : periods.map((p, m) => ({ prop: monthProp(m), label: label(MONTH_SHORT, p) }))
  return columns.map((c) => {
    const closed = isClosed(c.prop, layout)
    return {
      ...c,
      label: closed
        ? t({ message: `${{ period: c.label }} · Act`, comment: 'Act: a closed month, which shows actuals; as short as possible' })
        : c.label,
      closed,
    }
  })
}

/** A row's values per period column: months as they are, or summed to quarters. */
export function byColumn<T>(values: T[], layout: Layout, total: (xs: T[]) => T): Record<string, T> {
  const out: Record<string, T> = {}
  if (layout.quarters) for (let q = 0; q < 4; q++) out[quarterProp(q)] = total(values.slice(3 * q, 3 * q + 3))
  else values.forEach((v, m) => (out[monthProp(m)] = v))
  return out
}

/** A profile's months summed to its four quarters, for a round planned by quarter. */
export function quarterly(values: number[]): number[] {
  return [0, 1, 2, 3].map((q) => values.slice(3 * q, 3 * q + 3).reduce((a, b) => a + b, 0))
}

const MONTH_YEAR = new Intl.DateTimeFormat(LOCALE, { month: 'long', year: 'numeric', timeZone: 'UTC' })

export function monthName(iso: string): string {
  return label(MONTH_YEAR, iso)
}

/** How a projection comparison column is made, for its tooltip: amounts and hours continue at
 * their monthly average, FTE and headcount as their last month. */
export function projectionText(through: string | null, stock = false): string {
  if (through === null) return t`No actuals for this year yet.`
  return stock
    ? t`Actuals up to ${{ through: monthName(through) }}, the months after at that month’s level.`
    : t`Actuals up to ${{ through: monthName(through) }}, the months after at their monthly average.`
}

/** A comparison column's tooltip: the controller's note, and for actuals how far they go. */
export function comparisonTitle(c: {
  kind: string
  note: string | null
  actuals_until: string | null
  partial: boolean
}): string | undefined {
  if (c.kind === 'projection') return [c.note, projectionText(c.actuals_until)].filter(Boolean).join(' · ')
  const actuals = c.kind === 'prior_year_actuals' || c.kind === 'actuals'
  const coverage = !actuals
    ? null
    : c.actuals_until === null
      ? t`No actuals for this year yet.`
      : c.partial
        ? t`Booked through ${{ actuals_until: monthName(c.actuals_until) }} only, so this is not a full year yet.`
        : null
  return [c.note, coverage].filter(Boolean).join(' · ') || undefined
}

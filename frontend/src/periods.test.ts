import { describe, expect, it } from 'vitest'
import { closable, closedCount, fiscalPeriods, fitThrough, monthName, monthsOf, periodColumns, span } from './periods'

describe('fiscalPeriods', () => {
  it('runs twelve months from the start month, across the calendar year', () => {
    const p = fiscalPeriods(2026, 4)
    expect(p).toHaveLength(12)
    expect([p[0], p[8], p[9], p[11]]).toEqual(['2026-04-01', '2026-12-01', '2027-01-01', '2027-03-01'])
  })

  it('stays a date while a year is half typed', () => {
    expect(fiscalPeriods(202, 1)[0]).toBe('0202-01-01')
    expect(fiscalPeriods(0, 1)[0]).toBe('0000-01-01')
  })
})

describe('labels', () => {
  const year = fiscalPeriods(2026, 1)

  it('names months and runs of months', () => {
    expect(monthName('2026-03-01')).toBe('March 2026')
    expect(span(year, 0, 5)).toBe('Jan–Jun 2026')
    expect(span(year, 2, 2)).toBe('Mar 2026')
  })

  it('leaves a period that is no date blank instead of throwing', () => {
    expect(monthName('')).toBe('')
    expect(() => periodColumns(fiscalPeriods(Number.NaN, 1), { quarters: false, closed: 0 })).not.toThrow()
  })

  it('marks closed columns', () => {
    const columns = periodColumns(year, { quarters: true, closed: 6 })
    expect(columns.map((c) => c.label)).toEqual(['Q1 · Act', 'Q2 · Act', 'Q3', 'Q4'])
    expect(monthsOf('q1')).toEqual([3, 4, 5])
    expect(monthsOf('total')).toBeNull()
  })
})

describe('closing months', () => {
  const year = fiscalPeriods(2026, 1)

  it('counts the months actuals close', () => {
    expect(closedCount(year, '2026-06-01')).toBe(6)
    expect(closedCount(year, null)).toBe(0)
  })

  it('offers any month but the last, or quarter ends by quarter', () => {
    expect(closable(year, 'month')).toHaveLength(11)
    expect(closable(year, 'quarter')).toEqual(['2026-03-01', '2026-06-01', '2026-09-01'])
    expect(fitThrough(year, 'quarter', '2026-08-01')).toBe('2026-06-01')
    expect(fitThrough(year, 'quarter', '2026-02-01')).toBeNull()
  })
})

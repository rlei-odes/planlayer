import { afterEach, describe, expect, it } from 'vitest'
import {
  type NumberFormat,
  type Separators,
  format,
  formatNumber,
  fromCents,
  numberFormat,
  parse,
  parseNumber,
  setNumberFormat,
  sum,
  times,
  toCents,
  totalAbove,
} from './amounts'

const initial = numberFormat()
afterEach(() => setNumberFormat(initial))

function use(separators: Separators, rest: Partial<NumberFormat> = {}) {
  setNumberFormat({ ...initial, separators, ...rest })
}

describe('cents', () => {
  it('round-trips amounts exactly', () => {
    for (const v of ['0.00', '1234567.89', '-0.05', '-12.30']) expect(fromCents(toCents(v))).toBe(v)
  })

  it('sums exactly and keeps blank apart from zero', () => {
    expect(sum(['0.10', '0.20'])).toBe('0.30')
    expect(sum([null, null])).toBeNull()
    expect(sum([null, '0.00'])).toBe('0.00')
  })
})

describe('parseNumber', () => {
  it.each<[Separators, string, string]>([
    ['comma_dot', '1,234.56', '1234.56'],
    ['comma_dot', '1,000', '1000'],
    ['comma_dot', '1.000', '1.000'],
    ['dot_comma', '1.234,56', '1234.56'],
    ['dot_comma', '1.000', '1000'],
    ['dot_comma', '2,5', '2.5'],
    ['apostrophe_dot', "1'234.56", '1234.56'],
    ['space_comma', '1 234,56', '1234.56'],
    ['space_comma', '1 234,56', '1234.56'],
  ])('%s reads %j as %s', (separators, raw, expected) => {
    use(separators)
    expect(parseNumber(raw)).toBe(expected)
  })

  it('reads signs, brackets and currencies', () => {
    expect(parseNumber('-12')).toBe('-12')
    expect(parseNumber('(12)')).toBe('-12')
    expect(parseNumber('CHF 1,200.50')).toBe('1200.50')
    expect(parseNumber('-0')).toBe('0')
    expect(parseNumber('\u221212')).toBe('-12')
    expect(parseNumber('+12')).toBe('12')
  })

  it('reads a comma the format does not use as decimals or thousands, nothing else', () => {
    use('apostrophe_dot')
    expect(parseNumber('2,5')).toBe('2.5')
    expect(parseNumber('1,234')).toBe('1234')
    expect(parseNumber('1,2345')).toBeUndefined()
  })

  it('tells blank from not a number', () => {
    expect(parseNumber('  ')).toBeNull()
    expect(parseNumber('abc')).toBeUndefined()
    expect(parseNumber('1.2.3,4,5')).toBeUndefined()
  })

  it('reads back what formatNumber shows', () => {
    for (const separators of ['comma_dot', 'dot_comma', 'apostrophe_dot', 'space_comma'] as const) {
      use(separators)
      for (const stored of ['1500.2500', '1600.0000', '0.1250', '-1234567.5000'])
        expect(Number(parseNumber(formatNumber(stored)))).toBe(Number(stored))
    }
  })
})

describe('parse', () => {
  it('takes at most cents', () => {
    expect(parse('1,234.5')).toBe('1234.50')
    expect(parse('1.234')).toBeUndefined() // a user of 1,234.56: three decimals
    expect(parse('')).toBeNull()
  })

  it('reads amounts in the user format', () => {
    use('dot_comma')
    expect(parse('1.234,56')).toBe('1234.56')
    expect(format('1234.56')).toBe('1.234,56')
  })
})

describe('times', () => {
  it('multiplies grouped quantities in every format', () => {
    expect(times('1,000', '2.50')).toBe('2500.00')
    use('dot_comma')
    expect(times('1.000', '1.234,56')).toBe('1234560.00')
    use('apostrophe_dot')
    expect(times("1'000", '2.50')).toBe('2500.00')
  })

  it('rounds half up to the cent, as the database does', () => {
    expect(times('0.5', '0.01')).toBe('0.01')
    expect(times('-0.5', '0.01')).toBe('-0.01')
    expect(times('1.3333', '3.00')).toBe('4.00')
  })

  it('counts a blank quantity as one and refuses what is not a number', () => {
    expect(times('', '3.00')).toBe('3.00')
    expect(times('x', '3.00')).toBeUndefined()
    expect(times('1.23456', '3.00')).toBeUndefined() // more than four decimals
    expect(times('2', '')).toBeUndefined()
  })
})

describe('totalAbove', () => {
  it('sums shares exactly', () => {
    expect(totalAbove(['33.1', '33.2', '33.7'], 100)).toBe(false)
    expect(totalAbove(['0.1', '0.2', '99.7'], 100)).toBe(false)
    expect(totalAbove(['50', '50.0001'], 100)).toBe(true)
  })

  it('reads the user format and skips what is not a number', () => {
    use('dot_comma')
    expect(totalAbove(['33,1', '33,2', '33,7'], 100)).toBe(false)
    expect(totalAbove(['', 'x', '100'], 100)).toBe(false)
  })
})

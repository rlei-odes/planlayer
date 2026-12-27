import { i18n } from '@lingui/core'
import { compileMessage } from '@lingui/message-utils/compileMessage'
import { describe, expect, it } from 'vitest'
import { countedBy, fromRows, pluralForms, problem, readCsv, toRows, writeCsv } from './phrases.mjs'

/** The message as the app shows it. */
function shown(message, values, locale = 'fr') {
  i18n.loadAndActivate({ locale, messages: { x: compileMessage(message) } })
  return i18n._('x', values)
}

describe('phrases', () => {
  it('keeps a message without a plural as it is', () => {
    expect(toRows('Compared with {round}')).toEqual([{ forms: [], text: 'Compared with {round}' }])
  })

  it('shows an apostrophe before a placeholder', () => {
    expect(shown(fromRows([{ forms: [], text: "Budget d'{entity} n'est pas prêt" }], []), { entity: 'ACME' })).toBe(
      "Budget d'ACME n'est pas prêt",
    )
  })

  it('gives each plural form its own sentence, and back', () => {
    const message = 'Clears {count, plural, one {# value} other {# values}} in {name}'
    const rows = toRows(message, ['one', 'other'])
    expect(rows).toEqual([
      { forms: ['one'], text: 'Clears {count} value in {name}' },
      { forms: ['other'], text: 'Clears {count} values in {name}' },
    ])
    const back = fromRows(
      [
        { forms: ['one'], text: "Efface une valeur d'{name}" },
        { forms: ['other'], text: "Efface {count} valeurs d'{name} (#1)" },
      ],
      countedBy(message),
    )
    expect(shown(back, { count: 1, name: 'X' })).toBe("Efface une valeur d'X")
    expect(shown(back, { count: 7, name: 'X' })).toBe("Efface 7 valeurs d'X (#1)")
    expect(toRows(back).map((r) => r.text)).toEqual(["Efface une valeur d'{name}", "Efface {count} valeurs d'{name} (#1)"])
  })

  it('combines two plurals', () => {
    const message = '{a, plural, one {# line} other {# lines}} in {b, plural, one {# cell} other {# cells}}'
    const rows = toRows(message)
    expect(rows.map((r) => r.text)).toEqual([
      '{a} line in {b} cell',
      '{a} line in {b} cells',
      '{a} lines in {b} cell',
      '{a} lines in {b} cells',
    ])
    const back = fromRows(rows, countedBy(message))
    expect(shown(back, { a: 1, b: 3 }, 'en')).toBe('1 line in 3 cells')
    expect(shown(back, { a: 2, b: 1 }, 'en')).toBe('2 lines in 1 cell')
  })

  it('lists the forms a language needs', () => {
    expect(pluralForms('de-CH')).toEqual(['one', 'other'])
    expect(pluralForms('fr')).toEqual(['one', 'other'])
    expect(pluralForms('pl')).toEqual(['one', 'few', 'many', 'other'])
    expect(toRows('{n, plural, one {# line} other {# lines}}', pluralForms('pl')).map((r) => r.text)).toEqual([
      '{n} line',
      '{n} lines',
      '{n} lines',
      '{n} lines',
    ])
  })

  it('refuses a value named like the number of its plural', () => {
    expect(() => toRows('{n, plural, one {# salary ({n} %)} other {# salaries ({n} %)}}')).toThrow('another value')
  })

  it('refuses a quoted placeholder', () => {
    expect(() => toRows("Delete '{name}'?")).toThrow('a brace in the text')
  })

  it('checks placeholders, tags and Swiss spelling', () => {
    expect(problem('Like {round}', 'Wie {round}', 'de-CH')).toBeNull()
    expect(problem('Like {round}', 'Wie {runde}', 'de-CH')).toBe('lacks {round}')
    expect(problem('Like', 'Wie {round}', 'de-CH')).toContain('has {round}')
    expect(problem('<0>Open</0> it', '<0>Öffnen', 'de-CH')).toBe('lacks </0>')
    expect(problem('Close', 'Schließen', 'de-CH')).toContain('ß')
    expect(problem('Close', 'Schließen', 'de-DE')).toBeNull()
    const plural = { counted: ['count'] }
    expect(problem('{count} change', 'Eine Änderung', 'de-CH', { ...plural, forms: ['one'] })).toBeNull()
    expect(problem('{count} changes', 'Änderungen', 'de-CH', { ...plural, forms: ['other'] })).toBe('lacks {count}')
  })

  it('reads the CSV it writes, and one saved with commas', () => {
    const rows = [{ id: 'a', en: 'One; "two"', de: 'Zeile\nzwei' }]
    expect(readCsv(writeCsv(['id', 'en', 'de'], rows))).toEqual(rows)
    expect(readCsv('id,en\r\na,"x, y"\r\n')).toEqual([{ id: 'a', en: 'x, y' }])
  })
})

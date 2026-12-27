// The phrases as the translator sees them (ADR 0045): plain text with {placeholders}, a plural
// message as one row per form. Pure functions; scripts/translations.mjs reads and writes files.

import { parse } from '@messageformat/parser'

/** The plural forms a language needs for whole numbers ("one", "other"; Polish also "few", "many"). */
export function pluralForms(language) {
  const rules = new Intl.PluralRules(language)
  const used = new Set(Array.from({ length: 200 }, (_, n) => rules.select(n)))
  return ['zero', 'one', 'two', 'few', 'many', 'other'].filter((f) => used.has(f) || f === 'other')
}

/** A message's plain text per combination of plural forms: [{ forms: ['one'], text }], one entry
 * with no forms for a message without a plural. `needed`: forms to list beside the message's own;
 * a form the message lacks reads as its "other". */
export function toRows(message, needed = []) {
  const plurals = []
  const find = (tokens) => {
    for (const token of tokens) {
      if (token.type === 'plural') {
        const own = token.cases.map((c) => c.key)
        plurals.push({ token, keys: [...own.filter((k) => k !== 'other'), ...needed.filter((k) => !own.includes(k)), 'other'] })
        for (const c of token.cases) {
          if (c.tokens.some((x) => x.type === 'plural')) throw new Error(`a plural inside a plural: ${message}`)
          // Its number is #; a value of the same name in the code would replace it.
          if (c.tokens.some((x) => x.type === 'argument' && x.arg === token.arg))
            throw new Error(`{${token.arg}} is the plural's number and another value: ${message}`)
        }
      } else if (!['content', 'argument', 'octothorpe'].includes(token.type))
        throw new Error(`"${token.type}" is not supported: ${message}`)
    }
  }
  const tokens = parse(message)
  find(tokens)
  const text = (list, forms, counted) =>
    list
      .map((token) => {
        if (token.type === 'argument') return `{${token.arg}}`
        if (token.type === 'octothorpe') return `{${counted}}`
        if (token.type === 'plural') {
          const form = forms[plurals.findIndex((p) => p.token === token)]
          const chosen = token.cases.find((c) => c.key === form) ?? token.cases.find((c) => c.key === 'other')
          return text(chosen.tokens, forms, token.arg)
        }
        // An apostrophe straight before a brace quotes it: '{name}' would show as {name}.
        if (/[{}]/.test(token.value)) throw new Error(`a brace in the text (use ’ rather than ' beside a placeholder): ${message}`)
        return token.value
      })
      .join('')
  let combinations = [[]]
  for (const p of plurals) combinations = combinations.flatMap((c) => p.keys.map((k) => [...c, k]))
  return combinations.map((forms) => ({ forms, text: text(tokens, forms) }))
}

/** The names a message's plurals count by, in order. */
export const countedBy = (message) =>
  parse(message)
    .filter((token) => token.type === 'plural')
    .map((token) => token.arg)

/** Plain text as message text: apostrophes that would start quoting are doubled, and inside a
 * plural its number is `#`. */
function escaped(text, counted) {
  let out = text.replace(/'(?=['{}#<|])/g, "''")
  // A bare # in a plural would read as the number.
  if (counted) out = out.replace(/#/g, "'#'").replaceAll(`{${counted}}`, '#')
  return out
}

/** The message made of translated rows ([{ forms, text }], as toRows returns them). */
export function fromRows(rows, counted) {
  if (!counted.length) return escaped(rows[0].text)
  // The first plural holds whole sentences; a second one is nested in each of its forms. Within
  // the nesting `#` is the innermost number, so an outer one keeps its {name}.
  const build = (prefix, depth) => {
    const keys = [...new Set(rows.filter((r) => prefix.every((k, i) => r.forms[i] === k)).map((r) => r.forms[depth]))]
    const cases = keys.map((key) => {
      const forms = [...prefix, key]
      const inner =
        depth === counted.length - 1
          ? escaped(rows.find((r) => r.forms.join() === forms.join()).text, counted[depth])
          : build(forms, depth + 1)
      return `${key} {${inner}}`
    })
    return `{${counted[depth]}, plural, ${cases.join(' ')}}`
  }
  return build([], 0)
}

const PLACEHOLDER = /\{\w+\}|<\/?\w+\/?>/g

/** What is wrong with a row's translation, or null. A form other than "other" may leave its number
 * out ("Eine Änderung"). */
export function problem(en, translation, language, { forms = [], counted = [] } = {}) {
  const count = (text) => {
    const found = {}
    for (const p of text.match(PLACEHOLDER) ?? []) found[p] = (found[p] ?? 0) + 1
    return found
  }
  const want = count(en)
  const got = count(translation)
  const optional = new Set(counted.filter((_, i) => forms[i] !== 'other').map((name) => `{${name}}`))
  const missing = Object.keys(want).filter((p) => !got[p] && !optional.has(p))
  const extra = Object.keys(got).filter((p) => !want[p] || (p.startsWith('<') && got[p] !== want[p]))
  if (missing.length) return `lacks ${missing.join(', ')}`
  if (extra.length) return `has ${extra.join(', ')}, which the English does not`
  if (/[{}]/.test(translation.replace(PLACEHOLDER, ''))) return 'has a stray { or }'
  if (language === 'de-CH' && /ß/.test(translation)) return 'has ß; Swiss spelling is ss'
  return null
}

const words = (text) => new Set(text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [])

/** How alike two texts are by their words, 0 to 1. */
export function likeness(a, b) {
  const [x, y] = [words(a), words(b)]
  if (!x.size || !y.size) return 0
  return (2 * [...x].filter((w) => y.has(w)).length) / (x.size + y.size)
}

/** Reads a CSV, separated by whichever of ; , or tab its first line uses. */
export function readCsv(text) {
  const body = text.replace(/^\uFEFF/, '')
  const head = body.slice(0, body.search(/\r?\n|$/))
  const separator = [';', ',', '\t'].reduce((best, s) => (head.split(s).length > head.split(best).length ? s : best))
  const rows = [['']]
  let quoted = false
  for (let i = 0; i < body.length; i++) {
    const c = body[i]
    const row = rows.at(-1)
    if (quoted) {
      if (c !== '"') row[row.length - 1] += c
      else if (body[i + 1] === '"') row[row.length - 1] += body[++i]
      else quoted = false
    } else if (c === '"' && row.at(-1) === '') quoted = true
    else if (c === separator) row.push('')
    else if (c === '\n') rows.push([''])
    else if (c !== '\r') row[row.length - 1] += c
  }
  if (quoted) throw new Error('the CSV ends inside a quoted cell')
  const [header, ...lines] = rows
  return lines.filter((l) => l.some((c) => c !== '')).map((l) => Object.fromEntries(header.map((h, i) => [h, l[i] ?? ''])))
}

/** A CSV that Excel and LibreOffice open with their own import: semicolons, UTF-8 with its mark. */
export function writeCsv(columns, rows) {
  const cell = (value) => (/[";,\t\r\n]|^\s|\s$/.test(value) ? `"${value.replaceAll('"', '""')}"` : value)
  return `\uFEFF${[columns, ...rows.map((r) => columns.map((c) => r[c] ?? ''))].map((l) => l.map(cell).join(';')).join('\r\n')}\r\n`
}

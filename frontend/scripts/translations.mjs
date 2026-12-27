// The translator's side of the catalogs (ADR 0045, docs/translating.md):
//   export                 the catalogs into translations/phrases.csv, one row per phrase
//   translate [language]   the rows without a translation, drafted by a language model; with
//                          --again also those drafted before and not approved yet
//   import                 the CSV back into the catalogs

import { createHash } from 'node:crypto'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { formatter } from '@lingui/format-po'
import { countedBy, fromRows, likeness, pluralForms, problem, readCsv, toRows, writeCsv } from './phrases.mjs'

const ROOT = new URL('../../', import.meta.url)
const LOCALES = new URL('frontend/src/locales/', ROOT)
// The backend's catalogs: JSON by the English text, en.json written by `planlayer extract-texts`.
const BACKEND = new URL('backend/src/planlayer/locales/', ROOT)
const CSV = new URL('translations/phrases.csv', ROOT)
const LANGUAGES = JSON.parse(readFileSync(new URL('languages.json', LOCALES), 'utf8')).filter((l) => l.code !== 'en')
const COLUMNS = ['id', 'where', 'note', 'en', ...LANGUAGES.flatMap((l) => [l.code, `${l.code} status`])]

// The states of a translation: missing; the English changed, the old translation is shown; drafted
// by a model and not read yet (the catalog's "fuzzy" flag); done.
const NEW = 'new'
const CHANGED = 'changed'
const DRAFT = 'draft'
const OK = 'ok'
const FUZZY = 'fuzzy'

const po = formatter({ lineNumbers: false })
const catalogFile = (code) => new URL(`${code}.po`, LOCALES)

const backendFile = (code) => new URL(`${code}.json`, BACKEND)
const readJson = (file) => (existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : {})
const backendId = (text) => `be-${createHash('sha256').update(text).digest('hex').slice(0, 8)}`

/** A backend entry's one text, or its forms, as message text. */
const backendMessage = ({ text, forms }) =>
  forms
    ? fromRows(
        Object.entries(forms).map(([form, t]) => ({ forms: [form], text: t })),
        ['count'],
      )
    : fromRows([{ forms: [], text }], [])

/** The backend's phrases as catalog entries like those of the PO files, marked `backend`. A
 * translation of a text no longer in en.json is obsolete. */
function readBackend(code) {
  const english = readJson(backendFile('en'))
  const own = readJson(backendFile(code))
  const entry = (text, { one, note, where = [] }, translated) => ({
    backend: text,
    message: backendMessage(one === undefined ? { text } : { forms: { one, other: text } }),
    origin: where.map((module) => [module]),
    comments: note ? [note] : [],
    translation: translated ? backendMessage(translated) : '',
    extra: { flags: translated?.draft ? [FUZZY] : [] },
  })
  const all = Object.entries(english).map(([text, e]) => entry(text, e, own[text]))
  const left = Object.keys(own).filter((text) => !english[text])
  // The singular isn't kept with a translation; the likeness is judged by the other form.
  all.push(...left.map((text) => ({ ...entry(text, {}, own[text]), obsolete: true })))
  return Object.fromEntries(all.map((e) => [backendId(e.backend), e]))
}

function writeBackend(code, entries) {
  const out = {}
  for (const { backend, translation, extra } of entries.toSorted((a, b) => (a.backend < b.backend ? -1 : 1))) {
    if (!translation) continue
    const rows = toRows(translation)
    out[backend] = {
      ...(rows[0].forms.length ? { forms: Object.fromEntries(rows.map((r) => [r.forms[0], r.text])) } : { text: rows[0].text }),
      ...(extra?.flags?.includes(FUZZY) && { draft: true }),
    }
  }
  writeFileSync(backendFile(code), `${JSON.stringify(out, null, 1)}\n`)
}

function readPo(code) {
  if (!existsSync(catalogFile(code))) throw new Error(`no catalog for ${code}: run npm run i18n:extract`)
  return po.parse(readFileSync(catalogFile(code), 'utf8'), { locale: code, sourceLocale: 'en', filename: `${code}.po` })
}

const readCatalog = (code) => ({ ...readPo(code), ...readBackend(code) })

function writeCatalog(code, both) {
  const entries = Object.entries(both)
  const catalog = Object.fromEntries(entries.filter(([, e]) => e.backend === undefined))
  writeBackend(
    code,
    entries.map(([, e]) => e).filter((e) => e.backend !== undefined),
  )
  const file = catalogFile(code)
  const existing = readFileSync(file, 'utf8')
  writeFileSync(file, po.serialize(catalog, { locale: code, sourceLocale: 'en', filename: `${code}.po`, existing }))
}

const rowId = (id, forms) => [id, ...forms].join('.')

/** The translation of the English this phrase replaced: an obsolete phrase much like it, from the same file
 * (the backend's catalogs don't keep the file). */
function previous(entry, catalog) {
  const files = new Set((entry.origin ?? []).map(([file]) => file))
  let best = null
  for (const old of Object.values(catalog)) {
    if (!old.obsolete || !old.translation) continue
    if (entry.backend !== undefined ? old.backend === undefined : !(old.origin ?? []).some(([file]) => files.has(file))) continue
    const alike = likeness(old.message, entry.message)
    if (alike >= 0.6 && alike > (best?.alike ?? 0)) best = { alike, old }
  }
  return best?.old ?? null
}

/** Every phrase as CSV rows, from the catalogs. */
function catalogRows(catalogs) {
  const needed = [...new Set(LANGUAGES.flatMap((l) => pluralForms(l.code)))]
  const rows = []
  const [first] = Object.values(catalogs)
  for (const [id, entry] of Object.entries(first)) {
    if (entry.obsolete) continue
    const english = toRows(entry.message, needed)
    const phrase = english.map(({ forms, text }) => ({
      id: rowId(id, forms),
      where: [...new Set((entry.origin ?? []).map(([file]) => file.replace(/^.*\/|\.tsx?$/g, '')))].join(', '),
      note: [entry.context, ...new Set(entry.comments ?? []), forms.length ? `plural form: ${forms.join(', ')}` : '']
        .filter(Boolean)
        .join('; '),
      en: text,
      // Not columns: what the import needs to put the phrase together again.
      phrase: id,
      forms,
      counted: countedBy(entry.message),
    }))
    for (const { code } of LANGUAGES) {
      const own = catalogs[code][id]
      const old = own.translation ? null : previous(own, catalogs[code])
      const source = own.translation || old?.translation
      const translated = source ? toRows(source, needed) : []
      const status = own.translation ? (own.extra?.flags?.includes(FUZZY) ? DRAFT : OK) : old ? CHANGED : NEW
      for (const row of phrase) {
        // The old phrase may have had no plural, or another one.
        const found = translated.find((t) => t.forms.join() === row.forms.join()) ?? (old ? translated.at(-1) : undefined)
        row[code] = found?.text ?? ''
        row[`${code} status`] = status
        // For the model: what the old translation said, once someone had approved it.
        if (old && !old.extra?.flags?.includes(FUZZY)) row[`${code} before`] = old.message
      }
    }
    rows.push(...phrase)
  }
  return rows
}

const readCatalogs = () => Object.fromEntries(LANGUAGES.map((l) => [l.code, readCatalog(l.code)]))
const writeRows = (rows) => writeFileSync(CSV, writeCsv(COLUMNS, rows))

function counts(rows, code) {
  const by = {}
  for (const r of rows) by[r[`${code} status`]] = (by[r[`${code} status`]] ?? 0) + 1
  return [OK, DRAFT, CHANGED, NEW]
    .filter((s) => by[s])
    .map((s) => `${by[s]} ${s}`)
    .join(', ')
}

/** The CSV's rows beside the catalogs' own, by id. */
function matched(rows) {
  if (!existsSync(CSV)) return []
  const known = new Map(rows.map((r) => [r.id, r]))
  return readCsv(readFileSync(CSV, 'utf8')).map((csv) => ({ csv, row: known.get(csv.id) }))
}

/** Whether the CSV holds a translation the catalogs lack: its row differs from the catalogs'. */
const edited = ({ csv, row }, code) =>
  row && csv[code]?.trim() && (csv[code].trim() !== row[code] || csv[`${code} status`] !== row[`${code} status`])

function exportCsv() {
  const rows = catalogRows(readCatalogs())
  const open = matched(rows).filter((m) => LANGUAGES.some((l) => edited(m, l.code)))
  if (open.length && !process.argv.includes('--discard')) {
    throw new Error(`phrases.csv holds ${open.length} rows that are not imported: run i18n:import first, or export with -- --discard`)
  }
  writeRows(rows)
  console.log(`translations/phrases.csv: ${rows.length} rows`)
  for (const l of LANGUAGES) console.log(`  ${l.code}: ${counts(rows, l.code)}`)
}

function importCsv() {
  const catalogs = readCatalogs()
  const rows = catalogRows(catalogs)
  const pairs = matched(rows)
  if (!pairs.length) throw new Error('no translations/phrases.csv: run npm run i18n:export')
  const refused = []
  const seen = new Map()
  for (const { csv, row } of pairs) {
    if (!row) refused.push(`${csv.id}: the phrase is no longer in the app ("${csv.en}")`)
    else if (csv.en !== row.en) refused.push(`${csv.id}: the en column was edited; it must read "${row.en}"`)
    else seen.set(row.id, csv)
  }
  const phrases = Map.groupBy(rows, (r) => r.phrase)
  for (const { code } of LANGUAGES) {
    let written = 0
    for (const [id, own] of phrases) {
      const cells = own.map((row) => {
        const csv = seen.get(row.id)
        const text = (csv?.[code] ?? '').trim()
        // A status left as it was: a text typed over a missing or an outdated one is done.
        let status = (csv?.[`${code} status`] ?? '').trim().toLowerCase()
        if (status === NEW || status === '' || (status === CHANGED && text !== row[code])) status = OK
        return { row, text, status }
      })
      const filled = cells.filter((c) => c.text && c.status !== CHANGED)
      if (!filled.length) continue
      const wrong = filled.flatMap(({ row, text, status }) => {
        const what = [OK, DRAFT].includes(status) ? problem(row.en, text, code, row) : `has an unknown status "${status}"`
        return what ? [`${row.id} ${code}: "${text}" ${what}`] : []
      })
      const forms = pluralForms(code)
      // The forms this language uses, and exact ones such as "=0".
      const wanted = cells.filter((c) => c.row.forms.every((f) => forms.includes(f) || f.startsWith('=')))
      const lacking = wanted.filter((c) => !filled.includes(c))
      if (lacking.length)
        wrong.push(`${lacking.map((c) => c.row.id).join(', ')} ${code}: the phrase's other forms are translated, this one is not`)
      if (wrong.length) {
        refused.push(...wrong)
        continue
      }
      const entry = catalogs[code][id]
      const translation = fromRows(
        wanted.map((c) => ({ forms: c.row.forms, text: c.text })),
        own[0].counted,
      )
      const draft = wanted.some((c) => c.status === DRAFT)
      const flags = (entry.extra?.flags ?? []).filter((f) => f !== FUZZY)
      if (draft) flags.push(FUZZY)
      if (entry.translation !== translation || draft !== !!entry.extra?.flags?.includes(FUZZY)) written++
      entry.translation = translation
      entry.extra = { ...entry.extra, flags }
    }
    // Phrases that left the app are kept while one that may replace them has no translation.
    if (!Object.values(catalogs[code]).some((e) => !e.obsolete && !e.translation)) {
      for (const [id, e] of Object.entries(catalogs[code])) if (e.obsolete) delete catalogs[code][id]
    }
    writeCatalog(code, catalogs[code])
    console.log(`${code}: ${written} phrases written; ${counts(catalogRows(catalogs), code)}`)
  }
  if (refused.length) {
    console.error(`\nNot imported (${refused.length}):\n  ${refused.join('\n  ')}`)
    process.exitCode = 1
  }
}

// --- Drafts by a language model ---------------------------------------------------------------

const BATCH = 20
const PARALLEL = 12

/** translations/prompt.md: its general part, and the section named after the language. */
function instructions(language) {
  const [general, ...sections] = readFileSync(new URL('translations/prompt.md', ROOT), 'utf8').split(/^## /m)
  const own = sections.find((s) => s.split('\n')[0].trim() === language.code)
  return `${general.replaceAll('{language}', language.name).trim()}\n\n${own ? own.slice(own.indexOf('\n')).trim() : ''}`.trim()
}

/** The glossary's terms that occur in the texts. */
function glossary(code, texts) {
  const all = texts.join('\n').toLowerCase()
  // "entity" is also found as "entities".
  const occurs = (term) => all.includes(term) || (term.endsWith('y') && all.includes(`${term.slice(0, -1)}ies`))
  return readCsv(readFileSync(new URL('translations/glossary.csv', ROOT), 'utf8'))
    .filter((g) => g[code] && occurs(g.en.toLowerCase()))
    .map((g) => `${g.en} = ${g[code]}${g.note ? ` (${g.note})` : ''}`)
}

async function ask(language, rows, wrong = new Map()) {
  const { PLANLAYER_LLM_URL: url, PLANLAYER_LLM_MODEL: model, PLANLAYER_LLM_KEY: key } = process.env
  const terms = glossary(
    language.code,
    rows.map((r) => r.en),
  )
  const phrases = Object.fromEntries(
    rows.map((r, i) => [
      i + 1,
      {
        english: r.en,
        screen: r.where,
        ...(r.note && { note: r.note }),
        ...(r[`${language.code} before`] && {
          previous_english: r[`${language.code} before`],
          previous_translation: r[language.code],
        }),
        ...(wrong.has(r.id) && { rejected: wrong.get(r.id) }),
      },
    ]),
  )
  const keys = Object.keys(phrases)
  const response = await fetch(`${url.replace(/\/$/, '')}/chat/completions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(key && { Authorization: `Bearer ${key}` }) },
    signal: AbortSignal.timeout(300_000),
    body: JSON.stringify({
      model,
      temperature: 0.2,
      max_tokens: 16384,
      chat_template_kwargs: { enable_thinking: false },
      messages: [
        { role: 'system', content: `${instructions(language)}${terms.length ? `\n\nGlossary, to be followed:\n${terms.join('\n')}` : ''}` },
        { role: 'user', content: JSON.stringify(phrases, null, 1) },
      ],
      response_format: {
        type: 'json_schema',
        json_schema: {
          name: 'translations',
          strict: true,
          schema: {
            type: 'object',
            properties: Object.fromEntries(keys.map((k) => [k, { type: 'string' }])),
            required: keys,
            additionalProperties: false,
          },
        },
      },
    }),
  })
  if (!response.ok) throw new Error(`the model answered ${response.status}: ${(await response.text()).slice(0, 300)}`)
  const [choice] = (await response.json()).choices
  if (choice.finish_reason === 'length') throw new Error('the model’s answer was cut off')
  const answer = JSON.parse(choice.message.content)
  return rows.map((r, i) => {
    const text = String(answer[i + 1] ?? '').trim()
    // Swiss spelling has no ß, whatever the model writes.
    return language.code === 'de-CH' ? text.replaceAll('ß', 'ss') : text
  })
}

/** What a model gets wrong that a translator may do on purpose: a full stop the English does not have,
 * and in French and Italian a capital at the start of a phrase that continues a sentence. */
function misdrafted(en, text, code) {
  if (/[^.]\.$/.test(text) && !/\.$/.test(en)) return 'ends with a full stop, the English does not'
  if (code !== 'de-CH' && /^[a-z]+ /.test(en) && /^\p{Lu}\p{Ll}/u.test(text)) return 'starts with a capital, the English does not'
  return null
}

async function translate() {
  // --again: every draft; --again=word: those whose English has the word.
  const flag = process.argv.find((a) => a.startsWith('--again'))
  const word = flag?.split('=')[1]?.toLowerCase() ?? ''
  const again = (r) => flag !== undefined && r.en.toLowerCase().includes(word)
  const asked = process.argv.slice(3).filter((a) => a !== flag)
  const unknown = asked.filter((code) => !LANGUAGES.some((l) => l.code === code))
  if (unknown.length) throw new Error(`no language ${unknown.join(', ')}; there are ${LANGUAGES.map((l) => l.code).join(', ')}`)
  if (!process.env.PLANLAYER_LLM_URL || !process.env.PLANLAYER_LLM_MODEL)
    throw new Error('set PLANLAYER_LLM_URL and PLANLAYER_LLM_MODEL, in the environment or in translations/.env')
  const pairs = matched(catalogRows(readCatalogs())).filter((m) => m.row)
  if (!pairs.length) throw new Error('no translations/phrases.csv: run npm run i18n:export')
  const all = pairs.map(({ csv, row }) => ({ ...row, ...csv, forms: row.forms, counted: row.counted, phrase: row.phrase }))

  const failed = []
  const queue = []
  let total = 0
  let done = 0
  for (const language of LANGUAGES.filter((l) => !asked.length || asked.includes(l.code))) {
    const status = `${language.code} status`
    const open = all.filter(
      (r) => (r[status] === NEW && !r[language.code].trim()) || r[status] === CHANGED || (again(r) && r[status] === DRAFT),
    )
    total += open.length
    // A phrase's plural forms stay in one batch, so that they read alike.
    let batch = []
    for (const phrase of Map.groupBy(open, (r) => r.phrase).values()) {
      if (batch.length && batch.length + phrase.length > BATCH) {
        queue.push({ language, batch })
        batch = []
      }
      batch.push(...phrase)
    }
    if (batch.length) queue.push({ language, batch })
  }

  const run = async ({ language, batch }) => {
    const wrong = new Map()
    let left = batch
    for (let attempt = 0; attempt < 2 && left.length; attempt++) {
      const texts = await ask(language, left, wrong)
      left = left.filter((row, i) => {
        const what = texts[i] ? (problem(row.en, texts[i], language.code, row) ?? misdrafted(row.en, texts[i], language.code)) : 'is empty'
        if (what) {
          wrong.set(row.id, `"${texts[i]}" ${what}`)
          return true
        }
        row[language.code] = texts[i]
        row[`${language.code} status`] = DRAFT
        return false
      })
    }
    failed.push(...left.map((r) => `${r.id} ${language.code} "${r.en}": ${wrong.get(r.id)}`))
    done += batch.length
    // Written after every batch: a run that stops keeps what it has.
    writeRows(all)
    console.log(`  ${done} of ${total}`)
  }
  console.log(`${total} translations to draft`)
  await Promise.all(
    Array.from({ length: PARALLEL }, async () => {
      for (let next = queue.shift(); next; next = queue.shift()) await run(next)
    }),
  )
  for (const l of LANGUAGES) console.log(`  ${l.code}: ${counts(all, l.code)}`)
  if (failed.length) {
    console.error(`\nLeft untranslated, the model’s answer did not fit (${failed.length}):\n  ${failed.join('\n  ')}`)
    process.exitCode = 1
  }
}

const commands = { export: exportCsv, import: importCsv, translate }
const command = commands[process.argv[2]]
try {
  if (!command) throw new Error(`usage: translations.mjs ${Object.keys(commands).join(' | ')}`)
  await command()
} catch (e) {
  console.error(e.message)
  process.exitCode = 1
}

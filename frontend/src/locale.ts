import { i18n } from '@lingui/core'

// The locales of dates and months, for `Intl` formats kept as constants. Read when the app's
// modules load, after the language: main.tsx must not import this file.

/** Months and relative times: "Sep 2026", "2 hours ago". */
export const LOCALE = i18n.locale

/** A label within a sentence: in lower case, but in German, whose nouns keep their capital. */
export function inSentence(label: string): string {
  return i18n.locale.startsWith('de') ? label : label.toLowerCase()
}

/** "Sales and order intake": the parts of a sentence, joined as the language does. */
export function andList(items: string[]): string {
  return new Intl.ListFormat(LOCALE).format(items)
}

/** Dates with a day; in English the day comes first: "5 Dec 2026". */
export const DATE_LOCALE = i18n.locale === 'en' ? 'en-GB' : i18n.locale

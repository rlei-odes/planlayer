import { i18n } from '@lingui/core'

// The locales of dates and months, for `Intl` formats kept as constants. Read when the app's
// modules load, after the language: main.tsx must not import this file.

/** Months and relative times: "Sep 2026", "2 hours ago". */
export const LOCALE = i18n.locale

/** Dates with a day; in English the day comes first: "5 Dec 2026". */
export const DATE_LOCALE = i18n.locale === 'en' ? 'en-GB' : i18n.locale

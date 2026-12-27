import { i18n, type Messages } from '@lingui/core'
import languages from './locales/languages.json'

// The interface language (ADR 0045). It is fixed for as long as the page is loaded: main.tsx loads
// it before the app's modules, so a label may be a constant, and changing it reloads the page.
// The server keeps the choice; the browser remembers it for the next load.

const STORED = 'planlayer.language'

/** The languages to choose from: those translated in full, in development all of them. */
export const LANGUAGES = languages.filter((l) => l.offered || import.meta.env.DEV)

const known = (code: string | null) => LANGUAGES.find((l) => l.code === code)?.code

function stored(): string | null {
  try {
    return localStorage.getItem(STORED)
  } catch {
    return null
  }
}

/** The language this page is to load in: in development what `?lang=` asks for, else the last one. */
export function language(): string {
  const asked = import.meta.env.DEV ? new URLSearchParams(location.search).get('lang') : null
  return known(asked) ?? known(stored()) ?? 'en'
}

/** Shows the app in a language, English for one it doesn't have. True when the page reloads for
 * it; a browser that keeps nothing (private mode) stays as it is rather than reload for ever. */
export function follow(code: string): boolean {
  const wanted = known(code) ?? 'en'
  try {
    localStorage.setItem(STORED, wanted)
  } catch {
    return false
  }
  if (language() !== wanted || wanted === i18n.locale) return false
  location.reload()
  return true
}

/** On the login page: the installation's language, until a user's was shown in this browser. */
export function followDefault(code: string): boolean {
  return known(stored()) ? false : follow(code)
}

export async function loadLanguage(code: string): Promise<void> {
  const { messages } = (await import(`./locales/${code}.po`)) as { messages: Messages }
  i18n.loadAndActivate({ locale: code, messages })
  document.documentElement.lang = code
}

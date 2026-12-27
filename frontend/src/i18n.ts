import { i18n, type Messages } from '@lingui/core'
import languages from './locales/languages.json'

// The interface language (ADR 0045). It is fixed for as long as the page is loaded: main.tsx loads
// it before the app's modules, so a label may be a constant, and changing it reloads the page.

/** The language to show: English, and in development what `?lang=` asks for. */
export function language(): string {
  const asked = import.meta.env.DEV ? new URLSearchParams(location.search).get('lang') : null
  return languages.find((l) => l.code === asked)?.code ?? 'en'
}

export async function loadLanguage(code: string): Promise<void> {
  const { messages } = (await import(`./locales/${code}.po`)) as { messages: Messages }
  i18n.loadAndActivate({ locale: code, messages })
  document.documentElement.lang = code
}

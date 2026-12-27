import { readFileSync } from 'node:fs'
import { defineConfig } from '@lingui/cli'
import { formatter } from '@lingui/format-po'
import { createSwcExtractor } from '@lingui/native-tools'

// The interface languages (ADR 0045): those in src/locales/languages.json, each with a catalog
// beside it. English is the text in the code; its catalog is extracted, never edited.
const languages = JSON.parse(readFileSync(new URL('./src/locales/languages.json', import.meta.url), 'utf8')) as { code: string }[]

export default defineConfig({
  sourceLocale: 'en',
  locales: languages.map((l) => l.code),
  // A phrase without a translation shows in English.
  fallbackLocales: { default: 'en' },
  catalogs: [{ path: '<rootDir>/src/locales/{locale}', include: ['src'], exclude: ['**/*.test.ts', 'src/schema.ts'] }],
  // Without line numbers a catalog changes only when a phrase does.
  format: formatter({ lineNumbers: false }),
  orderBy: 'message',
  extractors: [createSwcExtractor()],
})

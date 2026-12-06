// Source files stay a size one can read: a page past the warning size is due to have its parts
// moved into component files; past the limit the lint fails. The backend has the same check in
// its tests (backend/tests/test_file_size.py). The generated API types (src/schema.ts) are left
// out. Run by `npm run lint`.

import { readdirSync, readFileSync } from 'node:fs'
import { join, relative } from 'node:path'

const WARN_LINES = 1400
const MAX_LINES = 1800
const SRC = new URL('../src/', import.meta.url).pathname
const GENERATED = new Set(['schema.ts'])

const files = readdirSync(SRC, { recursive: true }).filter((f) => /\.tsx?$/.test(f) && !GENERATED.has(f))
const over = []
for (const file of files) {
  const lines = readFileSync(join(SRC, file), 'utf8').split('\n').length - 1
  const name = relative(SRC, join(SRC, file))
  if (lines > MAX_LINES) over.push(`${name}: ${lines} lines`)
  else if (lines > WARN_LINES)
    console.warn(`${name} has ${lines} lines (warning at ${WARN_LINES}, limit ${MAX_LINES}): move parts into their own files`)
}
if (over.length) {
  console.error(`Source files past ${MAX_LINES} lines:\n  ${over.join('\n  ')}`)
  process.exit(1)
}

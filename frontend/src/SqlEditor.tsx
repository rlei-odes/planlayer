// The query editor on Sources: SQL highlighting in the source's dialect, completion of the
// source's tables, and the tables it knows marked, so a name the source would refuse stands out
// before the query runs.
//
// Dependencies: CodeMirror 6 (@codemirror/*, @lezer/highlight; MIT). A plain textarea can't
// highlight; CodeMirror's SQL package parses each dialect a source might speak (PostgreSQL today)
// and completes table names from a list. @lezer/common, @lezer/lr and style-mod are CodeMirror's
// own dependencies, listed to pin them: npm overrides would install a copy per package, and
// CodeMirror needs one shared @lezer/common, or no syntax is highlighted.

import { autocompletion, completionKeymap } from '@codemirror/autocomplete'
import { defaultKeymap, history, historyKeymap } from '@codemirror/commands'
import { PostgreSQL, type SQLDialect, sql } from '@codemirror/lang-sql'
import { HighlightStyle, syntaxHighlighting, syntaxTree } from '@codemirror/language'
import { Compartment, EditorState, type Extension, RangeSetBuilder } from '@codemirror/state'
import {
  Decoration,
  type DecorationSet,
  EditorView,
  ViewPlugin,
  type ViewUpdate,
  keymap,
  placeholder as placeholderText,
} from '@codemirror/view'
import { tags as t } from '@lezer/highlight'
import { useEffect, useLayoutEffect, useRef } from 'react'

export type SourceTable = { schema: string; name: string }

const STYLE = HighlightStyle.define([
  { tag: t.keyword, color: 'var(--accent)', fontWeight: '600' },
  { tag: [t.typeName, t.standard(t.name)], color: 'var(--accent-ink)' },
  { tag: [t.string, t.number, t.bool, t.null], color: 'var(--warn)' },
  { tag: t.comment, color: 'var(--ink-3)', fontStyle: 'italic' },
])

const THEME = EditorView.theme({
  '&': {
    border: '1px solid var(--line)',
    borderRadius: 'var(--radius-s)',
    background: 'var(--head)',
    color: 'var(--ink)',
    transition: 'border-color 0.15s, box-shadow 0.15s',
  },
  '&.cm-focused': {
    outline: 'none',
    borderColor: 'var(--accent-2)',
    boxShadow: '0 0 0 3px var(--accent-tint)',
  },
  '.cm-scroller': { fontFamily: 'var(--mono)', fontSize: '12px', lineHeight: '1.5', maxHeight: '420px', overflow: 'auto' },
  '.cm-content': { minHeight: '84px', padding: '6px 0', caretColor: 'var(--ink)' },
  '.cm-line': { padding: '0 9px' },
  '.cm-placeholder': { color: 'var(--ink-3)' },
  '.cm-selectionBackground, &.cm-focused .cm-selectionBackground': { background: 'var(--accent-tint) !important' },
  '.cm-known': { color: 'var(--ok)', fontWeight: '600' },
  '.cm-tooltip': { border: '1px solid var(--line)', background: 'var(--surface)', color: 'var(--ink)' },
  '.cm-tooltip-autocomplete > ul': { fontFamily: 'var(--mono)', fontSize: '12px' },
  '.cm-tooltip-autocomplete > ul > li[aria-selected]': { background: 'var(--accent-tint)', color: 'var(--accent-ink)' },
})

const KNOWN = Decoration.mark({ class: 'cm-known' })
const QUALIFIED = /\b([A-Za-z_][\w$]*)\s*\.\s*([A-Za-z_][\w$]*)\b/g
const AFTER_FROM = /\b(?:from|join)\s+([A-Za-z_][\w$]*)\b(?!\s*\.)/gi

/** Marks the tables the source has: schema.table, and a bare name after FROM or JOIN that the
 * search path finds. Postgres folds unquoted names to lower case, so the written name is too. */
function knownTables(tables: SourceTable[], searchPath: string[]): Extension {
  const qualified = new Set(tables.map((x) => `${x.schema}.${x.name}`))
  const bare = new Set(tables.filter((x) => searchPath.includes(x.schema)).map((x) => x.name))
  const mark = (view: EditorView): DecorationSet => {
    const found: [number, number][] = []
    const tree = syntaxTree(view.state)
    const inText = (pos: number) => /Comment|String/.test(tree.resolveInner(pos, 1).name)
    for (const { from, to } of view.visibleRanges) {
      const text = view.state.doc.sliceString(from, to)
      for (const m of text.matchAll(QUALIFIED)) {
        if (qualified.has(`${m[1].toLowerCase()}.${m[2].toLowerCase()}`)) found.push([from + m.index, from + m.index + m[0].length])
      }
      for (const m of text.matchAll(AFTER_FROM)) {
        const start = from + m.index + m[0].length - m[1].length
        if (bare.has(m[1].toLowerCase())) found.push([start, start + m[1].length])
      }
    }
    const builder = new RangeSetBuilder<Decoration>()
    for (const [a, b] of found.sort((x, y) => x[0] - y[0])) if (!inText(a)) builder.add(a, b, KNOWN)
    return builder.finish()
  }
  return ViewPlugin.fromClass(
    class {
      decorations: DecorationSet
      constructor(view: EditorView) {
        this.decorations = mark(view)
      }
      update(u: ViewUpdate) {
        if (u.docChanged || u.viewportChanged || syntaxTree(u.startState) !== syntaxTree(u.state)) this.decorations = mark(u.view)
      }
    },
    { decorations: (p) => p.decorations },
  )
}

function language(dialect: SQLDialect, tables: SourceTable[], searchPath: string[]): Extension {
  return [
    sql({ dialect, upperCaseKeywords: true, schema: Object.fromEntries(tables.map((x) => [`${x.schema}.${x.name}`, []])) }),
    knownTables(tables, searchPath),
  ]
}

export default function SqlEditor({
  value,
  onChange,
  maxLength,
  tables,
  searchPath,
  ariaLabel,
  placeholder,
  dialect = PostgreSQL,
}: {
  value: string
  onChange: (value: string) => void
  maxLength: number
  tables: SourceTable[]
  /** Schemas a table named without its schema is looked up in, in order. */
  searchPath: string[]
  ariaLabel: string
  placeholder?: string
  dialect?: SQLDialect
}) {
  const host = useRef<HTMLDivElement>(null)
  const view = useRef<EditorView | null>(null)
  const lang = useRef(new Compartment())
  const changed = useRef(onChange)
  useLayoutEffect(() => {
    changed.current = onChange
  })

  // The editor is made once; the props it reads later reach it through the effects below.
  useEffect(() => {
    const v = new EditorView({
      parent: host.current!,
      state: EditorState.create({
        doc: value,
        extensions: [
          history(),
          autocompletion(),
          keymap.of([...completionKeymap, ...defaultKeymap, ...historyKeymap]),
          syntaxHighlighting(STYLE),
          EditorView.lineWrapping,
          THEME,
          placeholderText(placeholder ?? ''),
          EditorView.contentAttributes.of({ 'aria-label': ariaLabel, spellcheck: 'false' }),
          // The query's maximum, as maxLength on a textarea: a change past it doesn't happen.
          EditorState.transactionFilter.of((tr) => (tr.docChanged && tr.newDoc.length > maxLength ? [] : tr)),
          EditorView.updateListener.of((u) => {
            if (u.docChanged) changed.current(u.state.doc.toString())
          }),
          lang.current.of(language(dialect, tables, searchPath)),
        ],
      }),
    })
    view.current = v
    return () => {
      v.destroy()
      view.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    view.current?.dispatch({ effects: lang.current.reconfigure(language(dialect, tables, searchPath)) })
  }, [dialect, tables, searchPath])

  // A value set from outside (a saved mapping, an undo) replaces what the editor holds.
  useEffect(() => {
    const v = view.current
    if (v && v.state.doc.toString() !== value) v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: value } })
  }, [value])

  return <div ref={host} className="md-query-editor" />
}

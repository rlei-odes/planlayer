import { useCallback, useEffect, useState } from 'react'

// A sheet's saves (edits, pastes, undo and redo), run one after another in the order they were
// made. Each takes the sheet as the save before it left it, so its expected row versions are
// current: a second quick edit of a cell isn't refused as a conflict with the first, and an
// earlier reply can't arrive last and hide a later change. That holds per cost center, also for
// one switched away from while its saves still run. A reply for a cost center no longer shown is
// not drawn.

type Sheet = { cost_center_code: string }

export type SaveTask<T> = (current: T, shown: () => boolean) => Promise<T | null>

export type SaveQueue<T> = {
  /** Queue a save of the sheet `from` (the one the user changed). The task gets that sheet as
   * the saves before left it, and whether it is still the one shown; it returns the sheet to
   * draw, or null. The promise settles once the save has run. */
  run: (from: T, task: SaveTask<T>) => Promise<void>
  /** Settles once every save queued so far has run: what a submit or another action that reads
   * the sheet's values waits for. */
  idle: () => Promise<void>
  /** The sheet now shown, loaded or saved. */
  seen: (sheet: T | null) => void
  /** Where replies and errors go (the page's current handlers). */
  bind: (show: (s: T) => void, onError: (e: unknown) => void) => void
}

export function saveQueue<T extends Sheet>(
  show: (s: T) => void,
  onError: (e: unknown) => void,
  onPending: (delta: number) => void,
): SaveQueue<T> {
  let handlers = { show, onError }
  let shownSheet: T | null = null
  const lastSaved = new Map<string, T>() // per cost center, the sheet as the last save left it
  const answers = new WeakSet<T>() // the sheets the saves returned
  let tail: Promise<void> = Promise.resolve()
  return {
    seen(sheet) {
      shownSheet = sheet
      // A save's answer is drawn and seen after it arrived, possibly after a later save's (the
      // page's effects run late): only a sheet loaded anew replaces the last save's.
      if (sheet && !answers.has(sheet)) lastSaved.set(sheet.cost_center_code, sheet)
    },
    idle: () => tail,
    bind(show, onError) {
      handlers = { show, onError }
    },
    run(from, task) {
      onPending(1)
      const code = from.cost_center_code
      const shown = () => shownSheet?.cost_center_code === code
      tail = tail
        .then(async () => {
          try {
            const next = await task(lastSaved.get(code) ?? from, shown)
            if (next) {
              answers.add(next)
              lastSaved.set(code, next)
              if (shown()) {
                shownSheet = next
                handlers.show(next)
              }
            }
          } finally {
            onPending(-1)
          }
        })
        .catch((e: unknown) => handlers.onError(e))
      return tail
    },
  }
}

export function useSaveQueue<T extends Sheet>(sheet: T | null, show: (s: T) => void, onError: (e: unknown) => void) {
  const [pending, setPending] = useState(0)
  const [queue] = useState(() => saveQueue<T>(show, onError, (delta) => setPending((n) => n + delta)))
  useEffect(() => queue.bind(show, onError), [queue, show, onError])
  useEffect(() => queue.seen(sheet), [queue, sheet])
  const run = useCallback((from: T, task: SaveTask<T>) => queue.run(from, task), [queue])
  return { run, idle: queue.idle, saving: pending > 0 }
}

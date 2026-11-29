import { useCallback, useEffect, useRef, useState } from 'react'

// A sheet's saves (edits, pastes, undo and redo), run one after another in the order they were
// made. Each takes the sheet as the save before it left it, so its expected row versions are
// current: a second quick edit of a cell isn't refused as a conflict with the first, and an
// earlier reply can't arrive last and hide a later change. A reply for a cost center no longer
// shown is not drawn.

type Sheet = { cost_center_code: string }

export type SaveTask<T> = (current: T, shown: () => boolean) => Promise<T | null>

export function useSaveQueue<T extends Sheet>(sheet: T | null, show: (s: T) => void, onError: (e: unknown) => void) {
  const latest = useRef(sheet)
  useEffect(() => {
    latest.current = sheet
  }, [sheet])
  const tail = useRef<Promise<void>>(Promise.resolve())
  const [pending, setPending] = useState(0)

  /** Queue a save of the sheet `from` (the one the user changed). The task gets that sheet as
   * the saves before left it, and whether it is still the one shown; it returns the sheet to
   * draw, or null. The promise settles once the save has run. */
  const run = useCallback(
    (from: T, task: SaveTask<T>): Promise<void> => {
      setPending((n) => n + 1)
      const code = from.cost_center_code
      const shown = () => latest.current?.cost_center_code === code
      tail.current = tail.current
        .then(async () => {
          try {
            const next = await task(shown() ? latest.current! : from, shown)
            if (next && shown()) {
              latest.current = next
              show(next)
            }
          } finally {
            setPending((n) => n - 1)
          }
        })
        .catch(onError)
      return tail.current
    },
    [show, onError],
  )

  return { run, saving: pending > 0 }
}

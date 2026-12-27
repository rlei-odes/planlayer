import { t } from '@lingui/core/macro'
import { useCallback, useEffect, useEffectEvent, useState } from 'react'
import { ConflictError } from './api'
import type { SaveTask } from './saveQueue'

// Undo and redo on a sheet (E-05, ADR 0010): the change batches of this visit, newest last.
// Undoing a batch writes a new one, which goes on the other stack, so redo is undoing the undo.
// Ctrl+Z / Cmd+Z undoes, Ctrl+Y or Ctrl+Shift+Z redoes, unless a text field (the cell editor
// included) has the focus: there the keys undo typing, as usual.

type Sheet = { cost_center_code: string; batch_id?: string | null }

export type Undo = {
  undoStack: string[]
  redoStack: string[]
  step: (direction: 'undo' | 'redo') => void
}

export function useUndo<T extends Sheet>({
  sheet,
  run,
  blocked,
  undo,
  reload,
  onStep,
  onConflict,
}: {
  /** The sheet shown. */
  sheet: T | null
  /** The sheet's save queue: a step runs in turn with the edits. */
  run: (from: T, task: SaveTask<T>) => Promise<void>
  /** No step now: a save under way, the sheet locked. */
  blocked: boolean
  undo: (current: T, batch: string) => Promise<T>
  reload: (current: T) => Promise<T>
  onStep: () => void
  onConflict: (text: string) => void
}) {
  const [undoStack, setUndoStack] = useState<string[]>([])
  const [redoStack, setRedoStack] = useState<string[]>([])

  /** A new change: its batch can be undone, and nothing redone any more. */
  const done = useCallback((batch: string | null | undefined) => {
    if (batch) setUndoStack((s) => [...s, batch])
    setRedoStack([])
  }, [])
  /** Another cost center or round: its own steps, none yet. */
  const reset = useCallback(() => {
    setUndoStack([])
    setRedoStack([])
  }, [])

  function step(direction: 'undo' | 'redo') {
    const stack = direction === 'undo' ? undoStack : redoStack
    const batch = stack[stack.length - 1]
    if (!sheet || !batch || blocked) return
    const take = direction === 'undo' ? setUndoStack : setRedoStack
    const give = direction === 'undo' ? setRedoStack : setUndoStack
    void run(sheet, async (current, shown) => {
      try {
        const updated = await undo(current, batch)
        if (shown()) {
          take((s) => s.slice(0, -1))
          if (updated.batch_id) give((s) => [...s, updated.batch_id!])
          onStep()
        }
        return updated
      } catch (e) {
        if (!(e instanceof ConflictError) || !shown()) throw e
        // Someone else changed them since: this step can't be taken any more.
        take((s) => s.slice(0, -1))
        onConflict(
          direction === 'undo'
            ? t`Can’t undo: someone else has changed the same values since. The latest values are shown, nothing was changed.`
            : t`Can’t redo: someone else has changed the same values since. The latest values are shown, nothing was changed.`,
        )
        return reload(current)
      }
    })
  }

  const onKey = useEffectEvent((e: KeyboardEvent) => {
    const target = e.target as HTMLElement | null
    if (!(e.ctrlKey || e.metaKey) || target?.closest('input, textarea, [contenteditable="true"]')) return
    const key = e.key.toLowerCase()
    if (key === 'z' && !e.shiftKey) {
      e.preventDefault()
      step('undo')
    } else if (key === 'y' || (key === 'z' && e.shiftKey)) {
      e.preventDefault()
      step('redo')
    }
  })
  useEffect(() => {
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  return { undoStack, redoStack, step, done, reset }
}

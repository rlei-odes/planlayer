import { plural, t } from '@lingui/core/macro'
import { RedoIcon, UndoIcon } from './icons'
import type { Undo } from './undo'

/** A sheet's undo and redo buttons, off while a save is under way. */
export default function UndoButtons({ undo, saving }: { undo: Undo; saving: boolean }) {
  const steps = undo.undoStack.length
  return (
    <span className="pl-undo" role="group" aria-label={t`Undo and redo`}>
      <button
        type="button"
        className="su-icon"
        disabled={steps === 0 || saving}
        onClick={() => undo.step('undo')}
        aria-label={t`Undo`}
        title={[t`Undo your last change (Ctrl+Z)`, steps ? plural(steps, { one: '# step', other: '# steps' }) : '']
          .filter(Boolean)
          .join(' · ')}
      >
        <UndoIcon />
      </button>
      <button
        type="button"
        className="su-icon"
        disabled={undo.redoStack.length === 0 || saving}
        onClick={() => undo.step('redo')}
        aria-label={t`Redo`}
        title={t`Redo (Ctrl+Y)`}
      >
        <RedoIcon />
      </button>
    </span>
  )
}

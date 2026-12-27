import { t } from '@lingui/core/macro'
import { type KeyboardEvent, type ReactNode, useCallback, useRef, useState } from 'react'
import LeaveDialog from './LeaveDialog'

// How a dialog closes. Every way out (×, Cancel, Escape, the backdrop) calls `request`, which
// closes at once when nothing changed and otherwise asks first, with the same dialog the app shows
// before leaving a page. Render `guard` after the dialog, so it shows on top.
//
// The dialog element gets `ref={dialogRef}`, `tabIndex={-1}` and `onKeyDown={keyDown}`. It takes
// the focus when it opens, unless a field inside took it, so Escape reaches it from the start.
// Escape in a field leaves the field; Escape anywhere else in the dialog closes it. A picker or
// dropdown that handles Escape itself marks it with `preventDefault`; `focus()` hands the focus
// back to the dialog when such a part closes.

// not translated: a selector
const FIELDS = 'input, textarea, select, [contenteditable="true"]'

export function useCloseGuard(
  /** Unsaved changes; or a check of the dialog element when it is asked to close, for a dialog
   * whose drafts live in its parts (the notes dialog marks them `data-draft`). */
  dirty: boolean | ((dialog: HTMLElement) => boolean),
  close: () => void,
): {
  request: () => void
  keyDown: (e: KeyboardEvent<HTMLElement>) => void
  guard: ReactNode
  dialogRef: (el: HTMLElement | null) => void
  focus: () => void
} {
  const [asking, setAsking] = useState(false)
  const node = useRef<HTMLElement | null>(null)
  const dialogRef = useCallback((el: HTMLElement | null) => {
    node.current = el
    if (el && !el.contains(document.activeElement)) el.focus()
  }, [])
  const focus = useCallback(() => node.current?.focus(), [])
  const request = () => {
    const changed = typeof dirty === 'function' ? node.current !== null && dirty(node.current) : dirty
    if (changed) setAsking(true)
    else close()
  }
  const keyDown = (e: KeyboardEvent<HTMLElement>) => {
    // Keys stay in the dialog: the page behind may listen on the whole document.
    e.stopPropagation()
    if (e.key !== 'Escape' || e.defaultPrevented) return
    e.preventDefault()
    const target = e.target as HTMLElement
    if (target !== e.currentTarget && target.matches(FIELDS)) e.currentTarget.focus()
    else request()
  }
  const guard = asking ? (
    <LeaveDialog
      text={t`This dialog has changes that are not saved. Closing discards them.`}
      leaveLabel={t`Discard and close`}
      onStay={() => {
        setAsking(false)
        focus()
      }}
      onLeave={() => {
        setAsking(false)
        close()
      }}
    />
  ) : null
  return { request, keyDown, guard, dialogRef, focus }
}

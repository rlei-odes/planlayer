import { type KeyboardEvent, type ReactNode, useState } from 'react'
import LeaveDialog from './LeaveDialog'

// Closing a dialog with unsaved changes: every way out (×, Cancel, Escape, the backdrop) calls
// `request`, which closes at once when nothing changed and otherwise asks first, with the same
// dialog the app shows before leaving a page. Render `guard` after the dialog, so it shows on top.
//
// `keyDown` goes on the dialog element, which takes the focus (`tabIndex={-1}`, `autoFocus`), so
// Escape reaches it wherever the user clicked inside. Escape in a field leaves the field; Escape
// anywhere else in the dialog closes it. A picker or dropdown that handles Escape itself marks it
// with `preventDefault`.

const FIELDS = 'input, textarea, select, [contenteditable="true"]'

export function useCloseGuard(
  dirty: boolean,
  close: () => void,
): { request: () => void; keyDown: (e: KeyboardEvent<HTMLElement>) => void; guard: ReactNode } {
  const [asking, setAsking] = useState(false)
  const request = () => (dirty ? setAsking(true) : close())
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
      text="This dialog has changes that are not saved. Closing discards them."
      leaveLabel="Discard and close"
      onStay={() => setAsking(false)}
      onLeave={() => {
        setAsking(false)
        close()
      }}
    />
  ) : null
  return { request, keyDown, guard }
}

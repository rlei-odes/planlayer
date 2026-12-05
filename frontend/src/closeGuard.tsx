import { type ReactNode, useState } from 'react'
import LeaveDialog from './LeaveDialog'

// Closing a dialog with unsaved changes: every way out (×, Cancel, Escape, the backdrop) calls
// `request`, which closes at once when nothing changed and otherwise asks first, with the same
// dialog the app shows before leaving a page. Render `guard` after the dialog, so it shows on top.

export function useCloseGuard(dirty: boolean, close: () => void): { request: () => void; guard: ReactNode } {
  const [asking, setAsking] = useState(false)
  const request = () => (dirty ? setAsking(true) : close())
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
  return { request, guard }
}

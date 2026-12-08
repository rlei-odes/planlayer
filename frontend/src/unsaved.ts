import { useEffect } from 'react'

// Drafts not saved yet. A page with a draft registers it while it differs from what is saved; the
// browser then asks before the tab is closed or reloaded, and the app before it moves to another
// page, round or tab (`leave`). Sheets save every edit at once and register nothing.

const drafts = new Set<symbol>()

export function hasUnsaved(): boolean {
  return drafts.size > 0
}

// How the app asks before a draft is dropped (App's LeaveDialog), set by App.
let ask: ((action: () => void) => void) | null = null

export function setLeaveAsker(fn: ((action: () => void) => void) | null): void {
  ask = fn
}

/** Run `action`, which drops what is on the page (another page, round or tab, closing a panel),
 * after asking while there is a draft: one registered, or `dirty` as the caller knows it. */
export function leave(action: () => void, dirty: boolean = hasUnsaved()): void {
  if (dirty && ask) ask(action)
  else action()
}

/** Registers the calling component's draft while `dirty`. */
export function useUnsaved(dirty: boolean): void {
  useEffect(() => {
    if (!dirty) return
    const key = Symbol('draft')
    drafts.add(key)
    return () => {
      drafts.delete(key)
    }
  }, [dirty])
}

window.addEventListener('beforeunload', (e) => {
  if (drafts.size > 0) e.preventDefault()
})

import { useEffect } from 'react'

// Drafts not saved yet. A page with a draft registers it while it differs from what is saved; the
// browser then asks before the tab is closed or reloaded, and the app before it moves to another
// page or round (App's LeaveDialog). Sheets save every edit at once and register nothing.

const drafts = new Set<symbol>()

export function hasUnsaved(): boolean {
  return drafts.size > 0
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

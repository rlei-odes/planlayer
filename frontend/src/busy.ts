import { useCallback, useRef, useState } from 'react'

/** One action at a time: `lock` runs a task unless one is still running (a double click, a
 * second button; then it gives undefined), and `busy` says so for the buttons to show. */
export function useBusy() {
  const running = useRef(false)
  const [busy, setBusy] = useState(false)
  const lock = useCallback(async <T,>(task: () => Promise<T>): Promise<T | undefined> => {
    if (running.current) return undefined
    running.current = true
    setBusy(true)
    try {
      return await task()
    } finally {
      running.current = false
      setBusy(false)
    }
  }, [])
  return { busy, lock }
}

import { useEffect, useState } from 'react'

export type Latest = (<T>(request: Promise<T>) => Promise<T>) & { drop: () => void }

/** A gate for loads: only the newest call settles; an older one neither resolves nor rejects.
 * ``drop`` makes every call so far an older one. */
export function newestOnly(): Latest {
  let newest = 0
  const latest = <T>(request: Promise<T>): Promise<T> => {
    const mine = ++newest
    return new Promise<T>((resolve, reject) => {
      request.then(
        (value) => {
          if (mine === newest) resolve(value)
        },
        (error: unknown) => {
          if (mine === newest) reject(error)
        },
      )
    })
  }
  return Object.assign(latest, { drop: () => void newest++ })
}

/**
 * Only the newest of a page's loads lands. Switching cost center, round or dataset while a
 * slower answer for the previous one is on its way must not show that answer under the new
 * choice (pay of one cost center under another's name). Wrap each load with it; an answer that
 * comes after the page closed is dropped too.
 */
export function useLatest(): Latest {
  const [latest] = useState(newestOnly)
  useEffect(() => latest.drop, [latest])
  return latest
}

import { describe, expect, it } from 'vitest'
import { saveQueue } from './saveQueue'

type Sheet = { cost_center_code: string; version: number }

/** A save as the server does it: refused unless it starts from the stored version. */
function server() {
  const stored: Record<string, number> = { CC1: 1, CC2: 1 }
  return (current: Sheet): Promise<Sheet> =>
    new Promise((resolve, reject) =>
      setTimeout(() => {
        if (stored[current.cost_center_code] !== current.version) return reject(new Error('conflict'))
        stored[current.cost_center_code] += 1
        resolve({ ...current, version: stored[current.cost_center_code] })
      }, 5),
    )
}

describe('saveQueue', () => {
  it('chains saves on a cost center switched away from', async () => {
    const shown: Sheet[] = []
    const errors: unknown[] = []
    const q = saveQueue<Sheet>(
      (s) => shown.push(s),
      (e) => errors.push(e),
      () => {},
    )
    const save = server()
    const cc1 = { cost_center_code: 'CC1', version: 1 }
    q.seen(cc1)
    void q.run(cc1, (current) => save(current))
    void q.run(cc1, (current) => save(current))
    q.seen({ cost_center_code: 'CC2', version: 1 }) // the user moves on before the first returns
    await q.idle()
    expect(errors).toEqual([])
    expect(shown).toEqual([]) // nothing of CC1 drawn over CC2
  })

  it('draws the replies of the cost center shown, in order', async () => {
    const shown: number[] = []
    let pending = 0
    const q = saveQueue<Sheet>(
      (s) => shown.push(s.version),
      () => {},
      (d) => (pending += d),
    )
    const save = server()
    const cc1 = { cost_center_code: 'CC1', version: 1 }
    q.seen(cc1)
    void q.run(cc1, (current) => save(current))
    void q.run(cc1, (current) => save(current))
    expect(pending).toBe(2)
    await q.idle()
    expect(shown).toEqual([2, 3])
    expect(pending).toBe(0)
  })

  it('keeps the newest answer when an earlier one is seen late', async () => {
    const drawn: Sheet[] = []
    const errors: unknown[] = []
    const q = saveQueue<Sheet>(
      (s) => drawn.push(s),
      (e) => errors.push(e),
      () => {},
    )
    const save = server()
    const cc1 = { cost_center_code: 'CC1', version: 1 }
    q.seen(cc1)
    void q.run(cc1, (current) => save(current))
    await q.run(cc1, (current) => save(current))
    q.seen(drawn[0]) // the page's effect for the first answer, run only now
    await q.run(cc1, (current) => save(current)) // starts from version 3, not the late 2
    expect(errors).toEqual([])
  })
})

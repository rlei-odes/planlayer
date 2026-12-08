import { describe, expect, it } from 'vitest'
import { newestOnly } from './latest'

function later<T>(value: T, ms: number): Promise<T> {
  return new Promise((resolve) => setTimeout(() => resolve(value), ms))
}

describe('newestOnly', () => {
  it('lets only the newest answer land, however they arrive', async () => {
    const latest = newestOnly()
    const landed: string[] = []
    const slow = latest(later('CC A', 30)).then((v) => landed.push(v))
    const fast = latest(later('CC B', 5)).then((v) => landed.push(v))
    await fast
    await Promise.race([slow, later(null, 50)])
    expect(landed).toEqual(['CC B'])
  })

  it('drops an older failure too', async () => {
    const latest = newestOnly()
    let failed = false
    latest(Promise.reject(new Error('old'))).catch(() => (failed = true))
    await latest(Promise.resolve('new'))
    await later(null, 5)
    expect(failed).toBe(false)
  })
})

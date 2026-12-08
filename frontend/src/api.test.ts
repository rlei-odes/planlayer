import { describe, expect, it } from 'vitest'
import { detailOf } from './api'

const response = new Response(null, { status: 422, statusText: 'Unprocessable Entity' })

describe('detailOf', () => {
  it('names each refused field of a validation error', () => {
    const body = { detail: [{ loc: ['body', 'edits', 0, 'value'], msg: 'Input should be a valid string' }] }
    expect(detailOf(body, response)).toBe('edits.0.value: Input should be a valid string')
  })
  it('takes a message as it is, and the status without one', () => {
    expect(detailOf({ detail: 'the round is closed' }, response)).toBe('the round is closed')
    expect(detailOf({}, response)).toBe('422 Unprocessable Entity')
  })
})

import { afterEach, describe, expect, it } from 'vitest'
import type { Goal, GoalBoard } from './api'
import { numberFormat, setNumberFormat } from './amounts'
import { byCostCenter, keyResultIn, rolledUp, shownProgress, type KeyResultDraft } from './goals'

const initial = numberFormat()
afterEach(() => setNumberFormat(initial))

const draft = (patch: Partial<KeyResultDraft>): KeyResultDraft => ({
  key_result_id: null,
  kind: 'measured',
  name: 'Orders',
  unit: '',
  start: '0',
  target: '120',
  current: '',
  estimate: '',
  due_month: '',
  ...patch,
})

describe('key results as typed', () => {
  it('sends exact decimals in the user’s format', () => {
    setNumberFormat({ ...initial, separators: 'dot_comma' })
    expect(keyResultIn(draft({ start: '1.000', target: '2.500,5', current: '1.200', due_month: '2027-06-01' }))).toEqual({
      key_result_id: null,
      kind: 'measured',
      name: 'Orders',
      unit: null,
      start: '1000',
      target: '2500.5',
      current: '1200',
      due_month: '2027-06-01',
    })
  })

  it('names what is wrong', () => {
    expect(keyResultIn(draft({ name: ' ' }))).toBe('A key result needs a name.')
    expect(keyResultIn(draft({ target: '' }))).toBe('Orders: a target is needed.')
    expect(keyResultIn(draft({ current: 'abc' }))).toBe('Orders: not a number.')
  })

  it('takes an estimate in percent', () => {
    setNumberFormat({ ...initial, separators: 'dot_comma' })
    const estimated = draft({ kind: 'estimated', estimate: '62,5 %' })
    expect(keyResultIn(estimated)).toEqual({ key_result_id: null, kind: 'estimated', name: 'Orders', estimate: '62.5', due_month: null })
    expect(shownProgress(estimated)).toBeCloseTo(0.625)
    expect(keyResultIn(draft({ kind: 'estimated', estimate: '120' }))).toBe('Orders: progress is 0 to 100 %.')
    expect(shownProgress(draft({ kind: 'estimated' }))).toBeNull()
  })

  it('shows progress between 0 and 1, blank until measured', () => {
    expect(shownProgress(draft({ start: '40', current: '98' }))).toBeCloseTo(0.725)
    expect(shownProgress(draft({ current: '500' }))).toBe(1)
    expect(shownProgress(draft({ current: '0' }))).toBe(0)
    expect(shownProgress(draft({}))).toBeNull()
  })
})

describe('an entity goal’s money', () => {
  const goal = (goal_id: number, amount: string, patch: Partial<Goal> = {}) =>
    ({ goal_id, level: 'cost_center', amount, investments: [goal_id], contributions: [], ...patch }) as Goal
  const entity = goal(1, '100.00', { level: 'entity', investments: [] })
  const board = {
    goals: [
      entity,
      goal(2, '250.00', { contributions: [{ weight: 2, parent_goal_id: 1 }] }),
      goal(3, '40.00', { contributions: [{ weight: 1, initiative_id: 9 }] }),
    ],
  } as GoalBoard

  it('adds the goals contributing to it', () => {
    expect(rolledUp(board, entity)).toEqual({ amount: '350.00', beneath: 1, investments: 1 })
  })

  it('is a cost center goal’s own', () => {
    expect(rolledUp(board, board.goals[2])).toEqual({ amount: '40.00', beneath: 0, investments: 1 })
  })
})

describe('the board’s order', () => {
  it('sorts the cost centers’ goals by cost center, then as they were added', () => {
    const goal = (goal_id: number, cost_center_code: string) => ({ goal_id, cost_center_code }) as Goal
    const sorted = [goal(55, 'US1040'), goal(70, 'US1070'), goal(69, 'US1010'), goal(60, 'US1010')].sort(byCostCenter)
    expect(sorted.map((g) => [g.cost_center_code, g.goal_id])).toEqual([
      ['US1010', 60],
      ['US1010', 69],
      ['US1040', 55],
      ['US1070', 70],
    ])
  })
})

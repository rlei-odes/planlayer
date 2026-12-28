import { afterEach, describe, expect, it } from 'vitest'
import type { Goal, GoalBoard, GoalKeyResult } from './api'
import { numberFormat, setNumberFormat, type Separators } from './amounts'
import {
  EMPTY_FILTER,
  byCostCenter,
  draftOfKeyResult,
  keyResultIn,
  matchesFilter,
  newKeyResult,
  parentOf,
  percent,
  progressOrStatusChanged,
  progressTrend,
  rolledUp,
  serves,
  shownProgress,
  support,
  years,
  type KeyResultDraft,
} from './goals'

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
    expect(shownProgress(draft({ start: '10', target: '2', current: '4' }))).toBeCloseTo(0.75)
    expect(shownProgress(draft({ current: '500' }))).toBe(1)
    expect(shownProgress(draft({ current: '0' }))).toBe(0)
    expect(shownProgress(draft({ start: 'abc', current: '50' }))).toBeNull()
    expect(shownProgress(draft({ start: '10', target: '10', current: '10' }))).toBeNull()
    expect(shownProgress(draft({}))).toBeNull()
  })

  it('round-trips measured and estimated key results across all separator locales', () => {
    const locales: Separators[] = ['comma_dot', 'dot_comma', 'apostrophe_dot', 'space_comma']
    const stored: GoalKeyResult = {
      key_result_id: 7,
      kind: 'measured',
      name: 'Orders',
      unit: 'orders',
      start: '1000',
      target: '2500.5',
      current: '1234.25',
      due_month: '2027-06-01',
    }
    for (const separators of locales) {
      setNumberFormat({ ...initial, separators })
      const d = draftOfKeyResult(stored)
      expect(keyResultIn(d)).toEqual(stored)
    }
    expect(newKeyResult('estimated')).toMatchObject({ kind: 'estimated', start: '0', estimate: '' })
    expect(keyResultIn(draft({ kind: 'estimated', estimate: '-1' }))).toBe('Orders: progress is 0 to 100 %.')
    expect(keyResultIn(draft({ kind: 'estimated', estimate: '50%%' }))).toBe('Orders: not a number.')
    expect(percent(0.625)).toBe('63 %')
    expect(percent(null)).toBe('–')
  })
})

describe('contributions, initiative support and years', () => {
  const goal = (goal_id: number, patch: Partial<Goal> = {}) =>
    ({ goal_id, level: 'cost_center', amount: '0.00', investments: [], contributions: [], ...patch }) as Goal

  it('picks the highest-weighted parent entity goal, keeping the first on a tie', () => {
    expect(parentOf(goal(1, { contributions: [{ weight: 3, initiative_id: 10 }] }))).toBeNull()
    expect(
      parentOf(
        goal(2, {
          contributions: [
            { weight: 2, parent_goal_id: 11 },
            { weight: 3, parent_goal_id: 12 },
          ],
        }),
      ),
    ).toBe(12)
    expect(
      parentOf(
        goal(3, {
          contributions: [
            { weight: 2, parent_goal_id: 11 },
            { weight: 2, parent_goal_id: 12 },
          ],
        }),
      ),
    ).toBe(11)
  })

  it('traces direct and indirect initiative support without double-counting', () => {
    const entity = goal(1, { level: 'entity', amount: '100.00', contributions: [{ weight: 3, initiative_id: 5 }] })
    const directAndIndirect = goal(2, {
      amount: '250.00',
      contributions: [
        { weight: 2, parent_goal_id: 1 },
        { weight: 1, initiative_id: 5 },
      ],
    })
    const indirectOnly = goal(3, { amount: '50.00', contributions: [{ weight: 2, parent_goal_id: 1 }] })
    const unrelated = goal(4, { amount: '999.00', contributions: [{ weight: 3, parent_goal_id: 999 }] })
    const goals = [entity, directAndIndirect, indirectOnly, unrelated]
    const byId = new Map(goals.map((g) => [g.goal_id, g]))

    expect(serves(entity, 5, byId)).toBe(true)
    expect(serves(directAndIndirect, 5, byId)).toBe(true)
    expect(serves(indirectOnly, 5, byId)).toBe(true)
    expect(serves(unrelated, 5, byId)).toBe(false)
    expect(support({ goals } as GoalBoard, 5)).toEqual({
      weights: [1, 0, 1],
      amount: '400.00',
      goals: 3,
    })
  })

  it('formats initiative year ranges', () => {
    expect(years(2025, null)).toBe('from 2025')
    expect(years(2026, 2026)).toBe('2026')
    expect(years(2025, 2028)).toBe('2025–2028')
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

describe('board filters, check-in trend and auto check-in detection', () => {
  const goal = (patch: Partial<Goal>): Goal =>
    ({
      goal_id: 1,
      level: 'cost_center',
      kind: 'strategic',
      status: 'on_track',
      owner: { login: 'anna', name: 'Anna' },
      check_ins: [],
      ...patch,
    }) as Goal

  it('filters by owner, status and kind', () => {
    const a = goal({ owner: { login: 'anna', name: 'Anna' }, status: 'on_track', kind: 'strategic' })
    const b = goal({ owner: null, status: null, kind: 'operative' })
    expect(matchesFilter(a, EMPTY_FILTER)).toBe(true)
    expect(matchesFilter(a, { ...EMPTY_FILTER, owner: 'anna' })).toBe(true)
    expect(matchesFilter(a, { ...EMPTY_FILTER, owner: 'none' })).toBe(false)
    expect(matchesFilter(b, { ...EMPTY_FILTER, owner: 'none', status: 'none', kind: 'operative' })).toBe(true)
    expect(matchesFilter(a, { ...EMPTY_FILTER, status: 'at_risk' })).toBe(false)
  })

  it('computes progress trend in percentage points from the two latest scored check-ins', () => {
    const ci = (progress: string | null, at: string) => ({
      at,
      actor: null,
      status: 'on_track' as const,
      comment: null,
      progress,
      key_results: [],
    })
    expect(progressTrend(goal({ check_ins: [ci('0.50', '2027-03-01')] }))).toBeNull()
    expect(progressTrend(goal({ check_ins: [ci('0.62', '2027-04-01'), ci(null, '2027-03-15'), ci('0.50', '2027-03-01')] }))).toEqual({
      delta: 12,
      since: '2027-03-01',
    })
    expect(progressTrend(goal({ check_ins: [ci('0.40', '2027-04-01'), ci('0.55', '2027-03-01')] }))).toEqual({
      delta: -15,
      since: '2027-03-01',
    })
  })

  it('detects status or key-result value changes without triggering on typo fixes', () => {
    const base = { status: 'on_track' as const, key_results: [draft({ key_result_id: 1, current: '50' })] }
    expect(
      progressOrStatusChanged(base, { status: 'on_track', key_results: [draft({ key_result_id: 1, name: 'Fixed typo', current: '50' })] }),
    ).toBe(false)
    expect(progressOrStatusChanged(base, { status: 'at_risk', key_results: base.key_results })).toBe(true)
    expect(progressOrStatusChanged(base, { status: 'on_track', key_results: [draft({ key_result_id: 1, current: '60' })] })).toBe(true)
  })
})

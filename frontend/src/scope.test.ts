import { describe, expect, it } from 'vitest'
import { type AccountSet, type ScopeRow, belowNodes, covers, filterTree, listedState, setListed, setOf } from './scope'

// NW > DEP > (CC1, CC2); NW > CC3
function row(code: string, parent: string | null, is_group = false): ScopeRow {
  return {
    code,
    name: code,
    depth: 0,
    is_group,
    parent,
    planned: null,
    new: false,
    missing: false,
    prior_actuals: null,
    source_plan: null,
    work_centers: false,
  }
}
const rows = [row('NW', null, true), row('DEP', 'NW', true), row('CC1', 'DEP'), row('CC2', 'DEP'), row('CC3', 'NW')]

describe('account sets', () => {
  const sets: AccountSet[] = [{ name: 'Personnel', accounts: ['A'], assigned_to: ['DEP'] }]

  it('inherits a set from the nearest node above', () => {
    expect(setOf(sets, rows, 'CC1')).toEqual({ own: null, inherited: { set: 'Personnel', from: 'DEP' } })
    expect(setOf(sets, rows, 'DEP')).toEqual({ own: 'Personnel', inherited: null })
    expect(setOf(sets, rows, 'CC3')).toEqual({ own: null, inherited: null })
  })
})

describe('listed accounts and groups', () => {
  const below = belowNodes(rows)

  it('covers a member itself or through a group above', () => {
    expect(covers(['DEP'], rows, 'CC1')).toBe('group')
    expect(covers(['CC1'], rows, 'CC1')).toBe('own')
    expect(covers(['DEP'], rows, 'CC3')).toBeNull()
  })

  it('splits a group when one part is switched off, and merges it back', () => {
    const split = setListed(['DEP'], rows, 'CC1', false)
    expect(split).toEqual(['CC2'])
    expect(listedState(split, rows, below, 'DEP')).toBe('mixed')
    expect(setListed(split, rows, 'CC1', true)).toEqual(['DEP'])
    expect(setListed(['DEP'], rows, 'CC3', true)).toEqual(['NW'])
  })

  it('keeps the nodes above what a filter shows', () => {
    expect(filterTree(rows, (r) => r.code === 'CC2').map((r) => r.code)).toEqual(['NW', 'DEP', 'CC2'])
  })

  it('stops walking if a malformed tree has a cycle', () => {
    const cycle = [row('A', 'B', true), row('B', 'A', true), row('CC1', 'A')]
    expect(setOf([], cycle, 'CC1')).toEqual({ own: null, inherited: null })
    expect(covers(['X'], cycle, 'CC1')).toBeNull()
    expect(belowNodes(cycle).get('A')).toEqual(['CC1'])
    expect(setListed(['A'], cycle, 'CC1', false)).toEqual(['B'])
    expect(filterTree(cycle, (r) => r.code === 'CC1').map((r) => r.code)).toEqual(['A', 'B', 'CC1'])
  })
})

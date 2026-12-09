// Helpers for the setup page's Cost centers and Accounts tabs (ADR 0014).

import type * as S from './schema'

export type ScopeRow = S.ScopeRowOut
export type AccountSet = S.AccountSetIO

// Each member's parent, built once per tree: the switches ask it for every row and leaf, which
// a map built per question made cubic in the tree's size.
const parents = new WeakMap<ScopeRow[], Map<string, string | null>>()

function parentsOf(rows: ScopeRow[]): Map<string, string | null> {
  let found = parents.get(rows)
  if (!found) {
    found = new Map(rows.map((r) => [r.code, r.parent ?? null]))
    parents.set(rows, found)
  }
  return found
}

/** Nodes strictly above ``code``, stopping if a malformed tree loops back on itself. */
function* ancestors(parent: Map<string, string | null>, code: string): IterableIterator<string> {
  const seen = new Set([code])
  for (let node = parent.get(code) ?? null; node && !seen.has(node); node = parent.get(node) ?? null) {
    seen.add(node)
    yield node
  }
}

/** The set assigned to a member, and the one it inherits from the nearest node above. */
export function setOf(
  sets: AccountSet[],
  rows: ScopeRow[],
  code: string,
): { own: string | null; inherited: { set: string; from: string } | null } {
  const assigned = new Map<string, string>()
  for (const s of sets) for (const c of s.assigned_to ?? []) assigned.set(c, s.name)
  const parent = parentsOf(rows)
  let inherited: { set: string; from: string } | null = null
  for (const node of ancestors(parent, code)) {
    const set = assigned.get(node)
    if (set) {
      inherited = { set, from: node }
      break
    }
  }
  return { own: assigned.get(code) ?? null, inherited }
}

/** Assign ``code`` to the set named ``name``, or to none. */
export function assign(sets: AccountSet[], code: string, name: string | null): AccountSet[] {
  return sets.map((s) => {
    const rest = (s.assigned_to ?? []).filter((c) => c !== code)
    return { ...s, assigned_to: s.name === name ? [...rest, code].sort() : rest }
  })
}

/** Whether a list of accounts and groups holds the account itself, or a group above it. */
export function covers(listed: string[], rows: ScopeRow[], code: string): 'own' | 'group' | null {
  if (listed.includes(code)) return 'own'
  return nearest(rows, code, (node) => listed.includes(node)) ? 'group' : null
}

/** The nearest node above ``code`` that ``hit`` accepts. */
export function nearest(rows: ScopeRow[], code: string, hit: (node: string) => boolean): string | null {
  const parent = parentsOf(rows)
  for (const node of ancestors(parent, code)) if (hit(node)) return node
  return null
}

/** Rows whose own text matches, with every node above them, keeping tree order. */
export function filterTree(rows: ScopeRow[], keep: (r: ScopeRow) => boolean): ScopeRow[] {
  const parent = parentsOf(rows)
  const shown = new Set<string>()
  for (const r of rows) {
    if (!keep(r)) continue
    for (let c: string | null = r.code; c && !shown.has(c); c = parent.get(c) ?? null) shown.add(c)
  }
  return rows.filter((r) => shown.has(r.code))
}

/** The cost centers below each node, whatever a filter shows. */
export function belowNodes(rows: ScopeRow[]): Map<string, string[]> {
  const parent = parentsOf(rows)
  const below = new Map<string, string[]>()
  for (const leaf of rows)
    if (!leaf.is_group)
      for (const node of ancestors(parent, leaf.code))
        below.set(node, [...(below.get(node) ?? []), leaf.code])
  return below
}

/** The cost centers a setup draft plans: its list, else those planned when it was loaded. */
export function plannedOf(draft: { planned_cost_centers?: string[] | null }, rows: ScopeRow[]): Set<string> {
  return new Set(draft.planned_cost_centers ?? rows.filter((r) => r.planned).map((r) => r.code))
}

/** The children of each node, in tree order. */
function childrenOf(rows: ScopeRow[]): Map<string, string[]> {
  const children = new Map<string, string[]>()
  for (const r of rows) if (r.parent) children.set(r.parent, [...(children.get(r.parent) ?? []), r.code])
  return children
}

/** A list of accounts and groups (a module's groups, an account set) with ``code`` switched on or
 * off, as a node's switch does on the Cost centers tab: on covers everything below; off under a
 * group that is on replaces the group by the parts that stay on. Groups whose children are all
 * listed become the group again, so an account synced under it later is covered too. */
export function setListed(listed: string[], rows: ScopeRow[], code: string, on: boolean): string[] {
  const parent = parentsOf(rows)
  const children = childrenOf(rows)
  const under = (c: string, node: string) => {
    for (const p of ancestors(parent, c)) if (p === node) return true
    return false
  }
  // Nothing below the code keeps a listing of its own: the code decides for all of it.
  let next = listed.filter((c) => c !== code && !under(c, code))
  if (on) {
    if (!nearest(rows, code, (node) => next.includes(node))) next.push(code)
  } else {
    const group = nearest(rows, code, (node) => next.includes(node))
    if (group) {
      // Split the group along the path down to the code: every other branch stays on.
      next = next.filter((c) => c !== group)
      const path: string[] = [code]
      for (const c of ancestors(parent, code)) {
        if (c === group) break
        path.push(c)
      }
      for (const c of path) next.push(...(children.get(parent.get(c) ?? '') ?? []).filter((s) => s !== c))
    }
  }
  // Merge children back into their group, from the deepest node up.
  for (let changed = true; changed; ) {
    changed = false
    for (const [node, kids] of children) {
      if (kids.length > 0 && kids.every((k) => next.includes(k))) {
        next = [...next.filter((c) => !kids.includes(c)), node]
        changed = true
      }
    }
  }
  return [...new Set(next)].sort()
}

/** A row's switch in a list of accounts and groups: on, off, or mixed for a node only partly
 * covered. */
export function listedState(listed: string[], rows: ScopeRow[], below: Map<string, string[]>, code: string): 'on' | 'off' | 'mixed' {
  if (covers(listed, rows, code)) return 'on'
  const leaves = below.get(code) ?? []
  return leaves.some((leaf) => covers(listed, rows, leaf)) ? 'mixed' : 'off'
}

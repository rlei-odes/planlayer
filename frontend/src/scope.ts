// Helpers for the setup page's Cost centers and Accounts tabs (ADR 0014).

import type * as S from './schema'

export type ScopeRow = S.ScopeRowOut
export type AccountSet = S.AccountSetIO

/** The set assigned to a member, and the one it inherits from the nearest node above. */
export function setOf(
  sets: AccountSet[],
  rows: ScopeRow[],
  code: string,
): { own: string | null; inherited: { set: string; from: string } | null } {
  const assigned = new Map<string, string>()
  for (const s of sets) for (const c of s.assigned_to ?? []) assigned.set(c, s.name)
  const parent = new Map(rows.map((r) => [r.code, r.parent]))
  let inherited: { set: string; from: string } | null = null
  for (let node = parent.get(code) ?? null; node; node = parent.get(node) ?? null) {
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

/** Whether a set holds the account itself, or covers it through a group above it. */
export function inSet(set: AccountSet, rows: ScopeRow[], code: string): 'own' | 'group' | null {
  return covers(set.accounts, rows, code)
}

/** Whether a list of accounts and groups holds the account itself, or a group above it. */
export function covers(listed: string[], rows: ScopeRow[], code: string): 'own' | 'group' | null {
  if (listed.includes(code)) return 'own'
  return nearest(rows, code, (node) => listed.includes(node)) ? 'group' : null
}

/** The nearest node above ``code`` that ``hit`` accepts. */
export function nearest(rows: ScopeRow[], code: string, hit: (node: string) => boolean): string | null {
  const parent = new Map(rows.map((r) => [r.code, r.parent]))
  for (let node = parent.get(code) ?? null; node; node = parent.get(node) ?? null) if (hit(node)) return node
  return null
}

/** Rows whose own text matches, with every node above them, keeping tree order. */
export function filterTree(rows: ScopeRow[], keep: (r: ScopeRow) => boolean): ScopeRow[] {
  const parent = new Map(rows.map((r) => [r.code, r.parent]))
  const shown = new Set<string>()
  for (const r of rows) {
    if (!keep(r)) continue
    for (let c: string | null = r.code; c && !shown.has(c); c = parent.get(c) ?? null) shown.add(c)
  }
  return rows.filter((r) => shown.has(r.code))
}

/** The cost centers below each node, whatever a filter shows. */
export function belowNodes(rows: ScopeRow[]): Map<string, string[]> {
  const parent = new Map(rows.map((r) => [r.code, r.parent]))
  const below = new Map<string, string[]>()
  for (const leaf of rows)
    if (!leaf.is_group)
      for (let node = parent.get(leaf.code) ?? null; node; node = parent.get(node) ?? null)
        below.set(node, [...(below.get(node) ?? []), leaf.code])
  return below
}

/** The cost centers a setup draft plans: its list, else those planned when it was loaded. */
export function plannedOf(draft: { planned_cost_centers?: string[] | null }, rows: ScopeRow[]): Set<string> {
  return new Set(draft.planned_cost_centers ?? rows.filter((r) => r.planned).map((r) => r.code))
}

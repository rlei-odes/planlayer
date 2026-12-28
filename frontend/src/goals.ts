import { t } from '@lingui/core/macro'
import type { Goal, GoalBoard, GoalKeyResult, GoalStatus } from './api'
import { formatNumber, number, parseNumber, sum, type Amount } from './amounts'

// What the goals board and its dialogs share (ADR 0042): labels, and how goals hang together.

export const STATUS: Record<GoalStatus, string> = {
  on_track: t`On track`,
  at_risk: t`At risk`,
  off_track: t`Off track`,
  achieved: t`Achieved`,
  missed: t`Missed`,
  dropped: t`Dropped`,
}
export const STATUSES = Object.keys(STATUS) as GoalStatus[]

/** How much a goal contributes, by weight. */
export const WEIGHT: Record<number, string> = { 1: t`Low`, 2: t`Medium`, 3: t`High` }

/** The entity goal a cost center's goal hangs under on the board: the one it contributes to
 * most, the first of them on a tie. */
export function parentOf(g: Goal): number | null {
  const parents = g.contributions.filter((c) => c.parent_goal_id != null)
  if (!parents.length) return null
  return parents.reduce((best, c) => (c.weight > best.weight ? c : best)).parent_goal_id ?? null
}

/** Cost centers' goals in board order: by cost center code, then as they were added. */
export function byCostCenter(a: Goal, b: Goal): number {
  return (a.cost_center_code ?? '').localeCompare(b.cost_center_code ?? '', 'en', { numeric: true }) || a.goal_id - b.goal_id
}

/** Whether the goal serves the initiative: directly, or through an entity goal that does. */
export function serves(g: Goal, initiativeId: number, byId: Map<number, Goal>): boolean {
  return g.contributions.some(
    (c) =>
      c.initiative_id === initiativeId ||
      (c.parent_goal_id != null && !!byId.get(c.parent_goal_id)?.contributions.some((p) => p.initiative_id === initiativeId)),
  )
}

/** An initiative's support: the goals contributing to it directly, by weight, and the
 * investments of every goal serving it, directly or through an entity goal, each counted once.
 * A goal serving two initiatives counts for both. */
export function support(board: GoalBoard, initiativeId: number): { weights: [number, number, number]; amount: Amount; goals: number } {
  const weights: [number, number, number] = [0, 0, 0]
  const byId = new Map(board.goals.map((g) => [g.goal_id, g]))
  const amounts: Amount[] = []
  for (const g of board.goals) {
    const c = g.contributions.find((x) => x.initiative_id === initiativeId)
    if (c) weights[c.weight - 1]++
    if (!serves(g, initiativeId, byId)) continue
    amounts.push(g.amount)
  }
  return { weights, amount: sum(amounts), goals: amounts.length }
}

/** An entity goal's money: its own investments and those of the goals contributing to it. */
export function rolledUp(board: GoalBoard, g: Goal): { amount: Amount; beneath: number; investments: number } {
  const below = g.level === 'entity' ? board.goals.filter((x) => x.contributions.some((c) => c.parent_goal_id === g.goal_id)) : []
  return {
    amount: sum([g.amount, ...below.map((x) => x.amount)]),
    beneath: below.length,
    investments: [g, ...below].reduce((n, x) => n + x.investments.length, 0),
  }
}

/** The years an initiative runs, as shown. */
export function years(first: number, last: number | null): string {
  return last == null ? `from ${first}` : first === last ? `${first}` : `${first}–${last}`
}

// --- Key results: typed in the user's number format, sent as exact decimals ---

export type KeyResultKind = NonNullable<GoalKeyResult['kind']>

export type KeyResultDraft = {
  key_result_id: number | null
  kind: KeyResultKind
  name: string
  unit: string
  start: string
  target: string
  current: string
  estimate: string // estimated: progress in percent as typed
  due_month: string // the month's first day, ISO, or empty
}

export function draftOfKeyResult(k: GoalKeyResult): KeyResultDraft {
  return {
    key_result_id: k.key_result_id ?? null,
    kind: k.kind ?? 'measured',
    name: k.name,
    unit: k.unit ?? '',
    start: formatNumber(k.start ?? '0'),
    target: formatNumber(k.target ?? null),
    current: formatNumber(k.current ?? null),
    estimate: formatNumber(k.estimate ?? null),
    due_month: k.due_month ?? '',
  }
}

export function newKeyResult(kind: KeyResultKind): KeyResultDraft {
  return { key_result_id: null, kind, name: '', unit: '', start: '0', target: '', current: '', estimate: '', due_month: '' }
}

/** The key result as the API takes it, or what is wrong with it. */
export function keyResultIn(d: KeyResultDraft): GoalKeyResult | string {
  const name = d.name.trim() || t`A key result`
  if (!d.name.trim()) return t`A key result needs a name.`
  const due_month = d.due_month || null
  if (d.kind === 'estimated') {
    const estimate = parseNumber(d.estimate.replace('%', ''))
    if (estimate === undefined) return t`${name}: not a number.`
    if (estimate !== null && (Number(estimate) < 0 || Number(estimate) > 100)) return t`${name}: progress is 0 to 100 %.`
    return { key_result_id: d.key_result_id, kind: 'estimated', name: d.name.trim(), estimate, due_month }
  }
  const start = parseNumber(d.start)
  const target = parseNumber(d.target)
  const current = parseNumber(d.current)
  if (start === undefined || target === undefined || current === undefined) return t`${name}: not a number.`
  if (target === null) return t`${name}: a target is needed.`
  return {
    key_result_id: d.key_result_id,
    kind: 'measured',
    name: d.name.trim(),
    unit: d.unit.trim() || null,
    start: start ?? '0',
    target,
    current,
    due_month,
  }
}

/** How far it has come, 0 to 1, from the typed values or the typed estimate; null until measured
 * or estimated. Display only. */
export function shownProgress(d: KeyResultDraft): number | null {
  if (d.kind === 'estimated') {
    const estimate = parseNumber(d.estimate.replace('%', ''))
    return estimate == null ? null : Math.min(1, Math.max(0, Number(estimate) / 100))
  }
  const rawStart = parseNumber(d.start)
  if (rawStart === undefined) return null
  const [start, target, current] = [rawStart ?? '0', parseNumber(d.target), parseNumber(d.current)]
  if (!start || !target || !current || Number(target) === Number(start)) return null
  return Math.min(1, Math.max(0, (Number(current) - Number(start)) / (Number(target) - Number(start))))
}

export const percent = (share: number | null) => (share === null ? '–' : `${number(share * 100)} %`)

export type GoalFilter = {
  owner: string // '' = all, 'none' = unassigned, else login
  status: GoalStatus | '' | 'none' // '' = all, 'none' = no status
  kind: 'all' | 'strategic' | 'operative'
}

export const EMPTY_FILTER: GoalFilter = { owner: '', status: '', kind: 'all' }

export function matchesFilter(g: Goal, f: GoalFilter): boolean {
  if (f.kind !== 'all' && g.kind !== f.kind) return false
  if (f.owner === 'none') {
    if (g.owner !== null) return false
  } else if (f.owner && g.owner?.login !== f.owner) {
    return false
  }
  if (f.status === 'none') {
    if (g.status !== null) return false
  } else if (f.status && g.status !== f.status) {
    return false
  }
  return true
}

/** Progress change in percentage points between the two most recent check-ins with progress. */
export function progressTrend(g: Goal): { delta: number; since: string } | null {
  const scored = g.check_ins.filter((c) => c.progress !== null)
  if (scored.length < 2) return null
  const delta = Math.round((Number(scored[0].progress) - Number(scored[1].progress)) * 100)
  return { delta, since: scored[1].at }
}

/** Whether status or any key result's current value / estimate changed (used to pre-tick
 * "Record as check-in" on save, while leaving name/target/typo edits unchecked). */
export function progressOrStatusChanged(
  before: { status: GoalStatus | ''; key_results: KeyResultDraft[] },
  after: { status: GoalStatus | ''; key_results: KeyResultDraft[] },
): boolean {
  if (before.status !== after.status) return true
  const prev = new Map(before.key_results.filter((k) => k.key_result_id != null).map((k) => [k.key_result_id!, k]))
  for (const k of after.key_results) {
    if (k.key_result_id == null) {
      if (k.current.trim() !== '' || k.estimate.trim() !== '') return true
      continue
    }
    const old = prev.get(k.key_result_id)
    if (!old) continue
    if (k.current.trim() !== old.current.trim() || k.estimate.trim() !== old.estimate.trim()) return true
  }
  return false
}

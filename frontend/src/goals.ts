import type { Goal, GoalBoard, GoalKeyResult, GoalStatus } from './api'
import { formatNumber, number, parseNumber, sum, type Amount } from './amounts'

// What the goals board and its dialogs share (ADR 0042): labels, and how goals hang together.

export const STATUS: Record<GoalStatus, string> = {
  on_track: 'On track',
  at_risk: 'At risk',
  off_track: 'Off track',
  achieved: 'Achieved',
  missed: 'Missed',
  dropped: 'Dropped',
}
export const STATUSES = Object.keys(STATUS) as GoalStatus[]

/** How much a goal contributes, by weight. */
export const WEIGHT: Record<number, string> = { 1: 'Low', 2: 'Medium', 3: 'High' }

/** The entity goal a cost center's goal hangs under on the board: the one it contributes to
 * most, the first of them on a tie. */
export function parentOf(g: Goal): number | null {
  const parents = g.contributions.filter((c) => c.parent_goal_id != null)
  if (!parents.length) return null
  return parents.reduce((best, c) => (c.weight > best.weight ? c : best)).parent_goal_id ?? null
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

export type KeyResultDraft = {
  key_result_id: number | null
  name: string
  unit: string
  start: string
  target: string
  current: string
  due_month: string // YYYY-MM, or empty
}

export function draftOfKeyResult(k: GoalKeyResult): KeyResultDraft {
  return {
    key_result_id: k.key_result_id ?? null,
    name: k.name,
    unit: k.unit ?? '',
    start: formatNumber(k.start ?? '0'),
    target: formatNumber(k.target),
    current: formatNumber(k.current ?? null),
    due_month: k.due_month ? k.due_month.slice(0, 7) : '',
  }
}

/** The key result as the API takes it, or what is wrong with it. */
export function keyResultIn(d: KeyResultDraft): GoalKeyResult | string {
  const name = d.name.trim() || 'A key result'
  const start = parseNumber(d.start)
  const target = parseNumber(d.target)
  const current = parseNumber(d.current)
  if (!d.name.trim()) return 'A key result needs a name.'
  if (start === undefined || target === undefined || current === undefined) return `${name}: not a number.`
  if (target === null) return `${name}: a target is needed.`
  return {
    key_result_id: d.key_result_id,
    name: d.name.trim(),
    unit: d.unit.trim() || null,
    start: start ?? '0',
    target,
    current,
    due_month: d.due_month ? `${d.due_month}-01` : null,
  }
}

/** How far the typed values have come, 0 to 1; null until measured. Display only. */
export function shownProgress(d: KeyResultDraft): number | null {
  const [start, target, current] = [parseNumber(d.start) ?? '0', parseNumber(d.target), parseNumber(d.current)]
  if (!start || !target || !current || Number(target) === Number(start)) return null
  return Math.min(1, Math.max(0, (Number(current) - Number(start)) / (Number(target) - Number(start))))
}

export const percent = (share: number | null) => (share === null ? '–' : `${number(share * 100)} %`)

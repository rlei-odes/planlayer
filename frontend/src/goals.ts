import type { Goal, GoalBoard, GoalStatus } from './api'
import { sum, type Amount } from './amounts'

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

/** The years an initiative runs, as shown. */
export function years(first: number, last: number | null): string {
  return last == null ? `from ${first}` : first === last ? `${first}` : `${first}–${last}`
}

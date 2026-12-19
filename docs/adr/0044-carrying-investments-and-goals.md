# 0044: Carrying investments and goals into a new round

- **Status:** Accepted
- **Amends:** [0014](0014-preparing-a-round.md) (what a new round carries), [0028](0028-capex-planning.md) (investments stayed with their round), [0042](0042-goals-and-initiatives.md) (*Copy goals*)
- **Date:** 2026-12-19

## Context

Investments belong to a round (ADR 0028), goals to a fiscal year (ADR 0042). A new round started with no investments, and a new fiscal year with no goals:

- A **forecast** or another budget iteration of the same year showed every goal without money, unless the planners typed their investments again. Forecasts are usually done on a smaller scope: investments are not re-examined there.
- A **budget for the next year** lost what was still underway: a project paid partly next year, an investment not started, a goal not reached. Only the people responsible know whether each is done, obsolete, or goes on, and they are many: a controller can't decide for them.

## Decision

### A round of the same fiscal year takes its source's investments

A new round set up like an earlier round **of the same fiscal year**, with capex planning on (it comes with the setup, ADR 0014), copies the source round's investments and large projects:

- **All but the declined ones**, on the cost centers the new round plans. A declined large project stays behind with its lines.
- **As they stand:** type, priority, start month, amount, cash out, and their confirmation (status, by whom, when).
- **With their notes:** each thread and its notes, mentions and task are copied to the new investment, keeping the round they were last written in, so they show as notes do (ADR 0017): open ones in later rounds, resolved ones in their own.
- **With their goal:** the fiscal year and its goals are the same, so each copy serves the goal its original served.

Turning capex off in the setup leaves the investments behind. The round keeps how many investments it copied with what it carried.

### A new fiscal year takes over what is still open, decided by those responsible

When the new round is **of the next fiscal year** and its source round planned investments, nothing is copied when the round is created. Instead, what is still open of the previous year is **taken over** item by item, by the people in charge of it:

**Investments.** Every investment and large project of the source round that wasn't declined shows on the new round's *Investments* page as *taken over from* the source round. Those who plan its cost center (and controllers) settle each one:

| Decision | Meaning | In the new round |
|---|---|---|
| *Realized* | done in the old year | nothing |
| *Obsolete* | won't happen | nothing |
| *Keep* | goes on | a new investment of its own |

- A kept investment is **open** again: a new year's budget confirms afresh.
- Its **amount is what is left for the new year**: with a cash-out schedule, the part scheduled after the old year; without one, its whole amount. A large project is kept with each of its lines by the same rule; a line with nothing left stays behind. Its new cash out is the planner's to schedule.
- Its start month is kept if it falls in the new year, else left blank.
- It serves the **new year's copy of its goal**, once that goal is kept (below), whichever is settled first.

**Goals.** Every goal of the previous fiscal year that is not *achieved*, *missed* or *dropped* shows on the new year's *Goals* page as *taken over from* the previous year. Whoever may change the goal (its cost center's planners or its entity's approvers, controllers, its owner) settles it:

| Decision | In the new year |
|---|---|
| *Keep* | a goal of its own, as it stood: title, description, owner, kind, status, key results with their values, contributions |
| *Discard* | nothing |

- **Contributions** to initiatives that still run in the new year and aren't closed are kept; others are dropped. A contribution to an entity goal follows that goal's copy: kept when the entity goal is kept, whichever is settled first.
- Check-ins stay with the old goal; the copy starts its own.
- Initiatives span years and are not taken over; they are changed or closed as they are.

**Nothing is copied without a decision.** An item nobody settled is in no total, no overview and no export of the new round: it isn't one of its investments or goals. Controllers see on *Home* how many items of an open round are still to settle, and may settle any of them.

### Recorded and enforced by the database

- `capex_carry` keeps each decision on a taken-over investment: the new round, the old investment, *realized*, *obsolete* or *kept*, the new investment, who and when. One decision per round and investment.
- `goal_carry` keeps each decision on a taken-over goal: the old goal, *kept* or *discarded*, the new goal, who and when. One decision per goal: the next fiscal year is the only one that takes it over.
- Both are protected by row-level security as their old item is (who reads it reads the decision; who writes it decides) and logged. A trigger refuses a decision on an investment that isn't open to take over: of another fiscal year than the one before, declined, a project's line, or for a round no longer open.

## Reasons

- **Copy in the same year, settle in the next.** A forecast continues the budget's year: its investments are the same commitments and nobody re-examines them there. A new year is where each is either finished, dropped or continued, and only its planner knows which.
- **Decided by those responsible.** Planners know their projects and teams know their goals; a controller-wide copy would carry over what should end and hide what nobody looked at. The controller keeps the overview and can settle anything left.
- **Nothing counts until decided.** A budget sums what someone committed to. Counting unsettled items would put last year's plans into this year's totals by default.
- **What is left, not the whole.** A multi-year project's paid part belongs to the old year; its rest is what the new year funds.
- **Goals follow their copies.** A kept investment and a kept goal find each other through the decisions, in either order, so nobody has to link them again.

## Consequences

- New: `capex_carry` and `goal_carry`, protected with an audit trigger; the investments and goals pages list what is taken over with the decisions; Home counts what is still open to settle for controllers.
- A round of the same year with capex on starts with its source's investments; deleting them is the planners' or controller's work as before.
- The carry record of a round (ADR 0014) counts the investments copied.

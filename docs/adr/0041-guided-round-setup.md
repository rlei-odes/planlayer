# 0041: The guided round setup

- **Status:** Accepted
- **Amends:** [0014](0014-preparing-a-round.md) (the setup page's tabs)
- **Date:** 2026-11-29

## Context

A round's setup covers the round itself, the cost centers it plans, and each module's settings:
cost center planning (entry forms, comparison columns, accounts, account sets), capacity,
workforce, personnel costs and capex. On one page with three tabs, module settings sat between
cost center options, and a module's switches were spread over several tables (capacity in the
cost center table, account sets in both). Sales planning and later modules add more of the same.

Most of a round is carried over from the previous one; the controller changes a few settings and
needs to see what differs. An open round's save may clear plan values and asks first (ADR 0014),
so the setup must stay one draft saved at once.

## Decision

### Steps, round-wide first, then per module

The setup page lists its steps on the left; the selected step fills the right.

| Step | Holds |
|---|---|
| Round | periods, deadline, a forecast's actuals through, how the round was created |
| Cost centers | which cost centers the round plans, in every module |
| Modules | one card per module: on or off, what the draft sets up, what the previous round had |
| Cost center planning | sub-tabs *Forms & columns* (entry forms, comparisons, profiles, with the planner preview), *Accounts*, *Account sets* |
| Workforce | the mode, personnel costs, hours per FTE, with a workforce preview |
| Capacity | productive cost centers, by work centers and by workforce |
| Capex | the project threshold and the cash-out schedule |
| Review & save | unsaved changes, every step's state and what to check there, the differences from the previous round |

- Workforce comes before Capacity: capacity from the workforce needs positions and the hours per
  FTE, set in Workforce. While they are missing, Capacity says so and links to Workforce.
- A round in setup shows the controller what to check before it opens: its setup; in a round
  planning positions, the people in HR's staff list that aren't positions yet, with *Add staff
  from HR* (a round keeps its own positions, so a sync of the staff list creates none); forwarding
  where the round forwards; and responsibilities, with the cost centers nobody plans. The card sits on
  Home, on Responsibilities and under *Review & save* once the setup is saved, and opens the round
  from there; the Status page keeps its own button for closing and reopening.
- Capacity switched on in a round without productive cost centers starts with the planned cost
  centers that own a work center in the master data: they are the ones that can plan hours by
  work center.

- Cost center planning is always on. The other modules have a switch on their card and on their
  step's head; a step of a module that is off stays in the list, dimmed. *Next* skips it.
- A new module adds a card and a step. Its settings, preview and review rows follow the same
  pattern.

### One draft, one save

- Every step edits the same draft. The save bar saves it from any step, and *Review & save* saves
  it too, with the same check: in an open round the save first says what it would clear.
- Turning a module off empties its settings in the draft; saving it removes what the round has in
  that module, or is refused in an open round where it has values (ADR 0020, 0028).

### Status by summary and warnings

- Each step shows a one-line summary (e.g. *Monthly · 2 columns*) and a dot: changed and not
  saved, or something to check (a seasonal exception without a profile, actuals columns without
  mapped actuals, capacity on with no productive cost center, workforce capacity without hours
  per FTE).
- Steps are not ticked off.

### The previous round beside the draft

- The reference is the round the setup was created from, else the latest earlier round of the
  same kind (a forecast without one: its year's budget).
- A setting that differs from it shows the reference's value as a tag beside it, e.g.
  *Budget 2027: Monthly*; a module's step head shows only whether the reference planned it.
  *Review & save* lists every difference. Dates that belong to the year (deadline, actuals
  through) are not compared.

### Previews

- Cost center planning and workforce have previews built from the draft, display only, with
  example values. Other steps show their settings without one.
- The workforce preview follows the workforce sheet: FTE and headcount blocks by staff type and
  category, month-end levels, the round's comparison columns, positions rolled up with a sample
  of positions, and notes for personnel costs and capacity from the workforce.
- Below about 1,600 px of screen, the step list shows only numbers and dots, so a preview fits
  beside its settings.

## Reasons

- **Round-wide, then per module:** the cost centers a round plans apply to every module, so they
  come before the modules; each module's settings in one place make a module easy to switch off
  and easy to add.
- **One save:** separate saves per step would bypass the open round's confirmation of what a
  save clears.
- **Summaries, not ticks:** a carried-over round is mostly set up already; ticking steps off would
  be busywork, and ticks would have to be stored.
- **Differences, not a side-by-side copy:** the controller looks for what changed; equal settings
  are noise.

## Consequences

- The setup page's *Cost centers* tab keeps only *Planned*; account set assignment moves to Cost
  center planning's *Account sets*, capacity to its own step.
- The planner preview leaves out accounts outside the module's account groups, as the sheet does
  (ADR 0038).
- No API change: the reference round's setup is read with the existing setup endpoint.

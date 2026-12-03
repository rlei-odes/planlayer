# 0042: Goals and strategic initiatives

- **Status:** Proposed
- **Closes:** D-34
- **Date:** 2026-12-03

## Context

Planlayer plans numbers: accounts × months per cost center, investments, positions. What the numbers are *for* lives outside it, in slides and strategy documents, so nobody can see which part of a budget serves which goal, or which goal has no money behind it.

Companies state direction on two levels:

- **Strategic initiatives:** a handful of company-wide bets that span several years, e.g. *Enter the US market*, *Service business to 30 % of revenue*, *Halve scrap in welding*. Set by management.
- **Goals:** what a team commits to for one year, e.g. *Second service crew in Texas operational by Q3*, *Scrap rate in welding below 2 %*. Set by a cost center's owner, or by a manager for a department or division.

The planning side must connect to both. An investment, a new position or a sheet line serves a goal, and so serves an initiative. Goal-tracking tools model the hierarchy (pillar → objective → key result → initiative) but know no money. Planning tools know the money, and their strategy layer is usually built per customer as an extra dimension that impacts are allocated along. Planlayer sits between the two: goals and initiatives are records of their own, and plan objects point at them.

Builds on: rounds per fiscal year (ADR 0007), approval per cost center (ADR 0008), rights through `cost_center_access` and approvers on nodes (ADR 0009), notes on lines and investments (ADR 0017), positions (ADR 0020), pay sealed in the app (ADR 0029), investments (ADR 0028), publishing (ADR 0011).

## Decision

### Switch

**Goals** is an installation setting on the Settings page (admin), off by default. Turned off, the pages and the goal fields on other pages are hidden; data stays.

### Strategic initiatives

- An **initiative** is installation-wide. It has a code, a name, a description, an owner (a user), a first fiscal year and an optional last fiscal year, and is active or closed.
- Initiatives form a **flat list**. Controllers add, change and close them; everyone logged in reads them.
- An initiative with goals can't be deleted; closed, no new goal aligns to it.

### Goals

- A **goal** belongs to **one fiscal year** and to **one planning unit**: a cost center, or a node of the cost center hierarchy (a department, a division, the company).
- Fields:

  | Field | Notes |
  |---|---|
  | Title | required |
  | Description | free text |
  | Owner | a user; defaults to the cost center's owner, or the node's approver |
  | Aligns to | optional, one: an initiative, or a goal of the same fiscal year on a node above the unit |
  | Key results | optional, any number, in order |
  | Status | *on track*, *at risk*, *off track*; at the end *achieved*, *missed* or *dropped* |

- A goal aligned to a goal above serves that goal's initiative too. Alignment never points down or across fiscal years; the database refuses a cycle.
- A **key result** measures a goal: a name, a unit (text), a start value, a target value, a current value and a due month. Values are `numeric`; blank is not zero. The goal's writers and owner type the current value.
- **Progress** of a key result is (current − start) / (target − start), held between 0 and 100 %, computed on read; blank without a current value. A goal's progress is the mean of its key results' progress, blank without key results.
- A goal **takes notes** as an investment does (ADR 0017): threads, mentions, tasks. A note written with a status change records the status it set. This is the check-in.
- **Next year:** *Copy goals* takes the goals of the previous fiscal year that are not achieved or dropped into the new year, with their alignment, for a unit or for every unit at once (controllers). Initiatives need no copying, as they span years.

### Plan objects serve goals

A plan object serves **at most one goal**, chosen from the goals of its fiscal year on its cost center or a node above it. The whole object counts towards the goal.

| Object | What counts | Linked by |
|---|---|---|
| Investment or large project (ADR 0028) | its amount; a project's lines take its goal | a *Goal* column on the investments list |
| Position (ADR 0020) | the position, as FTE and headcount | a *Goal* field on the position |
| Sheet line, cost center × leaf account (ADR 0017) | the line's plan values in each round of the fiscal year, and its actuals | the line's menu on the sheet; a pill on the line |
| Item of an item list (ADR 0017) | the item's amount | a *Goal* column in the item list editor |

Goals are **not a dimension** of the plan facts: an object is linked whole, and plan values keep their grain (T-23). An item list's items are the one way to assign part of a line: a line serving a goal counts whole, its items then serve no other goal.

### Rights, enforced by the database

| | Who |
|---|---|
| read a cost center's goals | everyone who reads the cost center (ADR 0009) |
| read a node's goals | everyone who reads a cost center below the node |
| add, change, delete a cost center's goals | its owner and deputies, controllers |
| add, change, delete a node's goals | the node's approvers, controllers |
| set status and key results' current values, write notes | the goal's writers and its owner |
| link a plan object to a goal | whoever may write the object, among goals they read |

Forced row-level security filters reads and writes. Goals and links are not locked by a round's status or a cost center's workflow: they are commitments for the year and are tracked through it. A trigger refuses an alignment or a link outside the rules above. Every change is logged with actor and change batch (`goal_log`).

### Pages

*Goals* (Plan in the sidebar, after Investments):

- **Map:** the fiscal year's strategy at a glance: initiatives as columns, the goals aligned to each as cards beneath, down the hierarchy, with alignment drawn between them. A card shows unit, owner, status, progress and the money behind the goal. A goal's card opens its key results, what serves it and its notes in place. Built for looking at and working in, not as a report: progress, status and amounts change on the card as they are typed. This page carries the feature; it gets a design pass of its own (E-13).
- **Goals:** the same goals as a list, with what serves each: investments (sum), positions (FTE, headcount), sheet lines and items (plan of a chosen round and actuals). Filters by unit, owner, status, initiative.
- **Initiatives:** the list (controllers edit).

The sheet, the item list editor, the investments list and the positions page show an object's goal and set it.

### Publishing

A publish writes `dim_initiative`, `dim_goal` (with alignment, status and progress), `goal_key_result` and `goal_link` (round × object kind × object key → goal) to `planlayer_out`, so BI reports plan values and investments by goal and initiative. Positions aren't published (ADR 0020); their links go out as FTE and headcount per goal and month.

### Boundaries

What goals don't do, so the feature stays a planning feature:

- **No shares of values.** An object serves one goal whole; nothing splits an amount by percentage. Gridnote rows take no goal.
- **No goal cycles of their own.** Goals follow the fiscal year; quarterly OKR cycles are not modelled.
- **No project management.** Milestones, tasks and schedules stay in the tools that run the work; a note thread's tasks (ADR 0017) are the only to-dos.
- **No reminders or check-in schedules** until mail exists (*E-mail*), and then only as one more reminder kind.

### Build order

1. **First slice:** initiatives, goals with alignment, links from investments, positions, sheet lines and items, the *Goals* list and publishing. It is useful alone: it shows what each initiative costs, and it stays current as people plan.
2. **Then:** key results and progress, status and notes as check-ins, *Copy goals*, and the *Map*.

## Reasons

- **Records, not a dimension.** An initiative dimension in the fact key would change the grain of every plan row and give every sheet another axis that planners don't plan along. Linking whole objects answers the question controllers ask (what serves this goal and what does it cost) with no change to planning, spreading or the lock trigger.
- **A goal belongs to a fiscal year, not a round.** The budget sets goals; the forecasts of the same year track them. Notes carry across rounds the same way (ADR 0017).
- **Cost centers and nodes as units.** They are the teams Planlayer already knows, with owners, deputies and approvers, so rights and roll-up come from ADR 0009 with no new team model. A node goal is the "higher level" a department or division sets.
- **One parent, flat initiatives.** A single *aligns to* keeps the tree readable and roll-up unambiguous. Strategy tools recommend four to five top-level themes; a flat list fits that size.
- **Key results on the goal, and no deeper.** A goal is usually judged by two or three measures; key results give them a place without a second level of goals. Check-ins reuse notes instead of a second conversation model.
- **Items as the only partial link.** An item list already breaks a line into named amounts (ADR 0017), so assigning one item answers "which licence serves the goal" without shares, which would make every line's amount a calculation.
- **The map as the main page.** Goals are read far more often than they are edited, by people who don't plan numbers. A list of goals is a report; a map people enjoy opening is what keeps goals looked at through the year.
- **Not locked by workflow.** Goals are tracked all year: status and current value change after the budget is approved, as investments are confirmed on their own (ADR 0028).

## Consequences

- Plan values, investments and positions can be summed per goal and initiative, in the app and in BI. A goal without anything linked is visible as a goal without money.
- A line linked to a goal counts whole; part of a line is assigned through its item list. A line without a list has to get one first.
- A goal's amounts on a round add linked lines and items without counting an item twice: the trigger refuses a goal on an item whose line serves a goal, and on a line whose items do.
- Positions count by FTE and headcount only: a position's cost is pay (ADR 0029) and would show a single person's salary on a goal.
- Toggling an initiative's planned impact in and out of the plan, as long-range tools do, is not covered. It fits the later layer model (D-08: one layer per initiative, the effective value the sum).
- New tables go into `tests/test_catalog.py` as protected.

## Open

- **Visibility:** goals follow cost center access. OKR practice makes all goals visible to everyone; a setting may be needed.
- **Approval:** whether a cost center's goals are part of what the approver approves with the budget.
- **Key results from actuals:** a key result measured by an account's actuals or a workforce value instead of a typed current value.
- **Items outside the round:** item lists belong to a line outside rounds (ADR 0017), goals to a fiscal year; whether an item's goal is kept per fiscal year or cleared when the next year's goals are copied.
- **Initiative management:** controllers, or a separate right for management.

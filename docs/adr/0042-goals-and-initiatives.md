# 0042: Goals and strategic initiatives

- **Status:** Accepted
- **Amended by:** [0044](0044-carrying-investments-and-goals.md): open goals taken over into the next year by those responsible, instead of *Copy goals*
- **Closes:** D-34
- **Date:** 2026-12-18

## Context

Planlayer plans numbers: accounts × months per cost center, investments, positions. What the numbers are *for* lives outside it, in slides and strategy documents, so nobody can see which part of a budget serves which goal, or which goal has no money behind it.

Companies state direction on three levels:

- **Strategic initiatives:** a handful of group-wide bets that span several years, e.g. *Grow in North America*, *Service to 30 % of revenue*, *Net zero plants by 2030*. Set by management.
- **Entity goals:** what one company of the group commits to for a year, e.g. *Second assembly shift running by Q3* for the US company.
- **Goals of a cost center:** what a team commits to for a year. Some carry the strategy down (*Two new service routes in Bavaria*), others keep the team's own work going (*Replace the firewall cluster*, *Welder certification for 40 staff*).

The planning side must connect to all three. An investment, a new position or a sheet line serves a goal, and so serves an initiative. Goal-tracking tools model the hierarchy but know no money. Planning tools know the money, and their strategy layer is usually built per customer as an extra dimension that impacts are allocated along. Planlayer sits between the two: initiatives and goals are records of their own, and plan objects point at them.

Builds on: rounds per fiscal year (ADR 0007), approval per cost center and approvers on nodes (ADR 0008), rights through `cost_center_access` (ADR 0009), entities as members (ADR 0012), notes on lines and investments (ADR 0017), positions (ADR 0020), pay sealed in the app (ADR 0029), investments (ADR 0028), publishing (ADR 0011).

## Decision

### Switch

**Goals** is an installation setting on the Settings page (admin), off by default. Turned off, the Goals page is hidden and writes are refused; data stays.

### Strategic initiatives

- An **initiative** is installation-wide. It has a code, a name, a description, an owner (a user), a first fiscal year and an optional last fiscal year, and is open or closed.
- Initiatives form a **flat list**. Controllers add, change and close them; everyone logged in reads them.
- An initiative that goals contribute to can't be deleted, nor its years narrowed past theirs; closed, no new goal contributes to it.

### Goals

- A **goal** belongs to **one fiscal year** and to **one unit**: an entity (an *entity goal*) or a cost center (a *goal*, shown with its cost center). Unit and fiscal year are kept for the goal's life.
- Fields:

  | Field | Notes |
  |---|---|
  | Title | required |
  | Description | free text |
  | Owner | a user; a new goal of a cost center proposes the cost center's owner |
  | Kind | *strategic* or *operative* |
  | Contributes to | a strategic goal's targets, each with a weight |
  | Status | *on track*, *at risk*, *off track*; at the end *achieved*, *missed* or *dropped*; blank until set |
  | Key results | optional, any number, in order |

- A **strategic** goal **contributes** to any number of targets, each with a **weight** of 1 (low), 2 (medium) or 3 (high):
  - initiatives running in the goal's fiscal year;
  - for a cost center's goal, entity goals of its own entity in the same fiscal year.
- An **operative** goal contributes to nothing: the team's own work, such as upgrading a system or a training. A strategic goal without contributions is shown as not aligned yet.
- A cost center's goal that contributes to an entity goal serves that entity goal's initiatives too. Contributions never point down, across entities or across fiscal years.
- A **key result** measures a goal by a due month, in one of two kinds, chosen when it is added:
  - **measured:** a unit (text), a start value, a target value different from the start, and a current value. Values are `numeric(18, 4)`; blank is not zero. **Progress** is (current − start) / (target − start), held between 0 and 100 % (a target below the start counts down), computed on read; blank without a current value.
  - **estimated:** its progress typed in percent by its owner's judgement, for what has no number to count (a contract negotiated, a concept agreed); blank until estimated.
- A goal's progress is the mean of its key results' progress, those blank left out; blank when all are.
- A **check-in** records a goal as it stands: its status, a comment, its progress and each key result's value, with who and when. Check-ins are kept as written, never changed, newest first; they are the goal's history through the year. Whoever may change the goal checks in.
- **Next year:** the goals of the previous fiscal year that are not achieved, missed or dropped are taken over, each kept or discarded by those responsible ([ADR 0044](0044-carrying-investments-and-goals.md)). Initiatives need no copying, as they span years.

### Plan objects serve goals

A plan object serves **at most one goal**, chosen from the goals of its fiscal year on its cost center or its entity. The whole object counts towards the goal.

| Object | What counts | Linked by |
|---|---|---|
| Investment or large project (ADR 0028) | its amount, declined ones not; a project's lines serve its goal | the goal's dialog on the Goals page; the investments list marks it |
| Position (ADR 0020) | the position, as FTE and headcount | a *Goal* field on the position |
| Sheet line, cost center × leaf account (ADR 0017) | the line's plan values in each round of the fiscal year, and its actuals | the line's menu on the sheet; a pill on the line |
| Item of an item list (ADR 0017) | the item's amount | a *Goal* column in the item list editor |

Goals are **not a dimension** of the plan facts: an object is linked whole, and plan values keep their grain (T-23). An item list's items are the one way to assign part of a line: a line serving a goal counts whole, its items then serve no other goal.

### Rights, enforced by the database

| | Who |
|---|---|
| read initiatives, goals and contributions | everyone logged in |
| read which goal an investment serves, and its amount | whoever reads the investment |
| add, change, delete initiatives | controllers |
| add, change, delete an entity's goals | its approvers (who approve every cost center of the entity, ADR 0008), controllers |
| add, change, delete a cost center's goals | those who plan the cost center (owner, deputies), controllers |
| change a goal (status, contributions, text) | also its owner |
| link an investment to a goal | whoever writes the investment |

Forced row-level security filters reads and writes. Goals and links are not locked by a round's status or a cost center's workflow: they are commitments for the year and are tracked through it. Triggers refuse a contribution, a link or a change outside the rules above (SQLSTATE `PL004`). Every change is logged with actor and change batch (`goal_log`).

### The Goals page

*Goals* (Plan in the sidebar, after Investments and Sales) shows the fiscal year of the round picked in the top bar:

- **Initiatives** running in the year, each with its support (the goals contributing directly, by weight) and the investments of every goal serving it, directly or through an entity goal.
- Per **entity**, its entity goals with the cost centers' goals beneath the entity goal they contribute to most, then its other goals.
- Every initiative and goal is a **chevron row**: the tip in the colour of its level (initiative, entity goal, goal) holds the code of the initiative, entity or cost center; the band shows title, owner, contributions with their weight as one to three small chevrons, the investments' sum and the status.
- Picking an initiative shows what serves it and folds the entities with nothing serving it.
- A goal's row carries its progress: a bar in its level's colour along the band's foot, and the share beside the status.
- An entity goal's money is its own investments and those of the goals contributing to it.
- A row opens its dialog: text, owner, status, kind, contributions with their weights, key results with their values typed in place, the round's investments of its unit to link, and the check-ins. *+ Check-in* adds a new one on top, with the goal's status and a comment; *Save* records it with the goal's other changes. Save is active once something changed.

Built for looking at and working in, not as a report: goals are read far more often than they are edited, by people who don't plan numbers. Amounts follow what the reader may read, so a planner's totals cover their own cost centers.

The investments list marks an investment that serves a goal: a small chevron after its notes and menu, violet when an initiative stands behind the goal, else in the goal's level colour; its title names the goal and the initiatives. It is set on the Goals page, not in the list, which has no room for another column.

**Opex serving goals is on hold** until there is demand. Where it would fit, as the pages stand: a *Serves* field in the head of the item list dialog (the whole list, so its line) and a *Goal* field in the position dialog, both popups with room to spare; on the sheet, at most a mark beside a line's name, as on the investments list; a goal per item would need another column in an item list editor that already has eight. On a goal's row, opex would be a second figure beside the investments (a year's amount), on rows that are full already.

### Publishing

A publish writes `dim_initiative`, `dim_goal` (with contributions, status and progress), `goal_key_result` and `goal_link` (round × object kind × object key → goal) to `planlayer_out`, so BI reports plan values and investments by goal and initiative. Positions aren't published (ADR 0020); their links go out as FTE and headcount per goal and month.

### Boundaries

What goals don't do, so the feature stays a planning feature:

- **No shares of values.** An object serves one goal whole; nothing splits an amount by percentage. The weight of a contribution says how much a goal matters to its target, not how its money divides.
- **No goal cycles of their own.** Goals follow the fiscal year; quarterly OKR cycles are not modelled.
- **No goals below the cost center.** Goals of employees are not modelled.
- **No project management.** Milestones, tasks and schedules stay in the tools that run the work; a note thread's tasks (ADR 0017) are the only to-dos.
- **No reminders or check-in schedules** until mail exists (*E-mail*), and then only as one more reminder kind.

### Build order

1. **First slice (built):** the switch, initiatives, entity goals and goals with weighted contributions, kind and status, investments serving goals, the Goals page.
2. **Second slice (built):** key results and progress, check-ins, entity goals' money rolled up, the check of contributions and investments that no longer fit (Checks page, *goal links*).
3. **On hold:** sheet lines, item list items and positions serving goals (*Opex serving goals is on hold*, above).
4. **Then (built):** goals and investments taken over into the next year ([ADR 0044](0044-carrying-investments-and-goals.md)).
5. **Then (built):** the Goals page exported as Markdown and as slides in Planlayer's design, its chevron rows drawn as PowerPoint shapes (O-13).
6. **Then:** a spreadsheet export; publishing (O-6).

## Reasons

- **Records, not a dimension.** An initiative dimension in the fact key would change the grain of every plan row and give every sheet another axis that planners don't plan along. Linking whole objects answers the question controllers ask (what serves this goal and what does it cost) with no change to planning, spreading or the lock trigger.
- **A goal belongs to a fiscal year, not a round.** The budget sets goals; the forecasts of the same year track them. Notes carry across rounds the same way (ADR 0017). Investments belong to a round, so each round's investments link to the year's goals on their own.
- **Entities and cost centers as units.** They are the companies and teams Planlayer already knows, with owners, deputies and approvers, so rights come from ADR 0009 with no new team model. Whoever approves all of an entity's cost centers leads it in cost terms (a managing director, the CFO at the root), so they set its goals. Entity goals are the level a group's companies commit at; a cost center's goal is where the work happens.
- **Weighted contributions to several targets.** A goal often serves more than one initiative, as in the correlation matrix of Hoshin Kanri; forcing one parent would hide the second. Three weights are few enough to choose without debate and enough to see which initiatives are carried by strong commitments.
- **Strategic and operative.** Teams set goals that serve no initiative and are still worth tracking and funding. Marking them operative keeps them on the page without showing them as unaligned strategy.
- **Everyone reads goals.** Goals work when people see each other's; that is how teams align. The money stays scoped: a goal's amount sums only the investments the reader may read.
- **Flat initiatives.** Strategy tools recommend four to five top-level themes; a flat list fits that size.
- **Key results on the goal, and no deeper.** A goal is usually judged by two or three measures; key results give them a place without a further level of goals.
- **Measured and estimated key results.** Many results have no number to count until they are done; an estimate by the owner keeps them on the board with the rest, and in the check-ins, without inventing a unit.
- **Check-ins as records of their own.** A check-in keeps the key results' values as they stood, so a goal's progress can be followed over the year; a note keeps only text, and notes belong to a round while goals belong to the fiscal year.
- **Progress on the board.** Progress is read where goals are already looked at; key results are edited in the goal's dialog, where its other fields are.
- **Items as the only partial link.** An item list already breaks a line into named amounts (ADR 0017), so assigning one item answers "which licence serves the goal" without shares, which would make every line's amount a calculation.
- **A page people enjoy opening.** A list of goals is a report; the chevron rows put the cascade, the weights and the money in one view, so goals are looked at through the year.
- **Not locked by workflow.** Goals are tracked all year: status changes after the budget is approved, as investments are confirmed on their own (ADR 0028).

## Consequences

- Investments, and later plan values and positions, can be summed per goal and initiative. A goal without anything linked is visible as a goal without money.
- A goal serving two initiatives counts towards both; the initiatives' totals are not additive.
- A line linked to a goal counts whole; part of a line is assigned through its item list. A line without a list has to get one first.
- Positions count by FTE and headcount only: a position's cost is pay (ADR 0029) and would show a single person's salary on a goal.
- Toggling an initiative's planned impact in and out of the plan, as long-range tools do, is not covered. It fits the later layer model (D-08: one layer per initiative, the effective value the sum).
- `initiative`, `goal`, `goal_contribution`, `goal_investment` and `goal_key_result` are protected tables with an audit trigger; `goal_log` is written by the triggers only; `goal_check_in` is protected and keeps its own who and when.
- Contributions and links are checked when they are made. A sync can move a cost center to another entity or an investment to another cost center; the *goal links* check on the Checks page reports what no longer fits.

## Open

- **Approval:** whether a cost center's goals are part of what the approver approves with the budget.
- **Key results from actuals:** a key result measured by an account's actuals or a workforce value instead of a typed current value.
- **Items outside the round:** item lists belong to a line outside rounds (ADR 0017), goals to a fiscal year; whether an item's goal is kept per fiscal year or cleared when the next year's goals are copied.

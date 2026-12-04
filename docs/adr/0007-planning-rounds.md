# 0007: Planning rounds, modules and entry forms

- **Status:** Accepted
- **Closes:** D-04
- **Date:** 2026-11-08
- **Amended by:** [0014](0014-preparing-a-round.md): hidden accounts become accounts not planned, shown read only where they have values; account sets; new rounds carry over by a checklist. [0015](0015-forecasts-and-quarters.md): rounds planned by quarter; forecasts close months up to their actuals through

## Context

The controller sets up each fiscal year's planning from modules (T-24): what is planned (cost centers, sales; later headcount) and in what form. Planners work on one planning unit at a time (T-25). Values are always stored as monthly leaf values (ADR 0001, ADR 0003). Cost centers are enabled per round, and their owners plan them by default (T-17).

## Decision

### Objects

| Object | What it holds |
|---|---|
| **Planning round** | One plan version (budget or forecast) for one fiscal year: name, deadline, status (`setup` → `open` → `closed`, ADR 0008), and the round it was copied from. A fiscal year can have several rounds (a budget, then forecasts). |
| **Round module** | A planning module enabled in the round: `cost_center` and `sales` in v1, later `headcount`. Each module stores into its planning area's fact table (ADR 0001) and has its own settings below. |
| **Enabled members** | The planning units of a module in the round, e.g. the cost centers to plan, each enabled or disabled. All cost centers valid in the fiscal year when the round is created start enabled, and the controller disables the rest. A cost center that first arrives with a later sync isn't planned until the controller enables it; the status page lists it as new. |
| **Entry form** | How a line is entered, set per module as a default, per **account group**, and optionally per single account. The most specific setting wins. |
| **Comparison columns** | The reference columns shown next to the plan, per module, in order: prior-year actuals (default), another version (e.g. the last budget), or the current year's actuals to date. |
| **Seasonality profiles** | Named, installation-wide profiles (D-28, TD-17), entered as percentages or relative numbers, chosen by entry forms. A new profile can start from the working days (Monday to Friday) or the calendar days of each month of a chosen fiscal year, which the controller then adjusts for holidays and shutdowns. |
| **Sheet accounts** | Accounts a planner added to a cost center's sheet in a round. |
| **Accounts not planned** | Accounts the controller excludes from a module in a round, e.g. an account being phased out that still has actuals ([ADR 0014](0014-preparing-a-round.md)). |
| **Line spreads** | How one cost center's line spreads its year totals, chosen on the sheet instead of the entry form's basis: evenly, like prior-year actuals, or by a seasonality profile. |

### Entry forms

| Form | Planner types | Stored | Months in the grid |
|---|---|---|---|
| `monthly` | months; a year total spreads by the line's basis | as typed | editable |
| `annual` (full year only) | the year total | spread evenly | hidden |
| `annual_even` | the year total | spread evenly | shown, read-only |
| `annual_profile` | the year total | spread by the chosen seasonality profile | shown, read-only |
| `annual_reference` | the year total | spread by the chosen reference (prior-year actuals by default, or another version) | shown, read-only |

The spread basis of a `monthly` line is the module's default reference (prior-year actuals) unless the line's entry form names another. The default form names its basis as an exception does: a profile for `annual_profile` (required), a version for `annual_reference`, either or an even spread for `monthly`. The engine's fallbacks are the spreading defaults below.

### A line's own spread

The entry form sets a line's spread for every cost center in the round. On the sheet, anyone who may edit the cost center (its planner or the controller) can choose a different spread for one line by clicking the line's badge: evenly, like prior-year actuals, or by any seasonality profile, or back to the round's setup.
- The choice is kept per round × cost center × account and applies to every year total typed on that line from then on. Months already stored keep their values, as when an entry form changes.
- Every line's badge reads how it is entered, then what a year total typed there does: `Monthly · actuals`, `Monthly · season`, `Year · even`, `Year · B2025`, `Year only`. A line whose reference has no values spreads evenly and reads `· even`; its tooltip says it follows no reference because there are no values to follow. A dot marks a spread chosen on the sheet, and a line spread by a profile shows the profile's shape as a mini chart beside the badge.
- The form still decides which cells are editable; only the basis changes. Year-only lines (`annual`) have no choice: their months aren't shown and are stored evenly.
- It is locked and scoped like plan values: the database refuses the change outside an open round, for a disabled, submitted or approved cost center, and for a user who may not write the cost center.

### Which accounts a sheet shows

A cost center's sheet shows the accounts of the module's account groups that have comparison values or plan values for that cost center, plus the sheet accounts the planner added. The planner can add any account of the module's account groups.

Accounts not planned and account sets narrow this ([ADR 0014](0014-preparing-a-round.md)): an account not planned in the round, or outside the cost center's account set, takes no plan values and shows read only where it has values; a cost center with an account set lists the set's accounts even without values.

### Defaults

- **New rounds:** a new round is set up like a chosen earlier round, carrying what a checklist says ([ADR 0014](0014-preparing-a-round.md)), or starts from the module defaults: every group `monthly`, and as comparisons prior-year actuals, then the year's actuals to date, each only where synced actuals cover some of its months.
- **Spreading fallbacks** (D-28): a negative reference value counts as 0. A line whose reference is all zero or missing is spread evenly, and the grid marks the line ("spread evenly: no reference values").
- **Changing an entry form during a round** changes how new input is entered. Stored values stay until a line is entered again.
- **Changing a seasonality profile** changes how year totals typed from then on are spread. Months already stored keep their values, as with a changed entry form. A profile can't be deleted while an entry form or a line spread in any round uses it.

## Reasons

- **Account groups** are how controllers think about plannable detail ("travel only as a year total"). An override per account covers exceptions without making every account a setting.
- **Storing months for every form** keeps one fact grain and one publish shape. Full-year-only lines still give BI monthly values.
- **Short sheets:** comparison values, plan values and manual additions cover what a cost center actually uses. Showing all ~150 accounts would bury the relevant 20.
- **New cost centers wait for the controller:** what is planned in a running round stays the controller's decision; the status page keeps a new cost center from being overlooked.
- **Not planned:** accounts are phased out while their actuals stay in history. Marking them not planned stops new values without touching the source.
- **Copying the previous round's setup** makes a new year's preparation a review, not a rebuild.
- **Line spreads on the sheet:** planners know their cost center's own seasonality (a plant's local shutdown, a site that bills quarterly), which a setting per account group for all cost centers can't express. Keeping the choice on the line, rather than as a one-off action, means the next year total typed there spreads the same way.
- **Profile edits don't re-spread:** stored months are what planners entered and may have submitted or had approved. A profile edit that rewrote them would change approved plans without anyone entering anything.
- **Working-day presets per fiscal year:** working days differ from year to year and follow the fiscal calendar, so the preset is computed for the year and the installation's start month. Public holidays vary by country and region; the controller enters them rather than Planlayer keeping a holiday calendar.

## Consequences

- The grid API (D-18) returns per row its entry form, editable columns, spread basis, and whether a fallback was used. The planning page (E-05) renders and enforces that. The store refuses edits a form doesn't allow.
- New tables in `planlayer_app`: `planning_round`, `round_module`, `round_member`, `entry_form`, `comparison`, `seasonality_profile`, `sheet_account`, `hidden_account` (now `not_planned_account`), `line_spread`. The current single `version.fiscal_year` becomes the round's.
- The yearly setup page (E-03) edits these objects, with copy-from-round. Seasonality profiles get their page in E-12.
- Headcount planning (later) is a new module with its own planning area and entry forms. It plugs into rounds, enabled members, comparisons and workflow without changes to them.

# Planlayer v1 scope

Planlayer is an open-source, self-hosted web app for corporate budgeting and forecasting. Planners enter plan values in an Excel-like grid, next to their actuals. The data lives in plain Postgres tables that any BI tool can read.

## Who v1 is for

A mid-sized company whose actuals and master data already sit in a data warehouse, and whose planning today runs on Excel files or other inadequate tools.

- **Admin:** connects the source, schedules the sync and backups, sets up the login, users and roles.
- **Controller:** sets up the planning rounds, defines what is planned, in what form and by whom, runs the workflow and publishes.
- **Planners:** cost center owners and their deputies, who see and edit only their own cost centers, and sales managers, who plan their entity's sales together.
- **Approvers:** review, compare versions, approve and lock.
- **HR:** the people and their pay behind personnel costs, and who reads pay.

## v1 does

| Area | In v1 |
|---|---|
| Planning areas | **Cost center planning** (cost center × account × month) and **sales planning** (entity × lines by business line, customer, product or country × month, for sales and order intake; quantity × price on product lines; [ADR 0043](adr/0043-sales-planning.md)). |
| Modules | A round composes what it plans from modules: **capacity** (work centers, activity types and hourly rates; activity absorption credits the cost center with its planned hours at their rates), **cost forwarding** (all costs or a fixed amount by shares, or a rate per unit; in steps, as a step-down), **workforce** (FTE, headcount or positions, with personnel costs from salaries, raises, bonuses and contributions; pay read only by HR and the owner, encrypted at rest) and **capex** (investments and large projects, confirmations, cash-out schedules). |
| Data in | Master data, hierarchies and actuals read from the customer's **Postgres**. For each dataset Planlayer needs, the admin enters a query and names its columns. The data is synced into Planlayer's schema on demand or on a schedule, after a preview of what changes. Without a source, the controller enters master data by hand on the same page. Cost centers are enabled per planning round, and their owners get planning rights by default. |
| Data out | Plan values published by the controller to a dedicated output schema in the customer's Postgres (typically next to the warehouse's gold layer), as documented, BI-readable tables and views. Each publish shows a preview of the rows it adds, changes and removes before it writes. The same values can be downloaded as CSV or Parquet. |
| Grid | One planning unit (a cost center, or an entity for sales) at a time. Edit, paste from Excel/LibreOffice, fill-drag, keyboard navigation, undo and redo, computed subtotals, actuals and comparison versions shown alongside. |
| Spreading | Top-down from totals, over time (year → months): equal, seasonality profile, in proportion to existing values, or in proportion to a reference (prior-year actuals, another version). Results tie exactly to the entered total. |
| Versions | Budget and forecast versions; a new round set up from an earlier one, plan values moved to the new year with an uplift. A round set up like another of the same year, with its values, serves as a scenario or a budget iteration, kept and comparable. |
| Workflow | Submit → approve → lock per version and cost center, and per entity for sales. Locks are enforced by the database. A status page rolls progress up the hierarchy. |
| Review | Total lines on the cost center sheet (primary costs, forwarded in and out, credits, balance). An overview of any hierarchy node and a list of the largest deviations, plan against a reference, for approvers and controllers ([ADR 0037](adr/0037-review-totals-overview-deviations.md)). |
| Notes and item lists | Notes on any line, with replies, @mentions and tasks, carried forward to the next round while open. A gridnote beside a line, and item lists for lines planned item by item, exported to Excel. |
| Goals | Strategic initiatives across years, and each year's goals of entities and cost centers, strategic or operative, contributing to initiatives with a weight of 1 to 3; investments serve a goal whole. On one page, by level. Turned on in Settings ([ADR 0042](adr/0042-goals-and-initiatives.md)). |
| Audit | Every change records actor, time, old and new value, and can be undone by its author. |
| Access | OpenID Connect or LDAP login, roles, and edit rights scoped to hierarchy members (e.g. "cost centers under Production"), and sales planners and approvers per entity. |
| Setup | Admin pages for the source connection and sync, the login, users and roles, the published sign convention, the fiscal calendar and seasonality profiles. A yearly planning setup composes what is planned and in what form: full-year only, monthly, or a full-year value spread evenly, by a seasonality profile or by a reference. |
| Hosting | One container, connected to the customer's existing Postgres, where Planlayer keeps two schemas of its own: app data, and published output. They can be in the same database or in separate ones. A scheduled backup of the app data is built in. Single company per installation. |

## Fixed assumptions

- **One currency:** all values are in group currency. Conversion happens in the source views; Planlayer stores no currency per value.
- **Natural signs:** revenue, costs and credits are stored as positive numbers, and the account's role supplies the sign. The source delivers actuals in natural signs (a ledger-signed source turns them around in its query); publishing adds a signed amount in the installation's convention. Accounts the ERP books on both sides of a forwarding are kept as booked and counted by sign.
- **Month grain:** months are the lowest time level, aggregated to quarters and years. One fiscal year definition per installation, with a configurable start month (default January).
- **Hierarchy changes restate:** values always roll up under the current hierarchy.
- **Single tenant:** one company per installation, no multi-tenant hosting.

## v1 does not do

These are excluded because each one grows the product into a different one, and established tools already cover them well:

- Statutory **consolidation**, **FX translation**, **intercompany** elimination
- A general **formula engine** or driver models
- **Balance sheet** and cash-flow planning
- Rolling forecasts (as an automatic window)
- Sources other than Postgres (the adapter layer is built to allow them later)
- Real-time co-editing or presence
- Multi-tenant SaaS operation
- An Excel add-in (the grid accepts paste from Excel instead)

## Candidates for after v1

- **Planning features:** planning at an aggregate level, spreading down the hierarchy (node → leaves, BACKLOG E-06), percentage-mode cells (BACKLOG D-05), iterations of a budget and scenarios as versions within one round (BACKLOG E-04), budget layers beyond `base` (challenge / management / board), rolling forecast, price × volume drivers beyond quantity × price on product lines, simple formulas.
- **Cost center accounting:** quantities for forwarding taken from the workforce or capacity plan (FTE, machine hours), reciprocal forwarding solved iteratively, usage factors, and depreciation from capex into the cost center plans (BACKLOG K-3 to K-5, W-6).
- **Sources:** non-Postgres adapters (Snowflake, BigQuery, Databricks, Parquet/Delta/Iceberg).
- **Review support:** an "attention" list of open items, and variance commentary thresholds.
- **AI access (MCP):** an MCP server in the container, so users can connect the LLM of their choice to read their plans and to-dos and enter plan values, as themselves and under the same rights, locks and audit (BACKLOG M-1 to M-8).
- **Plan reports:** a cost center's plan as a PDF on demand, and a set generated when a round is closed (BACKLOG P-1 to P-6).

## Licence

Apache License 2.0.

## How to use this page

A feature request outside the "v1 does" table goes to "Candidates for after v1" or gets declined. Changing this page is a decision, not a side effect of implementation.

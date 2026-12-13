# 0043: Sales planning

- **Status:** Accepted
- **Closes:** D-36
- **Amends:** [0007](0007-planning-rounds.md) (the `sales` module), [0008](0008-workflow.md) (workflow per module and unit), [0009](0009-roles-and-scopes.md) (sales scopes), [0012](0012-datasets-and-master-data.md) (sales datasets)
- **Date:** 2026-12-12

## Context

Sales planning is the v1 planning area after cost center planning (`docs/scope.md`). Companies plan
sales in different shapes:

- **By business line:** per entity, the revenue of each business line or order type (new machines,
  spare parts, overhauls, field service), or of product lines (pumps, centrifuges, pressure tanks),
  optionally one level deeper. A short list, planned by month or quarter.
- **By customer:** per entity, the customers that matter, each planned on its own, the rest summed
  as other customers, plus new business: customers not yet won, named or not.
- **By product:** units sold per product or product group, times an average price.

Most plan **order intake** as well as sales, the same way. Machine builders start from what is
already certain: the **order backlog** in the ERP and the **opportunities** in the CRM, with an
expected date and a probability. Controllers want the sales plan to reach the income statement: on
the right revenue accounts, at a chosen level of the ladder from gross sales to net revenue
(gross price, discounts, invoiced revenue, cash discount, bonuses, commissions, net revenue), and
on to a contribution margin.

Sales are not planned on cost centers. The unit a sales plan is made, submitted and approved for
is the entity. Workflow, rights and row-level security exist only per cost center today
(ADR 0008, ADR 0009). What sales planning builds on: rounds and modules (ADR 0007) with entry
forms, grain and closed months (ADR 0015); one fact table per planning area with a unique grain
(ADR 0001); master data from datasets, manual members and the match on sync (ADR 0012); one chart
of accounts with account groups per module (ADR 0038). In the test warehouse, sales are delivered
per entity, country and product (`v_sales_actuals`).

## Decision

### Entities are the planning unit

- Sales planning is the round module `sales`. Its enabled members are the round's **sales
  entities**, chosen by the controller in the setup's *Sales* step. A new round takes them from the
  round it is set up like.
- The sales sheet shows one entity at a time, picked in the dropdown at the top, as the cost center
  sheet picks its cost center. The dropdown lists the entities the user may read.
- An entity's sales plan is submitted, approved and reopened on its own (ADR 0008), independently
  of the cost centers of the entity. `workflow_status` and `workflow_event` are keyed by round,
  module and unit; the cost center module's rows keep their meaning.
- **Rights per entity:** the controller grants sales planners and assigns sales approvers per
  entity on the Responsibilities page. Controllers read and write every entity, viewers read every
  one. The view `sales_access` lists for every user the entities they may read and whether they
  may write them; `fact_sales`' row-level security reads it, and `access.py` repeats its rule.
- **An entity's planners plan together:** each may write every line of the entity's sheet,
  including a colleague's customers. The sales rep on a customer is an attribute, not a right.
  The entity is submitted once, by any of its planners.
- **Sales approvers** are assigned per entity; they and controllers approve, never someone who
  plans the entity.
- Sales are planned in group currency, as every value is (`docs/scope.md`).
- Status and Overview get the module as a choice, shown to whoever reviews both: for sales they
  list the entities. Status shows each entity's sales with their status, sales approvers, history
  and the decisions the user may take. Overview shows one figure's year totals, of every entity
  the user reads or of one, by the outer or inner dimension, against last year's actuals; a row
  opens the entities behind it. Its totals are the entities' sheets summed, so customers outside
  the detail rule count on *Other customers* there too. Users who read no cost center see Status
  and Overview for sales only.
- Closing a round and taking it back to setup count the entities' sales as they count cost
  centers: closing names the sales not approved, and back to setup is refused once an entity's
  sales are being planned.

### Sales and order intake

- The module plans one or both **figures**, chosen per round: **sales** (invoiced revenue) and
  **order intake**. Order intake is the same sheet with the same lines, entry forms and columns,
  planning a different figure; the sheet switches between the two.
- With both on, each line shows the **backlog bridge** per year: opening backlog + order intake −
  sales = closing backlog. A closing backlog below zero marks the line: it sells more than it has
  orders for.

### Lines: one engine, two row dimensions

The sales sheet lists **lines**. A line is a combination of up to two row dimensions, chosen per
round:

| Dimension | Members | Typical levels |
|---|---|---|
| **Business line** | order types or product lines | business line, subtype |
| **Customer** | customers, *Other customers*, *New customers*, prospects | customer |
| **Product** | products | product line, product group, product |
| **Country** | countries | region, country |

- The controller picks the **outer** and optionally the **inner** dimension, and for each the
  hierarchy level the lines are planned at. The outer dimension's members are group rows with
  subtotals, the inner's the lines below them: *Customer → Business line* shows each customer with
  its business lines.
- The setup picks the outer and inner dimension directly, with no presets: two dropdowns say it
  as plainly, and buttons that set them beside the dropdowns only compete with them. The usual
  shapes are business line alone; customer with business line inside; and product groups, with
  quantity × price.
- Lines appear as cost center lines do (ADR 0007): with comparison or plan values, or added by
  the planner; the controller can list a dimension's members on every entity's sheet.

### Customers in detail, the rest summed

- The round's **detail rule** picks the customers planned one by one per entity from the
  reference actuals: the top N, or the largest that together make a share of revenue (e.g.
  80 %). The others are summed on the built-in line **Other customers**, actuals included, so
  totals and comparisons tie.
- A planner **lifts** a customer out of *Other customers* onto the sheet, e.g. a small one
  expected to grow; the lift is kept per round, entity and customer, as an added sheet account is.
- **New customers** is a built-in line for business not yet tied to a customer.
- A planner adds a **prospect** by name: a manual customer member (ADR 0012). When the source
  first delivers a customer with its code, the sync's match confirmation turns it into a source
  member and its plan values stay.
- **Attributes** of customers (country, sales rep, segment) come from the customer dataset. The
  sheet filters and groups by them; they are published with `dim_customer`. They are not row
  dimensions and grant no rights.

### Quantity × price on product lines

- Lines plan the **amount**. Where products are a row dimension, the round can plan **quantity**
  too; lines of the other dimensions plan the amount only.
- With quantity on, a line has a **price** per year: the planner types quantities by month and the
  price once, the amount is quantity × price, per month, rounded to the cent and read only. The
  price starts as the reference's average price (amount ÷ quantity). Without a price, the planner
  types quantity and amount.
- Prices are kept per round, entity and line, and locked like plan values.

### Months, quarters, forms and comparisons as on the cost center sheet

- The round's grain, closed months and actuals through apply as they are (ADR 0015).
- Months, quarters and the year are typed on every line. A year or quarter total spreads by one
  setting for the round's sales, not per line: evenly (the default), like the line's prior-year
  actuals, or by a seasonality profile, the profiles cost centers use (working days, calendar
  days or the company's own). A line without prior-year actuals spreads evenly, as on the cost
  center sheet (ADR 0007). Sales lines come and go with customers, so a spread per line or per
  group would be set again every round; one setting is what controllers maintain.
- Comparison columns are the module's own, as for cost centers: prior-year actuals, a version, the
  year's actuals to date, in the order the *Sales* step sets, with the controller's note. No
  projection. Another round reads as its year does, a forecast's closed months as actuals. Last
  year's actuals order the lines, pick the customers planned one by one and are what a total
  spreads like, whichever columns are shown.

### Backlog and opportunities as starting values

Two optional datasets, synced with the others:

| Dataset | Fields (* required) |
|---|---|
| `order_backlog` | entity_code*, billing_period*, amount*, order_code, customer_code, business_line_code, product_code, country_code |
| `opportunities` | entity_code*, close_period*, amount*, probability*, billing_period, opportunity_code, name, customer_code, business_line_code, product_code, country_code |

- On the sheet, each line shows **Backlog** and **Pipeline** for the year beside the comparisons,
  and per month in the cell's tooltip. Pipeline is weighted by probability, or counts the
  opportunities at or above a threshold, a round setting. An opportunity counts in order intake by
  its close period and in sales by its billing period, if given.
- **Fill from backlog and pipeline** writes them into the plan as one change batch, into blank
  cells or replacing what is there, for one line or the whole sheet. The planner then changes the
  values like any other.
- A month planned below its backlog is marked: the backlog is already ordered.
- A **Later** column sums backlog and pipeline after the round's fiscal year, so long-term
  business is seen without being planned.

### Accounts and the revenue ladder

- Each business line or product group, or the nearest group above it, names the **revenue
  account** its sales plan publishes on. The module plans revenue accounts (ADR 0038); the
  setup's *Accounts* tab maps them.
- The round names the **plan level**: the step of the revenue ladder planners enter, e.g. invoiced
  revenue or net revenue.
- A **margin profile** per business line or product group (inherited down its hierarchy) lists
  steps below or above the plan level: each an account, its direction (+ or −), and a rate,
  either a percentage of the line's planned amount or an amount per unit. Revenue deductions
  (cash discount, bonuses, commissions) and costs of goods sold (material, labour, freight) are
  both steps. The sales sheet shows, read only, the lines from the plan level to the contribution
  margin; they are computed on read and published on their accounts.
- Margin profiles belong to the round. A new round set up like another copies them, and the
  controller changes the rates for the new year.

### Storage and output

- **`fact_sales`** holds plan values and actuals: `version_id`, `layer_id`, `measure_id`
  (amount, quantity), `figure` (sales, order intake), `period`, `dim_entity`,
  `dim_business_line`, `dim_customer`, `dim_product`, `dim_country`, `amount`, `row_version`. The
  grain is a unique index with `NULLS NOT DISTINCT`: a dimension the round doesn't plan is blank
  in its values. Row-level security filters on `dim_entity`.
- Actuals are synced at the finest grain the source delivers and read up to the round's lines.
- Lock, closed-month and audit triggers follow `fact_cost_center`'s, with the `sales` module's
  entities and their workflow status, and changes go to the change log with undo by their author.
- **Publishing** writes `planlayer_out.fact_plan_sales` with codes of every dimension, the figure,
  the measure, the revenue account, `origin` as for cost centers, and the margin profile's steps
  on their accounts; `dim_entity`, `dim_customer`, `dim_business_line`, `dim_product` and
  `dim_country` join the dimension tables. A dimension the round's lines don't use is `-`, so
  the table's key stays one row per line and month. A forecast's closed months go out as the
  actuals summed to the round's line dimensions; customers keep their own codes there, the
  truth BI can drill into, while the plan months carry *Other customers*. The scope works as for
  cost centers: "approved only" publishes the entities whose sales are approved.
- **New datasets:** `business_lines` (with hierarchy), `customers` (code, name, country, sales
  rep, segment), `products` (with hierarchy), `countries` (with hierarchy), `sales_actuals`
  (period*, entity_code*, figure*, amount*, quantity, customer_code, business_line_code,
  product_code, country_code), and the two above.

### Build order

1. Workflow and rights per module and unit, with the cost center module moved onto them and no
   visible change.
2. Sales entities, both figures, lines by business line and by customer (with the detail rule,
   lifts, prospects), amount only; setup step, sheet, Status and Overview, publish. Test data:
   business lines, ~300 customers (TD-06), order intake actuals.
3. Products with quantity × price.
4. Backlog and pipeline: datasets, columns, fill, marks, Later, backlog bridge.
5. Revenue ladder and margin profiles, published on accounts.

## Reasons

- **The entity as the unit:** a sales plan is a company's plan for its market, owned by its sales
  management, not by a cost center. Keeping it off cost centers keeps cost center budgets and
  sales targets apart in workflow and rights: a cost center owner submitting their costs doesn't
  submit the entity's sales.
- **Planning together within an entity:** sales managers of one entity share customers, business
  lines and targets; a sheet split into parts per person would need a submission per part and
  totals that only tie once all parts are in. The change log shows who changed what.
- **Workflow and rights keyed by module and unit:** a second set of tables per area would copy the
  workflow, its triggers and its pages. One set keyed by module and unit keeps one implementation,
  and later areas reuse it.
- **One engine:** the usual shapes differ only in which dimensions make a line and
  whether quantity is planned. One sheet, one fact table and one publish shape cover them all, and
  a company can change shape from one round to the next without a new module.
- **Two row dimensions at most:** two levels read as groups and lines in the grid. A third turns
  the sheet into a cube that belongs in a report.
- **Detail rule and Other customers:** a few customers make most of the revenue; planning the rest
  one by one is effort without information. Summing them, actuals included, keeps the totals
  exact.
- **Prospects as manual members:** the match confirmation already handles a member that later
  arrives from the source, keeping its plan values.
- **Attributes, not dimensions:** country and sales rep follow from the customer. As dimensions
  they would multiply lines without adding plan detail.
- **Quantity on products only:** a unit count means something for a product; for a business line
  or a customer it adds up things that don't add up.
- **Price per year:** an average price per line is how sales plans are set. A computed amount keeps
  quantity, price and amount consistent.
- **Order intake as a figure:** it is planned on the same lines in the same way; a figure in the
  key keeps one sheet and one table for both.
- **Starting values, not live rules:** backlog and pipeline change daily; a filled plan stays what
  the planner submitted. The columns and marks keep the difference visible.
- **The backlog bridge:** order intake and sales are linked through the backlog; a check across
  both figures catches a plan that sells what was never ordered.
- **Margin profiles per round:** margins change from year to year, e.g. a business line whose
  margin is planned to improve. A round's profile stays as it was planned.
- **Rates on the plan level:** every step of the ladder is a linear function of the planned
  amount or quantity, so the computed lines are exact and explainable, and an income statement
  reads them on its accounts.

## Consequences

- `docs/scope.md`: the sales row reads *entity × business line, customer, product or country ×
  month, amount, and quantity for products*; sales managers plan the entities granted to them.
- The setup gets the *Sales* card and step (ADR 0041): sales entities, figures, dimensions,
  detail rule, spread, quantity, forms and comparisons, starting values, accounts, plan level
  and margin profiles. It shows no sheet preview: the settings read plainly on their own.
- The planning page gets the sales sheet, on the same grid, badges, notes and undo; Status,
  Overview and Responsibilities get a module choice. The sidebar keeps its entries.
- A new round set up like another takes its sales settings and entities with the setup, the lines
  planners added (prospects' lines included) with the sheets, and the sales plan values with the
  plan values: raised by the uplift, into the months a forecast leaves open (ADR 0014, ADR 0015).
  Its lines then have the source round's dimensions; a round that takes no setup starts blank.
- Price × volume × mix variances become possible on Deviations, as quantities are stored.
- Not in this decision: sales derived from order intake by a lead time; per-customer rights for
  sales reps; spreading a total typed on a group to its lines (E-06); price changes during the
  year.

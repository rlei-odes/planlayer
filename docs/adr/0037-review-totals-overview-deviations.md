# 0037: Review: totals, overview and deviations

- **Status:** Accepted
- **Closes:** D-32
- **Date:** 2026-11-28
- **Amended by:** [0038](0038-chart-of-accounts-per-module.md): the module's account groups, and the controller's total line on a group or account where use doesn't place it

## Context

A round runs in three steps: planners **plan** their cost centers, approvers and controllers
**review** what was planned, and the controller **releases** it by publishing (T-21) and closing
the round. The workflow (ADR 0008) and the Status page (T-20) cover who has submitted and who
approves; nothing yet shows what was planned in amounts above one cost center.

- **The sheet** (T-25) shows one cost center's accounts with group subtotals (ADR 0003). It has
  no line for what the cost center costs in all, what it passes on, or what is left on it. A
  productive cost center's credits (ADR 0013) and forwarding's charges and credits (ADR 0018) are
  lines among the others; K-1 asks for a total cost line and the coverage difference.
- **The Status page** rolls up per hierarchy node by status, not by amount.
- **Published data** reaches BI only when the controller publishes, by default approved cost
  centers only (ADR 0011). An approver deciding whether to approve looks at drafts and
  submissions, which BI never sees.

Values are natural-positive (T-7); an account's role (ADR 0019) says whether it is a cost, a
revenue or a credit, decided by use for credits. Reads run as the user under row-level security
(ADR 0009), and small groups of personnel costs are hidden from readers other than HR
(ADR 0022).

## Decision

### The cycle in the app

The sidebar's round pages are grouped by the cycle: **Plan** (Capacity, Workforce, Personnel
costs, Planning, Investments, My item lists), **Review** (Overview, Deviations, Status, Log) and
**Release** (Publish). Setup, Forwarding and Responsibilities stay under *Round*. Each page keeps
its current rights; the Review pages are shown to whoever reads cost centers, as Status is.

- The round's status stays on the Status page: open, close, reopen. The Publish page publishes
  numbers, interim or final, and doesn't change the round's status; it warns by the round's
  status, e.g. that an open round's numbers can still change.

### Totals on the sheet

Every leaf account on a cost center falls into one **total line**, decided by use as roles are
(ADR 0019), else by the controller's setting on the account or a group above it, else by type
(ADR 0038):

| Total line | Accounts |
|---|---|
| **Primary costs** | cost accounts that no forwarding of the round charges |
| **Forwarded in** | charge accounts of the round's forwardings |
| **Total costs** | primary costs + forwarded in |
| **Forwarded out** | credit accounts of the round's forwardings |
| **Activity credits** | accounts credited by the cost center's capacity planning |
| **Revenue** | revenue accounts |
| **Balance** | total costs − forwarded out − activity credits − revenue |

- The total lines sit at the bottom of the sheet, pinned, read only, with every column the sheet
  has: comparison columns, months or quarters, the year.
- A line that is empty on the cost center in every column is left out, except Total costs and
  Balance.
- Balance is the coverage difference of a productive cost center (K-1) and what a service cost
  center fails to pass on; a full forwarding leaves 0.
- Forwarded out, activity credits and revenue show negative, on their account lines as in the
  total lines; an account the controller placed *by sign* (ADR 0038) splits month by month into
  forwarded in and out.

### Overview

The *Overview* page is the cost center sheet for a hierarchy node: where the big numbers are,
and from a figure, where they come from.

- **Node:** the reader picks a node, or a single cost center, in the cost center hierarchy
  (ADR 0002), as far as they read it. It starts on the lowest node above every cost center the
  reader reads: an approver's node, the top for a controller.
- **Rows** are the sheet's: account groups with their accounts, summed over the node's cost
  centers, and the total lines at the bottom.
- **Columns** are the sheet's comparison columns and the plan, year totals only, then the
  deviation (plan − reference) and the deviation in percent. A forecast's year is its actuals
  through plus its open months, as on the sheet.
- **Reference:** one of the round's comparison columns, chosen on the page and shared with
  *Deviations*. It starts on the round's first comparison column.
- **Breakdown:** clicking a figure of an account, a group or a total line opens a panel with the
  cost centers that make it up: plan, reference and deviation, largest deviation first, each with
  its status. A cost center opens its sheet.
- **Actions:** the cost centers in the panel carry the Status page's actions for the reader
  (submit, approve, reject, reopen), so a reviewer decides where the amounts are.
- The header shows how many cost centers the totals hold, by status.

### Deviations

The *Deviations* page lists the lines that explain a node's totals, largest first.

- **Rows:** cost center × account with plan, reference, deviation and deviation in percent,
  sorted by the size of the deviation in amount, or in percent with new and dropped lines first.
  One switch shows cost center × account group instead.
- **Filters:** a minimum deviation in amount and in percent, the total line an account is placed
  in, account group, status.
- **New and dropped:** a line with plan and no reference value (blank or 0) is marked *New*, a
  line with a reference and no plan *Dropped*; neither has a percentage. A line blank on both
  sides isn't listed.
- **From a row:** open the sheet at that line, and see and start the line's notes (ADR 0017), so
  a reviewer asks the planner there, with an @mention, and the answer stays with the line.
- **Export:** the list as shown, as an Excel workbook.

### Shared by both pages

- **Favourable or not:** in the sheet's signs a higher figure costs more (credits and revenue
  are negative), so a deviation above the reference is unfavourable and one below it favourable,
  for every line.
- **Rights:** the reads run as the user under row-level security, so every sum holds only what
  the reader may read, and two readers of the same node can see different totals. Both pages say
  so in their hint: the totals are those of the cost centers the reader sees. Personnel costs of
  a small group stay hidden from readers other than HR; a row missing them says so.
- **Every status counts:** not started, in progress, submitted and approved alike; the status
  filter narrows it.
- **Computed in SQL, classified in the domain:** plan and reference are summed per cost center ×
  account over the closure table in one query per page (ADR 0003), under the user's rights. The
  total lines, deviations and percentages come from one pure function in `planlayer.domain`,
  which the sheet uses too.

## Reasons

- **The approval needs it where it happens.** Approving is a decision on amounts. Drafts and
  submissions are only in the app store, not in `planlayer_out`, so a BI tool can't show them
  before the controller publishes. Inside Planlayer the totals sit next to the status, the sheet,
  the notes and the *Approve* button, under the same rights.
- **Total lines by use, not by setting:** forwarding and capacity already know which accounts
  they charge and credit, as for roles (ADR 0019). Nobody maintains a category per account.
- **The sheet for a node:** reviewers and planners read the same rows in the same signs, so a
  figure on the Overview is the sum of the same figure on the sheets. Without months there is
  room for the deviation beside every comparison column; the cost centers behind a figure are one
  click away instead of a tree to expand.
- **Deviations as the drill-down:** an approver wants to know which lines make a node's
  difference. A sorted list with thresholds answers that faster than opening sheets one by one,
  and notes on the line turn a question into a recorded explanation.
- **Year totals:** approvers decide on the year. Months stay on the sheet.

## Consequences

- K-1's open item (a total cost line and the coverage difference) is covered by the sheet's
  total lines.
- Forwardings between two cost centers of one node cancel in its Balance but appear in its Total
  costs twice, once as primary costs on the sender and once as forwarded in on the receiver.
  The plan keeps both sides visible: each forwarding charges and credits accounts of its own
  (ADR 0018), so a node's Forwarded in and Forwarded out lines show what moves inside it.
- Actuals booked on the ERP's own forwarding accounts (in the demo 8800–8820, both sides on the
  same accounts) aren't charge or credit accounts of a forwarding. Placed *by sign* (ADR 0038),
  the sender's negative amounts count as forwarded out and the receivers' as forwarded in.
- The Overview needs no collapsible rows: nodes are picked, and account groups are subtotal
  rows as on the sheet. The Deviations list is flat, largest first.
- The Overview reads every cost center below a node at once, like the Status page; F-09's
  measurement on the `large` dataset covers it.

# 0038: The chart of accounts per module

- **Status:** Accepted
- **Closes:** D-33
- **Date:** 2026-11-28

## Context

Every company's chart of accounts and its structure differ. Planlayer syncs one `account`
dimension with its hierarchies (ADR 0002, ADR 0012), each account typed revenue or cost. Per round
and module, the controller marks accounts not planned and assigns account sets (ADR 0014). Nothing
said which part of the chart a module plans: every synced account, cost of goods sold and balance
sheet accounts included, could be planned on a cost center, and the cost center sheet showed every
account with actuals on it.

ADR 0037's total lines place an account by use: forwarding and capacity know their charge and
credit accounts, and the type says revenue. Accounts the chart books like credits or forwarding
without Planlayer computing them fall through to primary costs: an activity credit account on a
cost center that isn't productive in the round, or the ERP's own forwarding accounts, which book
the sender negative and the receivers positive on the same account.

Later modules plan over the same chart: sales plans revenue, the income statement the whole P&L,
reading the cost center and sales plans over the same accounts.

## Decision

### One chart, a scope of groups per module and round

- The admin syncs the whole chart once. Actuals and `planlayer_out.dim_account` keep one account
  dimension, so modules share accounts without matching them.
- Per round, the controller ticks the account groups (or single accounts) a module plans, on the
  setup page's *Accounts* tab. With none ticked the module plans the whole chart, as before.
- Cost center planning plans the leaves below the ticked groups. Accounts written by a calculation
  (activity credits of a productive cost center, forwarding charges and credits, personnel costs)
  belong to it wherever they sit.
- Accounts not planned and account sets narrow the module's accounts further, as they did the
  whole chart.
- The groups are carried into a new round with the accounts (ADR 0014).

### Accounts outside the module

- **Not on the sheet:** an account outside the module's groups isn't shown, its actuals included,
  and isn't offered to add.
- **No plan values:** the lock trigger refuses plan values on it, as it does outside an account
  set. Ticking groups that leave existing plan values outside clears them, as for account sets;
  in an open round the controller confirms it first (ADR 0014, *Clearing plan values*).
- **Not published:** a forecast publishes the actuals of its closed months on the module's
  accounts only, so its plan and actual months cover the same accounts.
- Actuals stay synced; another module may plan the account.

### Total lines: by use, then a setting, then the type

Each account on a cost center is placed in one of ADR 0037's lines:

1. **By use:** credited by the cost center's capacity planning → activity credits; a forwarding's
   charge account → forwarded in; its credit account → forwarded out.
2. **By the controller's setting** on the account or the nearest group above it: primary costs,
   forwarded in, forwarded out, activity credits, revenue, or *forwarding, by sign*.
3. **By type:** revenue → revenue; every other account → primary costs.

- *Forwarding, by sign* is for accounts booked on both sides: a positive amount counts as
  forwarded in, a negative one as forwarded out, month by month. A chart that books the two sides
  on two accounts places one in forwarded in and the other in forwarded out.
- The settings are per round and module, carried over with the groups.
- Use wins over a setting: forwarding and capacity know what they write.

### Signs on the sheet

Accounts placed in forwarded out, activity credits or revenue are stored natural-positive (T-7)
and shown negative, as credits were before; a planner types them as shown. Group subtotals and the
total lines then add up to what the cost center carries. An account placed by sign is shown as
booked.

## Reasons

- **One chart:** the income statement reads cost center and sales plans over the same accounts.
  A source per module would need accounts delivered twice to be matched, and mapped between
  modules.
- **Groups, not accounts:** charts grow; a new account under a ticked group is planned without a
  setting. Single accounts can still be ticked where a group is too coarse.
- **Per round:** a round tries a changed scope without touching earlier rounds, and account sets
  and accounts not planned already work per round.
- **Hidden, not read only:** an account another module plans isn't the cost center's business.
  Accounts not planned stay visible because they belong to the module and their actuals count in
  its totals.
- **A setting only where use doesn't say:** nobody maintains a category per account. The setting
  covers what the chart books by hand or on shared accounts.
- **By sign:** the ERP's forwarding accounts carry both sides; their sign is the only thing that
  tells the sender from the receivers.

## Consequences

- New app store tables `module_account` and `account_total_line`; the lock trigger of
  `fact_cost_center` checks the module's accounts.
- The demo's rounds plan OPEX, DA and ALLOC, with CREDITS placed in activity credits and FORWARDED
  by sign. Cost of goods sold and revenue are left to a later income statement module.
- The setup page's *Accounts* tab gains an *Included* column for the groups, shown once the
  controller chooses groups instead of the whole chart, and a *Counts in* column for the total
  line, showing what an account inherits from its group.
- Published signs (ADR 0019) keep their roles by use and type; the setting places accounts in the
  sheet's total lines, not in `amount_signed`.
- Sales planning and the income statement tick their own groups over the same chart.

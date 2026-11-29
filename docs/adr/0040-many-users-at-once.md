# 0040: Many users at once: scoped recomputes, role checks once, ordered locks, workers

- **Status:** Accepted
- **Closes:** F-09
- **Date:** 2026-11-29

## Context

Planning rounds have their busy days: twenty people typing, pasting, changing positions and pay,
while controllers watch the Overview. The server is one container (ADR 0031), the database the
customer's Postgres. Row-level security is evaluated per statement (ADR 0009).

A load test (`tools/loadtest/`) simulates that day on the `large` test data: 1,241 cost
centers, 263 users (250 planners owning the cost centers between them, deputies, approvers,
viewers), 11,245 positions, 5.6 million actual cells. Twenty sessions act for five minutes,
each request with a 40 ms network round trip; two of them share a cost center. At the end every
value the server confirmed must still be stored.

Measured that way, the app as it was answered a typed cell in 3.5 s (median), a position save
in 21 s and the Overview of the whole company in 14 s; lock waits reached 28 s, close to the
30 s lock timeout; the single server process used a whole CPU core throughout. No confirmed
value was lost. On their own, without load, a cell edit took 190 ms, a position save 2.1 s and
the Overview 6.6 s: the edits waited for the rest.

## Decision

- **Personnel costs per touched cost center:** a save recomputes the cost centers it touches
  (the positions' own and the cost centers they are charged to; a change that removes or moves a
  charge adds the old one), not the round. A position's costs depend only on the position and
  the round's rules and are summed on the cost center charged, so this gives what a full
  recompute gives. Rules, the salary upload, setup and taking every cost center's staff from HR
  still recompute the round. The round's advisory lock stays; it is now held for milliseconds.
- **Role checks once per statement:** read policies wrap their role functions in a scalar
  subquery, which Postgres evaluates once, and the read policy on plan values and actuals asks
  first whether the user reads every cost center (`reads_every_cost_center()`: an active
  controller or viewer, the access view's first branch). Migration 0009; the rules are the same.
- **The Overview summed in the database:** a line's placement, and so its sign and total line,
  depends on its account and on whether its cost center is productive. The Overview reads its
  columns grouped by those two instead of by cost center. Deviations and the breakdown keep the
  per cost center values they list; the projection column extrapolates each cost center before
  any sum, as extrapolating is not additive.
- **One lock order:** a request that locks plan values first locks the status rows of the cost
  centers it may write, in the order of their ids (`workflow.lock_status`): planning edits and
  undo, the personnel and forwarding recomputes, capacity credits. Every write of plan values
  takes these rows anyway (the lock trigger), but only when it writes.
- **Busy instead of an error:** a deadlock Postgres breaks is answered like a lock timeout, 503
  "busy, nothing was changed" (the timeouts: `docs/install.md`, *Load*).
- **Round-wide writes in chunks:** a statement takes at most 65,535 parameters; the round-wide
  writes (personnel and forwarding recomputes, the member sync, the round's members, a setup
  save's clearing) split their rows to fit (`store.bulk.chunked`), in the same transaction.
- **Worker processes:** `planlayer serve` starts `PLANLAYER_WORKERS` processes, 2 by default.
  The setup code for the first admin is issued once, by the command, before the workers start.

## Reasons

- **What the recompute covers:** a single position save changes one or two cost centers; the
  round-wide recompute computed all 11,245 positions (2.1 s) under one lock, and saves queued
  behind each other. Scoped, it takes about 115 ms on `large`. A test checks after each kind of
  save (charging away and back, a planner changing a charged position, deleting one) that a
  full recompute would change nothing.
- **Role checks:** a policy calling `writes_as_hr()` paid for it on every row. The access view
  itself is cheap (3.7 ms for every user and cost center); what cost was its list of cost
  centers steering the plan: a controller's whole-company read fetched a million actual cells
  one by one through the cost center index (3.1 s) instead of a bitmap scan (0.8 s).
- **Overview sums:** Python added up 189,000 cost center x account rows per request; grouped in
  the database, a few hundred arrive. A test compares the folded Overview with the one summed
  per cost center, credited lines included.
- **Lock order:** under load a planner's edit (values, then status) and HR's pay save on the
  same cost center (status, then values) deadlocked. Taken first and in one order, the second
  request waits instead.
- **Workers:** a review page over the whole company still takes about a second of CPU; in one
  process, every other request waits for it. Two processes keep typing responsive while a
  controller reads. More are a setting away; each brings its own connections.

## Consequences

- Measured again (two workers, all of the above): a typed cell 283 ms (median), a position
  save 445 ms, a pay save 351 ms, the Overview 1.2 s, the longest lock wait 2.4 s, no errors,
  no confirmed value lost, and 2,093 requests in five minutes instead of 859. With 1 ms added to
  every SQL statement, as for a database across a network, a typed cell took 431 ms.
- At five times the pace (an action every 0.3 s, controllers reloading whole-company pages
  continuously) the server saturates: a typed cell 2.4 s, Deviations 13 s, but no errors, no
  busy answers and no lost values.
- The server holds up to `PLANLAYER_WORKERS` x `PLANLAYER_DB_CONNECTIONS` connections, 30 by
  default; `docs/install.md` says so.
- Open: Deviations over the whole company (3 s alone, 74,000 lines), the Overview of a forecast
  with a projection column (7 s on `large`: each cost center's months extrapolated in Python),
  and the statements per edit (about 80 with the grid it returns), which a distant database
  multiplies.

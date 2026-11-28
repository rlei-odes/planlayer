# 0039: Scheduled jobs: the sync and the backup at set times

- **Status:** Accepted
- **Closes:** D-24
- **Date:** 2026-11-28

## Context

The scope promises syncs on a schedule and a scheduled backup built in. Both ran only on demand
in the app or from the host's scheduler (`planlayer sync`, `planlayer backup`, ADR 0032). An
installation is one container running one server process, next to the customer's Postgres
(T-14, ADR 0031); a job runner that needs another service (Redis, a worker container) doesn't
fit it.

A sync shows a preview and asks before it applies what needs a person: problems in the source,
matches that let the source take over a manual member, and a fiscal year the source no longer
delivers actuals for, which the sync would empty. Nobody answers when a schedule runs it.

## Decision

- **Jobs:** the sync and the backup. Each has one schedule (`job_schedule`): on or off, every day
  or on weekdays, at a time of day in an IANA time zone. The admin sets them on the Settings
  page (*Schedules*); the page saves the browser's time zone with the time.
- **Runner:** a thread in the server process checks every 30 seconds which enabled job is due,
  and runs due jobs one after the other. `PLANLAYER_SCHEDULER=false` turns it off for a server
  that leaves the jobs to another one. No queue and no new dependency.
- **Once per due time:** a schedule keeps the due time it last claimed (`last_due`). A runner
  claims a due time by moving it forward in its own transaction, conditional on the value it
  read, and runs the job only if that update took. Several servers, or a restart during a check,
  never run a due time twice. Saving a schedule claims the latest due time that has passed, so
  the first run is the next one. A due time missed while no server ran runs once, at the next
  check.
- **Unattended sync:** the default window of years, as a sync from the page without a filter.
  It applies the plan only when the plan has nothing a person would be asked about (problems,
  the preview's warnings, matches, a year it would empty); otherwise it stops, writes nothing,
  and records the reasons. It never confirms a match or empties a year.
- **One sync at a time:** a sync's writing transaction takes an advisory lock keyed by the app
  schema and refuses when another sync holds it ("another sync is running"). This holds for the
  page, the command line and the schedule alike.
- **Runs:** every scheduled run is recorded (`job_run`): due time, start, end, and its outcome:
  *done*, *stopped* (the sync's reasons, or another sync running) or *failed* (the error's type
  and first line; the traceback goes to the server log). A run without an outcome after 12
  hours is marked failed, *did not finish*. Jobs write as the system user (ADR 0009).
- **Telling someone:** Home shows a task while the latest scheduled run of an enabled job
  stopped or failed: to admins for both jobs, and to controllers, who may sync, for the sync. A
  later run that is done ends it; for the sync, so does a sync run by hand.
- **Backup:** the backup job needs the backup role and directory (ADR 0032); without them the
  schedule can't be switched on.

## Reasons

- **A thread, not a queue:** two jobs a day don't need a queue. The claim in Postgres gives what
  a queue would add for them, exactly one run per due time across servers, with two small
  tables.
- **Stop rather than apply what's safe:** a sync that skips a match or a year would leave master
  data and actuals in a state no person chose and that is hard to reason about. Stopping keeps
  the scheduled sync exactly as safe as one run from the page, and the reasons say what to
  decide there.
- **Lock keyed by schema:** advisory locks are per database; installations or test runs in other
  schemas of the same database must not refuse each other's syncs.
- **The browser's time zone:** an admin sets "06:00" meaning their own morning, and the server
  often runs in UTC. A schedule stays at 06:00 local time across summer time.
- **Failures on Home:** the app sends no e-mail. A stopped job nobody sees is worse than none,
  because people assume the actuals are current.

## Consequences

- The host scheduler is no longer needed for the daily backup; it still works, as does
  `planlayer sync` from cron, under the same lock.
- A sync started on the page while another runs is refused with a message instead of both
  writing.
- A scheduled job runs in the server process: a long sync uses a database connection and a
  thread of the server while it runs, and a server stopped mid-job rolls the job's transaction
  back.
- Background syncs with real progress for the page (E-01), exports and large spreads, the
  pruning of logs (E-14) and the PDF set on round close (P-4) can use the same runner as further
  jobs; each is decided with its item.
- Runs are kept; with two jobs a day they grow slowly, and E-14's retention covers them.

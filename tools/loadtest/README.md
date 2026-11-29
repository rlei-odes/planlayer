# Load test

Simulated users working on a Planlayer server at the same time, as on a planning day: planners
type and paste on their sheets (two sessions share one cost center), change positions, HR saves
pay, controllers and viewers read Status, Overview and Deviations. Every request waits a
simulated network round trip; the server can add a delay to every SQL statement, as a database
across a network does. At the end, every value the server confirmed must still be stored.
Results and what followed from them: [ADR 0040](../../docs/adr/0040-many-users-at-once.md).

The scripts run in the backend's environment (`httpx2` is its dev dependency) and against an
app store of their own, never a real one.

## Setting up

1. Schemas of their own, owned by the app role, e.g. `load_app` and `load_out`, and the app role
   allowed to read the `large` warehouse (`tools/gen_testdata`, `--variant large`).
2. The test's settings: `PLANLAYER_APP_SCHEMA=load_app`, `PLANLAYER_OUTPUT_SCHEMA=load_out`,
   `PLANLAYER_SOURCE_SCHEMA=large_gold`, `PLANLAYER_DEMO=true`, `PLANLAYER_SCHEDULER=false`, the
   connection URLs and a pay key.
3. From `backend/`, with those settings in the environment:

   ```
   uv run planlayer migrate --without-backup
   uv run planlayer seed-demo                      # about 45 min on large
   uv run python ../tools/loadtest/prepare.py      # 250 planners own the cost centers
   ```

   A snapshot of the two schemas (`pg_dump -n load_app -n load_out -Fc`) lets each run start
   from the same state: drop the schemas, restore, `planlayer migrate`.

## Running

```
uv run python ../tools/loadtest/serve.py --port 8100 --db-rtt-ms 0 &
uv run python ../tools/loadtest/run.py --planners 14 --shared 1 --hr 2 --readers 3 \
    --minutes 5 --think 2 --rtt-ms 40 --out result.json
```

`run.py` prints per kind of request the count, conflicts (409), busy answers (503), errors and
response times (median, 95th percentile, maximum, network included); the lock waits sampled
from `pg_stat_activity` (`--admin-url`, a superuser); and the check of confirmed values.
`--think` is the pause between a user's actions; `--workers` on `serve.py` overrides
`PLANLAYER_WORKERS`.

# Installing Planlayer

Planlayer is one container image, `ghcr.io/rlei-odes/planlayer`, for amd64 and arm64. It needs
Postgres 18 for its app store: the company's own, or one bundled in the compose file. The
decisions behind this are in [ADR 0031](adr/0031-deployment-shape.md) (deployment) and
[ADR 0032](adr/0032-backup-and-restore.md) (backups).

## Try it: the demo

The Nordwerk test company, a fictional manufacturer, in its Budget 2027 and a 6+6 forecast, with
users to log in as, from one file:

```
curl -fsSLO https://raw.githubusercontent.com/rlei-odes/planlayer/main/deploy/demo/compose.yaml
docker compose up -d
```

Open http://localhost:8000 after about a minute (the first start generates the test warehouse
and fills the rounds). The budget is partly planned: entry forms with a seasonality profile,
capacity hours, positions with personnel costs released by HR, cost forwarding, investments,
notes, item lists, a proposed transfer, sales planned by customer and business line, and the
approved cost centers and sales published. The forecast has actuals through June and the budget's
values and sales in the open months. The login lists the users; anyone logs in as anyone without a password,
so the demo stays on localhost. `docker compose down -v` removes it with its data.

The demo listens on `127.0.0.1:8000`, so only the machine it runs on reaches it. To open it from
other machines, change the `app` service's port in `compose.yaml` to `0.0.0.0:8000:8000` (every
network interface) or to one interface's address, then `docker compose up -d` again. Everyone who
reaches that port can log in as anyone.

## Production

### 1. Files

In a directory of its own on the server (e.g. `/opt/planlayer`):

```
curl -fsSLO https://raw.githubusercontent.com/rlei-odes/planlayer/main/deploy/compose.yaml
curl -fsSL -o planlayer.env https://raw.githubusercontent.com/rlei-odes/planlayer/main/deploy/planlayer.env.example
curl -fsSL -o .env https://raw.githubusercontent.com/rlei-odes/planlayer/main/deploy/.env.example
chmod 600 planlayer.env .env
```

`planlayer.env` holds Planlayer's settings and is read by the container. `.env` holds what the
compose file itself needs: the image version, the address it listens on, and the bundled
Postgres's superuser password. Passwords: letters and digits only (`openssl rand -hex 24`), as
they stand inside URLs.

Salaries and the login's client secret are encrypted with a key of the installation's own
([ADR 0029](adr/0029-pay-encryption-at-rest.md)). Make it and put it in `planlayer.env` as
`PLANLAYER_PAY_KEY`. The key is 32 random bytes in base64:

```
openssl rand -base64 32
```

On a host without `openssl`, the image makes one:

```
docker compose run --rm --no-deps app planlayer new-pay-key
```

Keep a copy where only those who may read pay reach it (HR's password manager), apart from the
backups: once the app runs, an HR user takes the copy on their Home page and confirms it there. The database never sees the key, so a DBA or a backup can't read salaries; without
the key, Planlayer can't either. A lost key loses the salaries typed in Planlayer: those from the
source or HR's upload come back with the next sync or upload.

### 2a. With the bundled Postgres

For a company without a Postgres of its own. In `.env`, set `POSTGRES_PASSWORD`. In
`planlayer.env`, replace each `<password>` with a new one (the app role's and the backup role's
must differ); keep host `db`. Then:

```
docker compose --profile postgres up -d
```

At the first start, `db-init` creates the database `planlayer` with the install script: the
app role and the backup role with the passwords from their URLs, the schemas `planlayer_app` and
`planlayer_out`. It does nothing on later starts. Always start with `--profile postgres`, or set
`COMPOSE_PROFILES=postgres` in `.env`.

The source views (master data and actuals) are in the company's warehouse: set
`PLANLAYER_SOURCE_DATABASE_URL` to it, with a role its DBA has given read access to the views
(`GRANT USAGE ON SCHEMA`, `GRANT SELECT ON ALL TABLES IN SCHEMA`) and nothing else. The published output goes into
the bundled database unless `PLANLAYER_OUTPUT_DATABASE_URL` points elsewhere.

### 2b. With the company's own Postgres

The DBA reviews and runs [deploy/sql/install.sql](../deploy/sql/install.sql) as a superuser (or
a role with `CREATEROLE` and `CREATE` on the databases involved). It creates the roles and
schemas; Planlayer never does. For example, the app store in its own database and the output
next to the warehouse's views:

```
psql -v app_db=planlayer -v output_db=dwh -v source_db=dwh -v source_schema=gold \
     -v app_password='…' -v source_password='…' -v backup_password='…' -f install.sql
```

| Variable | Default | |
|---|---|---|
| `app_db` | | the app store's database (exists already) |
| `output_db`, `source_db` | `app_db` | |
| `source_schema` | | the views Planlayer reads; unset when the warehouse is on another server and its DBA grants there |
| `app_schema`, `output_schema` | `planlayer_app`, `planlayer_out` | |
| `app_role`, `app_password` | `planlayer` | the role Planlayer connects as |
| `bi_role` | `planlayer_bi` | group role for BI tools reading the output: grant it to their users |
| `backup_role`, `backup_password` | `planlayer_backup` | the backup role; unset password: none (no backups by Planlayer) |
| `source_role`, `source_password` | `planlayer_source` | the role that reads the source views, for `PLANLAYER_SOURCE_DATABASE_URL`; the password is required with `source_schema` |

The source role reads the source views and nothing of Planlayer's. The queries an admin writes on
the *Master data* page run as it: on a connection that could also use Planlayer's own schemas, a
query could read the app store, and past row-level security, so Planlayer runs none there and
the page says why. An installation set up before the source role existed creates it as above
(`CREATE ROLE`, then the `GRANT`s of the script's source part) and sets
`PLANLAYER_SOURCE_DATABASE_URL` to it.

Whoever writes those queries reads what the source role reads, pay included: the query preview
hides columns named or mapped as pay, but a query names its columns itself. Grant the source role
no view that holds salaries unless the sync takes them from the source (*Salaries from the
source* on the staff dataset, ADR 0025); otherwise HR uploads them and the source needn't hold
them.

`backup_role` has `BYPASSRLS`, which requires a superuser (or a `CREATEROLE` role that already
has `BYPASSRLS`): Planlayer's own role is held to its row-level security, so only such a role
can back up every row. It reads and nothing else.

Planlayer doesn't start when row-level security wouldn't apply to it: its URL names a superuser
or a role with `BYPASSRLS` (the backup role's, say), or a table's security is switched off. The
log names what it found. Give `PLANLAYER_APP_DATABASE_URL` the app role the script creates.

#### Managed Postgres (Azure, AWS RDS, Google Cloud SQL)

Planlayer needs Postgres 18 and no Postgres extensions. Managed Postgres services do not grant
true `SUPERUSER` access; their admin roles (`azure_pg_admin` on Azure Database for PostgreSQL
Flexible Server, `rds_superuser` on AWS RDS, `cloudsqlsuperuser` on Google Cloud SQL) have
`CREATEROLE` and `CREATEDB`. `install.sql` grants the new app role to `CURRENT_USER` so schema
ownership and default privileges succeed under Postgres 16+ `CREATEROLE` rules.

- **Backups and `BYPASSRLS`:** AWS RDS and Google Cloud SQL withhold `BYPASSRLS` from customer
  admin roles (on Azure Flexible Server, check whether your admin role has `BYPASSRLS` before
  passing `backup_password`). Where the admin role cannot grant `BYPASSRLS`, omit
  `-v backup_password` when running `install.sql`, leave `PLANLAYER_BACKUP_DATABASE_URL` unset
  in `planlayer.env`, disable the daily *Backup* job on *Settings* → *Schedules*, and rely on
  the provider's automated backups and point-in-time recovery (which capture every row
  independently of row-level security). Before upgrading to an image with schema migrations,
  take a snapshot or backup at the provider and run
  `docker compose run --rm app planlayer migrate --without-backup` before `docker compose up -d`.
- **TLS:** Managed services usually require TLS; append `?sslmode=require` (or
  `?sslmode=verify-full&sslrootcert=…`) to each `PLANLAYER_*_DATABASE_URL`, or set `PGSSLMODE`
  (and `PGSSLROOTCERT`), which `pg_dump` and `pg_restore` also inherit.
- **Connection poolers:** Connect directly to Postgres rather than through transaction-mode
  PgBouncer: Planlayer pools per worker (`PLANLAYER_DB_CONNECTIONS`) and sets `lock_timeout` and
  `statement_timeout` as connection options.

Then set the URLs in `planlayer.env` to the company's servers, and:

```
docker compose up -d
```

### 3. HTTPS and the first admin

The container listens on `127.0.0.1:8000` (`PLANLAYER_LISTEN` in `.env`), so only the server
itself reaches it. A reverse proxy on another machine needs `0.0.0.0:8000` there, or the address
of the interface it connects to. Put the company's
reverse proxy in front of it with HTTPS (session cookies are `Secure` in production), and set
`PLANLAYER_PUBLIC_URL` to the address users open. A proxy that changes the `Host` header needs
it for the OpenID Connect callback, and for writes: the API takes them only from the page's own
address (the browser's `Sec-Fetch-Site`, else its `Origin`: against this address, scheme
included, or without it against the `Host` header), so a page on a sibling subdomain can't act
with a user's session.

At the first start the log shows a setup code:

```
docker compose logs app | grep "Setup code"
```

The login page takes it to create the first admin, a local account. Home then lists what the
installation still needs (connections, login, users and roles, the first sync, schedules, the
pay key's copy), each linked to its page; the schedules and the pay key are optional and can
wait. The login provider: [login.md](login.md).

## Settings

The container reads its settings from environment variables, in `planlayer.env`:

| Variable | Meaning |
|---|---|
| `PLANLAYER_APP_DATABASE_URL` | App store connection (required) |
| `PLANLAYER_SOURCE_DATABASE_URL` | Source views connection, as a role that reads only the source (default: app store's, on which no query runs when it can use Planlayer's schemas) |
| `PLANLAYER_OUTPUT_DATABASE_URL` | Published output connection (default: app store) |
| `PLANLAYER_APP_SCHEMA`, `PLANLAYER_OUTPUT_SCHEMA` | Schema names (default `planlayer_app`, `planlayer_out`) |
| `PLANLAYER_PAY_KEY` | Key that encrypts pay and the OIDC client secret ([ADR 0029](adr/0029-pay-encryption-at-rest.md)) |
| `PLANLAYER_PUBLIC_URL` | The address users open, e.g. `https://plan.example.com` (default: each request's) |
| `PLANLAYER_TRUSTED_PROXIES` | The reverse proxy's address (IPs or networks, comma-separated): its `X-Forwarded-For` then names each user's address, so the limit on failed logins counts per user's address instead of per proxy (default `127.0.0.1`) |
| `PLANLAYER_DEMO` | `true` for a demo installation: log in as any user without a password |
| `PLANLAYER_BACKUP_DATABASE_URL`, `PLANLAYER_BACKUP_DIR`, `PLANLAYER_BACKUP_KEEP` | Backups of the app store ([Backups](#backups), [ADR 0032](adr/0032-backup-and-restore.md)) |
| `PLANLAYER_SCHEDULER` | `false` leaves the scheduled sync and backup to another server ([ADR 0039](adr/0039-scheduled-jobs.md)) |
| `PLANLAYER_WORKERS` | Server processes (default 2) ([Load](#load)) |
| `PLANLAYER_DB_CONNECTIONS`, `PLANLAYER_DB_LOCK_TIMEOUT`, `PLANLAYER_DB_STATEMENT_TIMEOUT` | Each server process's app store connections (default 15) and how many seconds a statement may wait for a lock (30) or run (300) before it is cancelled and the request refused as busy; `0`: no limit ([Load](#load)) |
| `PLANLAYER_UPDATE_CHECK` | `false` turns off the admins' notice of a new release |
| `PLANLAYER_LOGIN_*`, `PLANLAYER_OIDC_CLIENT_SECRET` | The login provider, instead of the Settings page ([login.md](login.md)) |

URLs use the form `postgresql+psycopg://user:password@host:5432/database`.

## Backups

`planlayer backup` writes `planlayer-<time>-<revision>.dump` into the `backups` volume and keeps
the newest 14 (`PLANLAYER_BACKUP_KEEP`). Planlayer takes one before every upgrade by itself.
Schedule the daily one on the Settings page, *Schedules*, where the latest runs are listed; the
sync can be scheduled there too. Or schedule it on the host, e.g. with cron (`crontab -e` as a
user in the `docker` group):

```
15 2 * * * cd /opt/planlayer && docker compose exec -T app planlayer backup >> backup.log 2>&1
```

The volume is on the same server as the database, so copy the backups elsewhere too:

```
docker compose cp app:/backups ./backups-copy
```

or point your backup tool (restic, borg, the VM's snapshots) at the volume's directory
(`docker volume inspect planlayer_backups`).

Salaries in the backups are encrypted with `PLANLAYER_PAY_KEY`. A restore with another key, or
none, gets everything back but pay: keep the key, and apart from the backups.

## Load

The server runs two processes (`PLANLAYER_WORKERS`), so a long request, such as the Overview of
the whole company, doesn't hold up everyone else's. Each process opens at most 15 connections to
the app store (`PLANLAYER_DB_CONNECTIONS`), keeping five open while idle: 30 in all by default.
Postgres must allow them, next to the backup's and those of other applications on the same
server (`max_connections`, 100 by default). For many users at once, more workers help as long as
the host has CPU cores for them.

An overloaded database refuses requests rather than holding them without end. A statement that
waits more than 30 seconds for a lock (`PLANLAYER_DB_LOCK_TIMEOUT`) or runs more than 300
(`PLANLAYER_DB_STATEMENT_TIMEOUT`) is cancelled, and so is a request that finds no free
connection within 30 seconds, or one Postgres rolls back to break a deadlock. Its transaction is
rolled back, so it changes nothing, and the user sees that the server is busy and is asked to try
again. The log names each such request (`cancelled by the database`, `found no free database
connection`). `0` turns a timeout off. The CLI and migrations run without these limits.

Twenty people planning at once on 1,241 cost centers were measured with `tools/loadtest/`
([ADR 0040](adr/0040-many-users-at-once.md)).

## Logs

Planlayer logs to standard output: `docker compose logs app`. The shipped compose files rotate
every container's log at 10 MB, keeping five files, so logs can't fill the disk. Nothing to set.

Running the image another way, set rotation there:

- **Docker without the compose file:** `docker run --log-opt max-size=10m --log-opt max-file=5 …`,
  or for every container in `/etc/docker/daemon.json`, then restart Docker:

  ```json
  { "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "5" } }
  ```

- **Podman:** `--log-opt max-size=10m`, or `log_size_max` in `containers.conf`.
- **Kubernetes:** the kubelet rotates container logs (`containerLogMaxSize`,
  `containerLogMaxFiles`).

## Checking the data

The *Checks* page (admins and controllers) shows the rules the app store's data keeps: one value
per cell, every member placed in its hierarchies without circles, the hierarchy's paths stored as
they are, plan values only in a round's open months, and personnel costs, forwarded values,
capacity credits and the FTE and headcount from positions as a recompute gives them. For each rule it lists what breaks it and what to do about it. The checks
run every day at 05:00 UTC (Settings, *Schedules*); a run that finds problems shows on Home for
admins and controllers. *Run checks* runs them at once, and so does
`docker compose exec app planlayer check`, which exits with 1 if a rule is broken.

A run changes nothing, but holds a round's locks while it recomputes, as a save would: on a large
installation, schedule it outside working hours (about 5 seconds for 1,241 cost centers).

## Upgrades

Admins see a notice in Planlayer when a newer release is out. Upgrade between planning rounds:
during a round, only for a patch that fixes something planners can't work without; after it,
any release, a major included. Only the newest release receives patches.

To upgrade, on the server, in the directory with `compose.yaml`:

1. Read the release notes: https://github.com/rlei-odes/planlayer/releases
2. For a new minor version (0.5 → 0.6), set it in `.env`: `PLANLAYER_VERSION=0.6`. A patch
   release (0.5.1 → 0.5.2) needs no change: `0.5` always means its latest patch.
3. Pull and restart:

   ```
   docker compose pull
   docker compose up -d
   ```

4. Check: `docker compose logs app` shows the backup and the migrations; the version is at the
   bottom of Planlayer's sidebar.

At start, the container backs up the app store when its schema is older than the image, then
migrates it (`planlayer migrate`), then serves. Without backup settings it refuses to upgrade
in production: set them, or run `docker compose run --rm app planlayer migrate --without-backup`
once on purpose.

The notice asks GitHub for the latest release, from the server, at most twice a day. A server
without outbound access sets `PLANLAYER_UPDATE_CHECK=false` in `planlayer.env`.

### Rolling back

Migrations only go forward. To return to the previous version, restore the backup taken before
the upgrade (its name carries the revision it was taken at) with the previous image:

```
docker compose stop app
```

The DBA empties the app schema (with the bundled Postgres: `docker compose exec db psql -U
postgres -d planlayer`):

```sql
DROP SCHEMA planlayer_app CASCADE;
CREATE SCHEMA planlayer_app AUTHORIZATION planlayer;
REVOKE ALL ON SCHEMA planlayer_app FROM PUBLIC;
```

Then, with `PLANLAYER_VERSION` set back to the previous version in `.env`:

```
docker compose run --rm app planlayer restore /backups/planlayer-20261121T020000Z-0001.dump
docker compose up -d
```

`planlayer restore` loads the backup into the empty schema, grants the backup role its read
access again, runs the migrations up to the image's version, and republishes the output.
Whatever was entered after the backup is lost.

### Moving to another server

Run the install script there (the same schema names), copy a backup over, and run `planlayer
restore` against the new database, with the same `PLANLAYER_PAY_KEY`. Its roles may have other
names than the old ones.

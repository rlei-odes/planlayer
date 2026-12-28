<p align="center">
  <img src="docs/assets/logo.svg" alt="Planlayer logo" width="96" height="96">
</p>

<h1 align="center">Planlayer</h1>

<p align="center">
  <strong>Budgeting and forecasting for companies that have outgrown their Excel files,<br>
  on the Postgres they already run.</strong>
</p>

<p align="center">
  <a href="https://github.com/rlei-odes/planlayer/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/rlei-odes/planlayer?style=flat-square&color=2446a8"></a>
  <a href="https://github.com/rlei-odes/planlayer/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/rlei-odes/planlayer/ci.yml?branch=main&style=flat-square&label=CI"></a>
  <a href="LICENSE"><img alt="Licence: Apache 2.0" src="https://img.shields.io/badge/licence-Apache%202.0-2446a8?style=flat-square"></a>
  <a href="https://github.com/postgres/postgres"><img alt="Postgres 18 or newer" src="https://img.shields.io/badge/Postgres-18%2B-336791?style=flat-square&logo=postgresql&logoColor=white"></a>
  <a href="https://github.com/rlei-odes/planlayer/pkgs/container/planlayer"><img alt="Container image for amd64 and arm64" src="https://img.shields.io/badge/image-amd64%20%7C%20arm64-2446a8?style=flat-square&logo=docker&logoColor=white"></a>
  <a href="#install"><img alt="Self-hosted" src="https://img.shields.io/badge/self--hosted-yes-2e7d32?style=flat-square"></a>
</p>

<p align="center">
  <a href="https://planlayer.app">Website</a> ·
  <a href="#demo">Demo</a> ·
  <a href="#install">Install</a> ·
  <a href="#features">Features</a> ·
  <a href="docs/scope.md">Scope</a>
</p>

![Planlayer: budgeting and forecasting on your own data warehouse, with the planning grid of a cost center in Budget 2027](docs/assets/og.png)

Planlayer is an open-source, self-hosted planning app. Cost center owners plan in an Excel-like
grid next to their actuals, controllers run the round from setup to approval, and the result lands
as plain, documented tables in the warehouse, where any BI tool reads it. Strategic initiatives and
goals show what the money is for.

## Features

### Planning

- A grid for one cost center at a time: paste from Excel, fill-drag, keyboard flow, undo and redo,
  subtotals, actuals and other versions in comparison columns.
- Spreading that ties exactly to the total you enter: evenly, by a seasonality profile, or in
  proportion to last year's actuals or another version.
- Budgets planned by month or year, forecasts by quarter, with the closed months showing actuals.
- Notes with replies, @mentions and tasks on any line; item lists for lines planned item by item.

### Running the round

- A setup page that composes a round from modules, entry forms per account group and account sets
  per cost center, with a live preview of the sheet planners will get.
- New rounds carried over from an earlier one, plan values optionally with an uplift.
- Submit, approve, reject and reopen per cost center; a status page that rolls progress up the
  hierarchy; locks enforced by the database.

### Modules

- **Capacity:** work centers, activity types and hourly rates. Activity absorption credits the
  cost center with its planned hours at their rates.
- **Cost forwarding:** a cost center's costs passed on in full or as a fixed amount by shares, or
  at a rate per unit (m², PCs, licences), with the over- or under-coverage shown. Forwardings run
  in steps (step-down), so a service cost center passes on what it received with its own costs.
- **Workforce:** FTE, headcount or positions, with HR's people as the starting point, and personnel
  costs from salaries, raises, bonuses and contributions. Pay is read only by HR and the owner,
  and encrypted at rest.
- **Capex:** investments and large projects, confirmations by the approver, cash-out schedules.
- **Sales:** sales and order intake per entity, by business line, customer, product or country,
  with prospects and new customers; submitted and approved per entity.

### Strategic initiatives and goals

- Strategic initiatives across years, each year's goals of the entities and of the cost centers
  beneath them, strategic or operative, contributing to initiatives with a weight.
- Investments linked to the goal they serve, so every initiative shows the money behind it, and
  a goal without money stands out.
- Key results, measured against a target or estimated in percent, and check-ins that keep each
  goal's progress through the year.
- One page with every goal as a chevron by level; pick an initiative to see what serves it.
  Exported as slides in Planlayer's design or as Markdown.
- Into the next year, open goals and investments are kept or closed by those responsible.

### Data in and out

- Master data, hierarchies and actuals synced from your Postgres views, after a preview of what
  changes. Without a source, the controller enters master data by hand.
- Publishing into a schema of its own (`planlayer_out`), after a preview of the rows it adds,
  changes and removes. The same data downloads as CSV or Parquet.

### Built for controllers and CFOs

IT sets it up once:

- **One container**, signed images for amd64 and arm64, migrations with a backup first, built-in
  scheduled backups.
- **The company's Postgres**, where row-level security, the audit log and locks live, not only
  in the app.
- **The company's login** through OpenID Connect (Microsoft Entra ID, Okta, Google Workspace,
  Keycloak) or LDAP (Active Directory, OpenLDAP).
- **A connection to the warehouse** and a schedule for the sync.

From then on, finance runs it in the app: the controller sets up the rounds, assigns approvers
and deputies, follows the workflow and publishes, without a ticket to IT.

Planned next: plan reports as PDF, access for AI assistants through MCP
([BACKLOG.md](BACKLOG.md)). Out of scope: consolidation, FX translation, balance sheet planning
and multi-tenant hosting ([docs/scope.md](docs/scope.md)).

## Demo

One file, one command:

```
curl -fsSLO https://raw.githubusercontent.com/rlei-odes/planlayer/main/deploy/demo/compose.yaml
docker compose up -d
```

Then open http://localhost:8000: Nordwerk Industrietechnik, a fictional manufacturer, in its
Budget 2027 and a 6+6 forecast. Plans are begun and some approved and published; there are
capacity hours, positions with personnel costs, cost forwarding, investments, sales, goals,
notes and item lists. Log in as any of its users (controller, owners, approvers, HR), no password needed.

## Install

A production installation is three steps, described in full in [docs/install.md](docs/install.md):

1. **Database.** The DBA runs [deploy/sql/install.sql](deploy/sql/install.sql) on the company's
   Postgres 18 or newer, which creates Planlayer's roles and schemas. Without a Postgres of its
   own, the company uses the one the compose file brings.
2. **Files.** Download the compose file and its two settings files, then set the database
   addresses and a key for pay.
3. **Start.** `docker compose up -d`, then create the first admin with the setup code from the
   log. Home lists what the installation still needs: connections, login, users and the first
   sync.

An upgrade is `docker compose pull` and `docker compose up -d`: the container backs up the app
store and migrates it before it serves, and that backup is what a rollback restores. Settings,
backups, load and upgrades: [docs/install.md](docs/install.md).

## Architecture

One container, against Postgres 18 or newer: the company's existing server or one bundled with
it. Planlayer keeps its data in one schema (`planlayer_app`) and publishes to another
(`planlayer_out`), typically in the warehouse next to the gold layer. It reads master data and
actuals from views the admin points it to. A DBA creates the schemas and roles; Planlayer never
creates them itself.

## Documentation

| | |
|---|---|
| [Install](docs/install.md) | Installing, settings, backups, upgrades and rollback |
| [Login](docs/login.md) | OpenID Connect and LDAP, per provider |
| [Output](docs/output.md) | The published tables and view |
| [Workflow](docs/workflow.md) | The statuses of a round and its cost centers |
| [Scope](docs/scope.md) | What v1 does and does not do |
| [Releases](docs/releasing.md) | Versioning, patches and upgrades |
| [Development](docs/development.md) | Running from source, test data and checks |
| [Decisions](docs/adr/) | The design decisions, one record each |

Bugs and security issues: [GitHub issues](https://github.com/rlei-odes/planlayer/issues).

## Licence

[Apache License 2.0](LICENSE). Forks and derivative works keep the [NOTICE](NOTICE) file with its
copyright and attribution to [planlayer.app](https://planlayer.app).

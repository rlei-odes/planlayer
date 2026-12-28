# Planlayer backlog

Living backlog for Planlayer. Architectural decisions live in [docs/adr/](docs/adr/README.md); each `D-` item is closed when its ADR is merged. Product boundaries live in [docs/scope.md](docs/scope.md).

---

## Decisions already taken

| # | Decision | Why |
|---|---|---|
| T-1 | **Open source, self-hosted, single tenant.** One company per install. No SaaS or multi-tenant concerns. | Keeps auth, RLS and ops simple. `docker compose up` is the product's front door. |
| T-2 | **Python backend.** | Spreading, rolling forecasts and later driver logic are numeric work. Python keeps that path open. Frontend types are generated from the OpenAPI schema so the two sides stay in sync. |
| T-3 | **Live connection to the customer's database for actuals and master data, plus export of plan values back.** Postgres first. | Core pitch: no CSV shuffling, and plan values land where BI tools already read. |
| T-4 | **Source/target access goes through a pluggable adapter layer.** SQLAlchemy for SQL databases; other formats (Parquet, Delta/Iceberg, Snowflake, BigQuery…) are added later as further adapters. | Other warehouses and lakes become an extension, not a rewrite. |
| T-5 | **Test data models a mid-size manufacturer** ([tools/gen_testdata/](tools/gen_testdata/README.md)). | Covers both v1 areas (cost centers and sales) and naturally brings in multiple entities and currencies. |
| T-6 | **All values are in the group (main) currency.** Actuals arrive already converted; plans are entered in group currency. Planlayer stores no currency per fact and does no conversion. | Keeps FX entirely out of scope. Conversion belongs in the source views, where the warehouse already holds the rates. |
| T-7 | **Amounts are stored natural-positive.** Revenue and costs are both entered and stored as positive numbers; the account type supplies the sign for net results and for favourable/unfavourable variances. Actuals arrive natural-positive; publishing adds a signed column in the installation's convention. | Matches what planners type, keeps spreading simple, and puts sign conversion at the system boundary. |
| T-8 | **Licence: Apache 2.0.** | Permissive, widely accepted by companies, includes an explicit patent grant. Grid candidate RevoGrid core is MIT (compatible); commercial grids (AG Grid Enterprise, Handsontable) are excluded. |
| T-9 | **Frontend: React + TypeScript + Vite,** on Node 24 LTS with npm. Grid component: RevoGrid ([ADR 0006](docs/adr/0006-grid-component.md)). | React fits the grid candidates and has the largest contributor pool. |
| T-10 | **Backend stack:** Python 3.13, FastAPI + Pydantic v2, SQLAlchemy 2.x, Alembic, psycopg 3 with a connection pool, uv, pytest. Endpoints are **synchronous**. **SQLAlchemy Core** for fact tables, grid queries, spreading and adapters; the **ORM** only for setup and config tables. | Sync code is simpler to write, test and debug, and a planning app's load doesn't need async. Bulk writes and generated `dim_*` columns are awkward through the ORM. |
| T-11 | **Layering:** calculation rules (spreading, rounding, sign conversion, fiscal periods) live in a pure-Python `domain` package with no I/O. Rules that must never be bypassed (locks, audit, unique fact grain, scopes) are enforced in the database. The server computes spreads; the grid shows the result. | Rule-heavy code stays easy to test in isolation, and an API bug can't write to a locked version or skip the audit. One spreading implementation means totals tie exactly. |
| T-12 | **Amounts are `numeric` in the database, `Decimal` in Python, and strings in the API.** JavaScript numbers are used for display only. | Floating point can't represent cents exactly; strings carry the exact value across JSON. |
| T-13 | **CI from the first commit of code:** GitHub Actions running ruff, mypy, pytest against a real Postgres service, and frontend lint, typecheck, unit tests and build. | Database-enforced invariants (T-11) can only be tested against a real Postgres. |
| T-14 | **One container against the customer's existing Postgres, in two schemas (`planlayer_app`, `planlayer_out`), reached through up to three connections** (app store, read-only source, output). Each connection may point at the same database or a different one. **No query joins across connections:** source is synced into the app store, output is written by publishing. Schema names are configurable. Built-in scheduled backup of `planlayer_app`; `planlayer_out` is derived and rebuilt by republishing. | Nothing extra to operate: one container and its connection strings. `planlayer_out` sits next to bronze/silver/gold so BI tools and dbt read plan data like any other warehouse table. Plan data is primary data that can't be rebuilt from the ERP, so the app store gets its own backup. |
| T-15 | **Postgres 18 or newer** for the app store, development and CI. | Planlayer is new and doesn't need to carry older versions. Source and output adapters use plain SQL, so customer views aren't affected. |
| T-16 | **Sources are mapped, not prescribed.** Planlayer defines logical datasets with required and optional fields; the admin points to a view/table or query and maps columns, validated and previewed before sync. | Customer warehouses differ, and further source types follow (T-4). Mapping is the one place a customer's format meets Planlayer's model. |
| T-17 | **Master data is imported, then curated in Planlayer.** Cost centers are synced from the source, then enabled/disabled per round by the controller. The **owner** attribute grants planning rights by default; admins/controllers can add overrides and deputies. | The source decides what exists; the controller decides what is planned and by whom without changing the source. |
| T-18 | **One fiscal year definition per installation.** Start month is configurable, defaulting to January. | One group, one calendar; a configurable start month covers non-calendar fiscal years. |
| T-19 | **Hierarchy changes restate (v1).** Plan and actuals always roll up under the current hierarchy. | What planners expect and the simplest correct model; validity dates leave room for as-of roll-ups later. |
| T-20 | **Approval happens per cost center** (and per entity for sales). A status page rolls state up by department and any hierarchy node. | Cost centers are what owners plan and approvers sign off; roll-ups show the controller where the round stands. |
| T-21 | **Publishing to `planlayer_out` is an explicit action by the controller.** Nothing is published automatically. | Controllers decide when plan data becomes visible to BI, preventing half-finished drafts from leaking. |
| T-22 | **Login: OIDC and LDAPS** ([ADR 0030](docs/adr/0030-login.md)). Demo installations log in without passwords. | Covers the identity providers companies run, while letting people try Planlayer without one. |
| T-23 | **`layer` and `measure` are in the fact key from day one.** v1 uses only the `base` layer, and `amount` and `quantity` measures. | Adding either column later would mean migrating every plan row. |
| T-24 | **Planning is set up per fiscal year from modules.** Controllers compose what is planned (cost centers, sales, capacity, forwarding, workforce, capex) and in what entry form per account group/account. Modules share one framework (setup, grid, spreading, workflow). | Companies plan in different detail from year to year; per-year composition keeps that in configuration, not code. |
| T-25 | **The planning page shows one planning unit at a time** (one cost center, or one entity for sales). Overviews across units are separate pages (Status, Overview, Deviations). | Matches how owners plan and keeps grids fast (~2 ms reads on `large`). |

**Core invariants implied by T-3 / T-4 / T-14:**
- The **app store** (`planlayer_app`) may use Postgres-only features (triggers, forced RLS); **source/output adapters** must not rely on them.
- **Publishing across databases** is idempotent: replace the round's rows in `planlayer_out` in one transaction, then record the run in `planlayer_app`; a failed run is simply repeated.
- **Database roles:** Planlayer's app role owns `planlayer_app` and `planlayer_out`; a dedicated read-only source role reads source views without access to Planlayer's own schemas; a read-only `BYPASSRLS` backup role dumps `planlayer_app`; BI users have `SELECT` on `planlayer_out` only.

---

## Toward v1.0.0

### Next up

- **E-07 Workflow:**
  - [x] Show HR's review state on the Status page and next to *Approve*, so the approver sees it before trying.
  - [x] Small groups on the Status page, also blocking approval of that cost center until HR resolves them.
  - [x] Transfers still proposed when a round closes: refuse closing while any wait, naming the count and cost centers.
  - [x] Item lists in a closed round: stay editable (they live outside rounds on cost center × account; *Save & apply total* stays disabled on a closed sheet; [ADR 0017](docs/adr/0017-notes-and-item-lists.md)).
- **K-2 Capacity:**
  - [x] Setup's *Capacity* step for cost centers without work centers: warn per cost center (and with a banner when toggled on for workforce positions) that a work center line must be added on the capacity sheet and chosen as default.
  - [x] Allow clearing a cost center's capacity (planned hours, lines, workforce settings and activity credits) through *Clear and save* when it stops being productive.
- **TD-30 Demo data:**
  - [ ] Seed workforce-driven capacity in `planlayer seed-demo` (`demo.seed_setup`): hours per FTE (e.g. 1,700) and two or three productive cost centers by workforce (one also by work centers), with a default line, productive share, positions with their own line, and one freelancer with typed hours, so the capacity page's *Workforce* tab and Setup's *Workforce* column are populated.
- **O-8 Goals:**
  - [x] Clarify check-ins vs. editing a key result's value (explicit *Record as check-in* toggle auto-checked when status or key-result values change, single Status field); board filters by owner, status and kind; progress trend from check-ins on each goal row.
- **E-15 Login and session log:**
  - [x] Record logouts and ended sessions in `login_event`.
  - [x] Show the login log on the *Users* page for admins, with repeated failures per login at a glance.
- **V-4 Sales — products with quantity × price:**
  - [ ] Quantity on product lines, a price per year from the reference's average price, and the amount computed ([ADR 0043](docs/adr/0043-sales-planning.md)).

### Interface languages (i18n)

Groundwork, frontend wrapping, backend/export messages, and DB trigger messages are done ([ADR 0045](docs/adr/0045-interface-languages.md), [docs/translating.md](docs/translating.md)). Remaining:

- [ ] Format deadlines and other dates shown as the API sends them (`2026-12-05`) in the user's language.
- [ ] Texts stored in English for every reader (scheduled job message, check problems, `"Confirmed: …"` in front of a confirmation note): store as templates with values so they render in the reader's language.
- [ ] Responsibilities and Deviations fit 1440 px without scrolling sideways in every language (they scroll in English too).
- [ ] Review German in the app, then French and Italian; mark each `offered` in `languages.json` once done.

### Review & small UX polish

- [x] **E-16:** Mark lines missing small-group personnel costs (hidden from readers other than HR) on Overview and Deviations.
- [x] **E-16:** From a Deviations line, open the sheet scrolled to that line.

### Documentation

- [ ] **D-11:** Write `docs/data-contract.md` for admins.
- [ ] **W-18:** Document which personal data Planlayer stores, in which table and column, and how (sealed per ADR 0029, plain under RLS, or plain) for admins, data protection officers and works councils; note that free text (descriptions, notes, item lists) can still carry pay.
- [ ] **User docs:**
  - Pasting columns in Firefox (`dom.event.clipboardevents.enabled = false` in privacy-hardened profiles breaks paste events; state tested browsers and default requirement).
  - Cost forwarding for controllers (the three methods, shares receivers pass nothing on, `ALOC-` accounts next to ERP forwarding accounts marked not planned, what planners see).
  - Using rounds of the same year for scenarios and budget iterations (E-04).

### Release, install & auth verification

- [x] **E-11:** Add a Sources hint that multiple rows per month (e.g. journal or invoice lines) are summed in Planlayer, so `GROUP BY` in the query is faster for large tables.
- [ ] **E-11:** Walk through a fresh installation (not the demo) after the next release, including Sources and Master data's first sync.
- [ ] **E-11:** First release checks: make the GHCR package public after push and verify `cosign verify` and the SBOM on the published image; apply for the Docker Hub Sponsored Open Source programme, then set `DOCKERHUB_IMAGE` and secrets.
- [x] **E-11 / C-2:** Check managed Postgres (Azure Database for PostgreSQL, RDS, Cloud SQL) — `deploy/sql/install.sql` updated for Postgres 16+ `CREATEROLE` role membership, tested in CI as a non-superuser without `BYPASSRLS`, and requirements documented in [docs/install.md](docs/install.md).
- [ ] **E-09:** Test login once against a real Microsoft Entra ID tenant (Web app + client secret; decide if public-client flow is worth documenting) and once against a real Google Workspace (*Internal* app, hosted domain, check `hd` for a secondary domain).
- [x] **E-09:** Run the LDAP tests against lldap in CI (`compose.yaml` lldap + `deploy/dev/lldap/bootstrap.sh`).
- [ ] **E-13 / R-4:** Real users' walkthroughs over the main flows.

---

## After v1

### Open decisions & planning model

- [ ] **D-05 Percentage-mode cells:** storage (`input_type` + `ref_line` + stored percentage, derived on write vs. read), recalculation order, one level of reference. Bundled with contribution margin / income statement planning.
- [ ] **D-27 Sync discipline (remaining):** flag before overwriting changed actuals inside the window's closed months; store a source hash per run.
- [ ] **D-29 Entry modes (remaining):** spread dialog on a selected range or total ("spread 1.2M over Jan–Dec by prior-year actuals"), "uplift selection by x%" action, and entry in percentage cells (D-05).
- [ ] **E-04 Budget iterations and scenario versions within one round:** today a same-year round set up like another serves as a scenario or iteration (missing pay rules/position pay, notes, item lists — pay is sealed per ADR 0029 and cannot be SQL-copied). True iterations inside one round sharing setup/workflow affect ~50 tables keyed by round; settle first which iteration is locked/approved, copied into the next round/forecast, and published.
- [ ] **E-06 Top-down spreading down the hierarchy (node → leaves):** keep values on leaves while typing totals on hierarchy nodes (cost center or account group). Open from D-28: decide warning vs. per-leaf fallback when a leaf has no reference values.
- [ ] **Planning at an aggregate level:** store plan values on an account group (or another dimension's group) instead of leaves, changing the plan grain.
- [ ] **Further planning features:** budget layers beyond `base` (challenge / management / board), rolling forecasts, simple formulas, balance sheet planning, an "attention" list (missing submissions, unexplained variances, unrolled forecasts, unapproved versions), variance commentary thresholds, and a default spread profile per account group.

### Performance, operations & security hardening (v1.x)

- [ ] **F-09 Performance on `large`:**
  - Deviations over the whole company: ~3 s alone on `large` (74,000 cost center × account lines built in Python).
  - Forecast Overview with a projection column: ~7 s on `large` (per-cost-center extrapolation in Python).
  - Statements per edit: ~80 with the returned grid; a remote DB adds a round trip to each.
- [ ] **E-14 Audit log retention:**
  - Admin setting on *Settings*: retention in months, or *forever* (default), with a per-log preview of rows to delete and oldest entry kept before saving.
  - Daily pruning job (ADR 0039) deleting in batches with run history, plus `planlayer prune-logs --dry-run`; refused for rounds that aren't closed.
  - Evaluate monthly partitioning of large logs once volumes are measured.
- [ ] **W-18 Pay key rotation & unlock mode:**
  - Key rotation: `PLANLAYER_PAY_KEY_PREVIOUS` and a command to re-seal every value with the current key.
  - *Unlock mode* (installation setting): split key between server env and an HR passphrase held in memory only; pay stays locked after restarts until HR unlocks on Home. Decide multiple HR passphrases and scheduled job behavior while locked.
  - Investigate protecting more personal data beyond pay (name, title, entry/leave dates, contract %, employee number) and what each choice costs (search, sorting, sync matching).
- [ ] **E-01 Background sync progress:** real progress (current step, rows written) once page-triggered syncs run through ADR 0039's job runner.
- [ ] **D-30 Backup extras:** S3-compatible backup targets; show the last backup on the admin UI.
- [ ] **E-09 / E-11 Auth extras:**
  - Google Workspace role groups from the Cloud Identity Groups API (today roles are set on *Users*).
  - Entra ID role-group picker via Microsoft Graph (`Group.Read.All`) and handling >200 group overage.
  - RP-initiated logout at the identity provider (opt-in installation setting; ID token hint for Okta).
  - Watch `ldap3` 2.9.1 / `pyasn1` `typeMap` deprecation (pin or move to a maintained fork).
  - Optional: require a user given a password by an admin to change it on first login.

### Core planning, grid, setup, review & log

- [ ] **E-02 Dimensions:** manual hierarchies for app-only dimensions.
- [ ] **E-03 Setup:**
  - Uplift per account group when carrying plan values into a new round (today one percentage for all).
  - *Quick forecast* without planners: a short path from budget → adjust in setup → Publish without opening/approving cost centers.
  - Edit an account set's accounts and groups directly from the *Account sets* tab (today the *Accounts* tab holds the matrix).
  - Guided data loading for admins (sources, mapping, first sync).
- [ ] **E-05 Grid:**
  - Copy with row and column headers.
  - Full-year-only view of a cost center (one value per account, no months).
  - Reach a line's spread menu from the keyboard (also on capacity, K-2).
- [ ] **E-07 Workflow — "Changed since approval":** forwarding charges and personnel totals are recalculated whatever the status; mark an approved cost center whose values moved since, with the difference, on the Status page and the sheet; optionally let the approver acknowledge it.
- [ ] **E-08 Log:**
  - Cell or line history popup for planners from a sheet line.
  - Capacity line changes (`capacity_line_log`) and positions (`workforce_position_log`) on the Log page.
- [ ] **E-10 Publishing:** sign overrides per account group or account, if needed.
- [ ] **E-16 Review:**
  - Actuals on ERP forwarding accounts (8800–8820) vs. plan on Planlayer forwarding accounts show as *Dropped* / *New* on Deviations: decide whether a forwarding names the ERP account it replaces or Deviations leaves forwarding to total lines.
  - Consider moving round status actions (open, close, reopen) from Status to Overview.

### Sales planning (V-5 – V-7)

- [ ] **V-5 Backlog and pipeline:** `order_backlog` and `opportunities` datasets; Backlog, Pipeline and Later columns (weighted or by threshold); *Fill from backlog and pipeline*; months below backlog marked; backlog bridge across sales and order intake.
- [ ] **V-6 Revenue ladder and margin profiles:** revenue accounts per business line or product group, plan level, margin profiles per round down to contribution margin, published on their accounts.
- [ ] **V-7 Price × volume × mix** variances on Deviations.
- [ ] **Later:** sales from order intake by lead time; per-customer rights for sales reps; price changes during the year.

### Cost center accounting (K-1 – K-5)

- [ ] **K-1 Productive cost centers:** credits shown at the top of the sheet; distinct kinds of activity types (directly productive to COGS, indirect, personnel hours) if they need different handling.
- [ ] **K-2 Capacity planning:**
  - Split one position's hours across several lines (today one line per position).
  - Hours per FTE per entity or cost center (today one figure per round).
  - Available hours from positions shown next to typed machine hours as a capacity limit.
  - Source rates per fiscal year (`work_center_rates.fiscal_year`; new rounds pick the new year's source rate over the copied round's plan rate).
  - UI for the variable rate component (tables already hold it).
  - Enter rates on the master-data page for installations without a rates source.
- [ ] **K-3 Cost forwarding:**
  - Factor quantities from a source dataset (e.g. m² per cost center) and from the workforce plan (W-6).
  - Quantities that vary by month (today a year quantity split evenly).
  - Change log and undo for forwarding definitions.
  - Publishing warning when a full forwarding's source is still being planned.
  - Reciprocal forwarding (A ↔ B by shares), solved iteratively.
  - Show a forwarding's receivers list from the source's credit line.
  - Receivers by file upload/download template in the forwarding dialog (check-before-apply like salary upload).
- [ ] **K-4 Usage factors (Auslastungsfaktoren):** scale activity output with demand and apply per-cost-type variability percentages.
- [ ] **K-5 Capex planning:**
  - Depreciation from investments into cost center plans (by type's useful life from start month, per-investment override, depreciation account per type) plus existing assets' remaining depreciation.
  - Confirmation authority rules (nearest approver only vs. multi-step above a threshold, visibility between approvers).
  - Capex budget envelopes per hierarchy node, compared against plan in the overview.
  - Optional investment fields: description, reason (replacement / expansion / legal), payback / business case, attachments (quotes, business cases).

### Workforce & personnel costs (W-6 – W-18)

- [ ] **W-6 Factors from the workforce:** per-head factors per category feeding cost forwarding quantities (K-3) by month.
- [ ] **W-7 Personnel costs:**
  - Rules limited to specific staff categories (e.g. collective-agreement raises).
  - Contributions on typed amounts (hourly/freelance employees).
  - Salary bands per category as default starting salary for new plan positions.
  - Mid-year transfers split yearly bonus by months and compute long-service awards from original entry date.
  - Undo on position pay (`position_pay_log`) and paste of salaries from Excel into the pay table.
  - Remove a salary or bonus via HR upload (today blank leaves it unchanged).
- [ ] **W-8 Modes per cost center:** round default with per-cost-center overrides on *Cost centers*.
- [ ] **W-9 Replacement links:** link a replacement position to the leaver it replaces, showing open gaps in the build-up.
- [ ] **W-10 Contract changes & absences:** mid-year contract % changes and long absences (headcount without FTE).
- [ ] **W-11 Undo on the positions list** (`workforce_position_log`).
- [ ] **W-12 Positions download:** decide whether controllers may download positions with names on Publish (pay never included).
- [ ] **W-13 Status page workforce:** FTE and headcount per node next to plan status, with prior-year comparison.
- [ ] **W-14 Paste of a position list** from Excel into the positions table.
- [ ] **W-15 HR changes after taking:** show diffs against HR's latest sync (new leave date, another cost center, new hire) and offer to apply them (including as a transfer from a date).
- [ ] **W-16 Number prefix:** make Planlayer's position number prefix (`N`) configurable.
- [ ] **W-17 Position transfers:** undo an accepted transfer, change its date on either side, and e-mail notifications on propose/decide.
- [ ] **W-18 Confidential personnel data:** notify HR when a source owner changes after release; bulk handover from *Access control*; decide whether to mask ledger actuals on small cost centers' personnel accounts.

### Line notes, item lists, goals & cross-cutting views

- [ ] **Line notes:** notes on account groups and hierarchy nodes; e-mail notifications for mentions and tasks; notes in MCP to-dos (M-2).
- [ ] **Item lists:**
  - **L-2 Setup:** item list as an entry form where the line's year value always equals the list total.
  - **L-8 Itemized accounts with approval per item:** require selected accounts (e.g. training, travel, trade shows) to be itemized with per-item approval/decline/discussion and a cross-cost-center review list for controllers and approvers (analyze whether built on L-2 or investments' confirmation model).
  - **L-4 History:** snapshots per submitted round and item-by-item diff.
  - Optional item fields: renewal date or contract end.
- [ ] **Goals:**
  - **O-4 Opex links (on hold until demand):** *Serves* picker on item lists and *Goal* field on positions, read-only chevron on sheet lines, opex figure beside investments on goal rows.
  - **O-6 Publishing:** `dim_initiative`, `dim_goal`, `goal_contribution`, `goal_link`, `goal_key_result` in `planlayer_out`; documented in [docs/output.md](docs/output.md) (after link scope across objects is settled).
  - **O-8 Check-ins review table:** a review-run table where each goal's key results are typed inline in its row.
  - **O-11 Risk management:** group and entity risk register scored on two configurable dimensions per round, tracking score movement and linking goals/measures as mitigations (needs ADR).
  - **O-12 Goals of employees:** per-person goals below the cost center (open whether worth touching HR/performance territory).
  - **O-13 Export extras:** spreadsheet export and per-initiative slides.
  - **O-14 Rich descriptions & attachments:** formatting (lists, bold, links) and uploaded documents (shared attachment design with notes and investments).
- [ ] **Cross-section view:** view (or role/scope) showing chosen accounts or account groups across cost centers of one or more organisational units (e.g. IT accounts across all cost centers), with actuals and plan side by side; decide read-only vs. editable.
- [ ] **Actuals drill-down (optional):** optional source dataset for actuals documents (cost center, account, supplier, amount, date, month); underlined actuals opening a detail dialog with a reconciliation warning when detail doesn't tie.
- [ ] **Various:**
  - **Gamification:** opt-in, non-shaming planner badges from history across rounds (e.g. *Planning expert*, on-time streaks, confirmed investments), shown on Home and beside the user's name.
  - **User pill:** consistent user pill everywhere a person is named, with hover details (display name, login, role, owned/planned cost centers within the reader's RLS scope).

### MCP access (M-1 – M-8)

Thin MCP wrappers over the existing domain functions, running in `unit_of_work` as the token's user so RLS, locks, audit and change batches apply unchanged.

- [ ] **M-1 Decision (ADR):** Streamable HTTP at `/mcp` in the same container (pinned official Python MCP SDK); two-stage login (user-managed personal access tokens stored hashed, then OAuth 2.1 with the company IdP); admin on/off switch.
- [ ] **M-2 Read tools:** my to-dos (cost centers to plan/submit, pending approvals, deadlines), a cost center sheet, an account across my cost centers, rounds.
- [ ] **M-3 Options per line:** entry form, editable cells and spread basis per line (server-decided).
- [ ] **M-4 Write tools:** plan values by month or year total, enforcing optimistic row versions (ADR 0010), one change batch per call with undo, marked as mutating.
- [ ] **M-5 Plan PDF tool:** request PDFs of the user's cost centers (P-3).
- [ ] **M-6 Safety:** values/names treated as data only, read-only tokens, rate limits, MCP origin in change log, admin token revocation, decide whether workflow actions are exposed, **no pay tools through MCP** (totals only, small groups masked).
- [ ] **M-7 Docs & M-8 Tests:** client setup guide + data-protection note; tests against Postgres as the unprivileged role + MCP Inspector check.

### Plan reports (P-1 – P-6)

- [ ] **P-1 Decision (ADR):** PDF rendering (WeasyPrint vs. ReportLab vs. Typst; bundled fonts, no CDN) and storage/retention.
- [ ] **P-2 Cost center & summary reports:** header (round, CC, owner, status, approver/time), accounts × months/year with comparisons, subtotals and entry forms; summary per hierarchy node and round.
- [ ] **P-3 On demand:** PDF for one CC or a selection from Planning, Status and MCP (M-5), under RLS.
- [ ] **P-4 On round close:** background job (ADR 0039) generating a full set (all enabled CCs + round summary) kept with the round; earlier sets retained on reopen/reclose.
- [ ] **P-5 Number display & P-6 Tests:** follows installation number format; golden text test and close-trigger test.

### Warehouses other than Postgres (C-1 – C-5)

The app store stays on Postgres (forced RLS, triggers, exact `numeric`); source and output adapters open to other backends (T-4, [ADR 0004](docs/adr/0004-adapters.md)).

- [ ] **C-1 Decision (ADR):** backend order (by user demand; SQL Server / Azure SQL / Fabric likely first), drivers (SQLAlchemy dialects vs. Arrow-native / ADBC, image size and licence), and auth per backend.
- [x] **C-2 Managed Postgres:** document Azure Database for PostgreSQL, RDS and Cloud SQL requirements against `install.sql` in [docs/install.md](docs/install.md) (bundled Postgres in `deploy/compose.yaml` is done).
- [ ] **C-3 Source adapters:** `describe()`, read-only + timeout guard, Arrow batch streaming with exact decimal/date types, preview per backend.
- [ ] **C-4 Output targets:** DDL/views, atomic idempotent partition replace, preview-change refusal, DBA BI grants; or Parquet publishing to object storage (ADLS / S3 / GCS) for lakehouses.
- [ ] **C-5 Tests:** adapter contract suite (S-05) per backend (SQL Server container in CI, BigQuery emulator, test accounts for Databricks/Snowflake).

### E-mail

- [ ] **Sending:** SMTP, Microsoft 365 (Graph) and Google Workspace (Gmail API), configured and tested on *Settings* with sealed credentials.
- [ ] **Welcome & password reset:** one-time expiring link for new local users and forgotten passwords.
- [ ] **Reminders & notifications:** upcoming/missed round deadlines; transfer proposals/decisions (W-17); note mentions and tasks.

### Distribution (G-1 – G-4)

- [ ] **G-1 Channels:** map where mid-size controllers and finance IT look (Postgres/dbt communities, FP&A forums, conferences).
- [ ] **G-2 Cloud marketplaces:** assess AWS, Azure, Google Cloud, DigitalOcean and Hetzner one-click listings.
- [ ] **G-3 Public demo:** hosted Nordwerk demo (`deploy/demo/compose.yaml` local demo is done).
- [ ] **G-4 Integrations as a door:** dbt package reading `planlayer_out` and starter examples for common BI tools.

### Test fixtures (as needed)

- [ ] **TD-08** Historical plan versions (prior-year Budget + two Forecasts).
- [ ] **TD-12** Dirty-data fixtures (unmapped accounts, duplicate code, cycle, orphan parent, mismatched subtotals, Unicode/leading zeros, out-of-range period, mixed CSV decimals).
- [ ] **TD-13** Grid clipboard input fixtures (Excel/LibreOffice TSV, locale numbers, 2,000-cell block).
- [ ] **TD-14** Remaining golden expected results (hierarchy node totals, version copy with uplift, percentage-mode recalculation, roll-forecast; spread cases in `backend/tests/golden/spreads.toml` and `profiles.toml` are done).
- [ ] **TD-16** Documented demo defects list and smoke test.

---

## Completed reference

### Discovery, spikes, foundations & test data

- **Discovery (`R-4`):** controller/FP&A interviews done (real-user UI walkthroughs tracked under *Toward v1.0.0*).
- **Spikes (`S-01`–`S-07`):** all done in `spikes/` (fact table & RLS benchmark, hierarchy roll-up, spreading engine, RevoGrid shoot-out, Arrow/DuckDB adapter check, session context + RLS, Lingui i18n check).
- **Foundations (`F-01`–`F-11`):** repo layout, dev compose, CI (with unprivileged `planlayer_test` role), OpenAPI TypeScript codegen (`npm run gen:api`), Alembic baseline `0001`, ADR template, invariant suite (`planlayer check` + *Checks* page + daily job), `.gitignore`, `large` load test (`tools/loadtest/`, [ADR 0040](docs/adr/0040-many-users-at-once.md)), and catalog security/index test (`tests/test_catalog.py`).
- **Test data (`TD-01`–`TD-07`, `TD-09`–`TD-11`, `TD-17`–`TD-29`, `TD-31`):** seeded Nordwerk Industrietechnik generator in [tools/gen_testdata/README.md](tools/gen_testdata/README.md) (`small`, `standard`, `large`, fixed June 2027 anchor & relative mode), plus dev/demo seed commands for users, mappings, plans, capacity, forwarding, workforce, capex, notes, item lists, sales and goals.
- **Core setup & modules built:** E-01 (connections, mappings, windowed sync, schedules), E-02 (member tree, manual members, local overrides), E-03 (guided round setup, forecasts, quarters, account sets, projections, carryover), E-05 (RevoGrid sheet, paste, fill-drag, undo/redo, per-line spread), E-07 (submit/recall/approve/reject/reopen, locks, Status page), E-08 (audit triggers, Log page with amounts/hours/FTE/investments), E-09 (OIDC with JWKS + PKCE, LDAPS, local accounts), E-10 (publishing with preview, CSV/Parquet downloads, signs), E-11 (GHCR multi-arch image, `deploy/compose.yaml`, update notice, guided admin checklist), E-12 (admin Settings, sign convention, fiscal calendar, seasonality profiles), E-13 (app shell, light/dark theme, number formatting), E-16 (sheet totals, Overview, Deviations), K-1–K-3 & K-5 (capacity, workforce capacity, step-down forwarding, capex + carry-over + undo + Excel export), W-1–W-5, W-7, W-17–W-19 (workforce modes, positions, personnel costs, HR salary upload, transfers, Home, sealed pay & HR pay rights), N-1–N-6 (line notes, mentions, tasks, gridnotes), L-1, L-3, L-5–L-7 (item lists, categories, Excel export, moving/handover), V-1–V-3 (module-scoped workflow/rights, sales by business line/customer/product/country, publishing, test data), O-1–O-3, O-5, O-7, O-9, O-10 (initiatives, goals, key results, check-ins, carry-over, Markdown & slide export).

### Closed architecture decisions

| Item | Decision | Record |
|---|---|---|
| D-01 | Fact tables, one per planning area | [ADR 0001](docs/adr/0001-fact-tables.md) |
| D-02 | Hierarchies and closure table | [ADR 0002](docs/adr/0002-hierarchies.md) |
| D-03 | Time model, forecasts, quarters and closed months | T-18, [ADR 0015](docs/adr/0015-forecasts-and-quarters.md) |
| D-04 | Planning rounds, modules and yearly setup | [ADR 0007](docs/adr/0007-planning-rounds.md), [ADR 0014](docs/adr/0014-preparing-a-round.md), [ADR 0041](docs/adr/0041-guided-round-setup.md) |
| D-06, D-07, D-08, D-26 | Measures, single currency, layers, natural signs | T-6, T-7, T-23, [ADR 0019](docs/adr/0019-published-signs.md) |
| D-09, D-10 | Sync into app store; Arrow-streaming adapter interface | T-14, [ADR 0004](docs/adr/0004-adapters.md) |
| D-11, D-13, D-31 | Datasets, master data tables, overrides and sync changes | [ADR 0012](docs/adr/0012-datasets-and-master-data.md), [ADR 0014](docs/adr/0014-preparing-a-round.md) |
| D-12 | Publishing shape, preview and file downloads | [ADR 0011](docs/adr/0011-publishing.md), [docs/output.md](docs/output.md) |
| D-14, D-28 | Totals, spreading engine and seasonality profiles | [ADR 0003](docs/adr/0003-totals-and-spreading.md), [ADR 0007](docs/adr/0007-planning-rounds.md) |
| D-15, D-16, D-17 | Python/React stacks and RevoGrid | T-9, T-10, [ADR 0006](docs/adr/0006-grid-component.md) |
| D-18, D-19 | Grid API shape, optimistic locking and undo | [ADR 0010](docs/adr/0010-grid-api-and-concurrency.md) |
| D-20 | Login (OIDC, LDAPS, local admin, demo) | T-22, [ADR 0030](docs/adr/0030-login.md) |
| D-21 | Roles, scopes and forced RLS | [ADR 0009](docs/adr/0009-roles-and-scopes.md) |
| D-22 | One-step workflow, locks, recall and returned state | [ADR 0008](docs/adr/0008-workflow.md), [ADR 0035](docs/adr/0035-workflow-recall-returned.md) |
| D-23 | Statement-level audit triggers and Log page | [ADR 0005](docs/adr/0005-request-context-rls-audit.md), [ADR 0034](docs/adr/0034-change-log-page.md) |
| D-24 | Scheduled jobs (sync, backup, checks) | [ADR 0039](docs/adr/0039-scheduled-jobs.md) |
| D-25, D-30 | Deployment shape, backup and restore | [ADR 0031](docs/adr/0031-deployment-shape.md), [ADR 0032](docs/adr/0032-backup-and-restore.md) |
| D-32, D-33 | Review (totals, Overview, Deviations) and chart of accounts per module | [ADR 0037](docs/adr/0037-review-totals-overview-deviations.md), [ADR 0038](docs/adr/0038-chart-of-accounts-per-module.md) |
| D-34 | Strategic initiatives, goals, key results and carry-over | [ADR 0042](docs/adr/0042-goals-and-initiatives.md), [ADR 0044](docs/adr/0044-carrying-investments-and-goals.md) |
| D-35 | Interface languages (i18n) | [ADR 0045](docs/adr/0045-interface-languages.md) |
| D-36 | Sales planning | [ADR 0043](docs/adr/0043-sales-planning.md) |
| Modules | Capacity, forwarding, notes & item lists, workforce, personnel costs & pay encryption, capex, projections, load | ADRs [0013](docs/adr/0013-capacity-planning.md), [0016](docs/adr/0016-capacity-in-rounds-and-forecasts.md)–[0018](docs/adr/0018-cost-forwarding.md), [0020](docs/adr/0020-workforce-planning.md)–[0029](docs/adr/0029-pay-encryption-at-rest.md), [0033](docs/adr/0033-projection-comparison.md), [0036](docs/adr/0036-item-lists-placed-and-moved.md), [0040](docs/adr/0040-many-users-at-once.md) |

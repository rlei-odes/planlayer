# Changelog

## [0.9.0](https://github.com/rlei-odes/planlayer/compare/v0.8.4...v0.9.0) (2026-12-06)


### Features

* **backend:** new installations start with a default investment type, and Home asks controllers to set up their own ([9bb02f0](https://github.com/rlei-odes/planlayer/commit/9bb02f055c5e0f3cecfc63ed429507d726d52130))
* **backend:** Planlayer refuses to start when its database role or tables bypass row-level security, and the Checks page reports it ([9dae21d](https://github.com/rlei-odes/planlayer/commit/9dae21d858ffb6a85a47097698212f3cdb315116))
* **backend:** seeded staff types nothing uses are no longer offered once the source delivers its own ([83eb0fd](https://github.com/rlei-odes/planlayer/commit/83eb0fde3c4e48ca953c133ae14b732d99f09405))
* **frontend:** a new forwarding starts in the account group most of the round's forwardings use ([0cac487](https://github.com/rlei-odes/planlayer/commit/0cac487e7eebec76155f4274e67d77c9f57aa493))
* **frontend:** Enter on a total or other locked cell in the planning, capacity and workforce sheets moves down a row ([d6319d0](https://github.com/rlei-odes/planlayer/commit/d6319d061980c71ad36cbc83e25261d782f0071e))
* **frontend:** notes on Home show their round at the top right ([594b4e4](https://github.com/rlei-odes/planlayer/commit/594b4e4da9233acb66933568d12c234bcbb1c919))
* **frontend:** planning rounds on Home take the full width, newest first ([c442d5d](https://github.com/rlei-odes/planlayer/commit/c442d5dda025bd63a8589a9f97a38ec350a175f2))
* **frontend:** previous and next arrows beside the cost center (and node) title step through the list without opening it ([9894498](https://github.com/rlei-odes/planlayer/commit/989449822e133f70fe9aded2345355d97ef4f4c0))
* **frontend:** the forwarding dialog shows whether an account code is an existing account or a new one, and asks for a group only for new accounts ([c170187](https://github.com/rlei-odes/planlayer/commit/c170187ee62a7326757f3ab3c7ee6f9480cb8d07))
* **frontend:** the log lists who submitted, recalled, approved, rejected or reopened each cost center, and the status page shows it on the status pill ([541f457](https://github.com/rlei-odes/planlayer/commit/541f4579c1650362b66a1f30ce01a0316d2ad4d3))
* **frontend:** the planning and capacity sheets switch their spread badges between large and small labels ([af685d8](https://github.com/rlei-odes/planlayer/commit/af685d85ec7cb976429edc962fc714c41c13e150))
* **frontend:** the publish page downloads the workforce plan and the master data, so the files hold everything a publish writes ([412d2ab](https://github.com/rlei-odes/planlayer/commit/412d2ab786927d2ad84fe294b047386c07fb1908))
* **frontend:** the status page flags cost centers nobody may approve, because everyone who could also plans them ([0dbaebe](https://github.com/rlei-odes/planlayer/commit/0dbaebe8f6a685d1d69c87a0a2fcf32081956fcf))


### Bug Fixes

* **backend:** item lists, investments and small pay groups stay hidden even when the database's row-level security is off ([50ecfb5](https://github.com/rlei-odes/planlayer/commit/50ecfb56d0e3bf29d158a71b1eaac36fd22ec23c))
* **backend:** staff types synced without the external flag show on the pay rules and can be given an account ([8171c1d](https://github.com/rlei-odes/planlayer/commit/8171c1d3fd01bb907ec7262581dd267874c66f28))
* **backend:** the workforce build-up counts a full-year transfer as transferred out and in, and shows leaving negative in red ([0f87ae1](https://github.com/rlei-odes/planlayer/commit/0f87ae1a68ee4d42c4ecd5a707972ef67a4428ee))
* **frontend:** a dropped connection is retried for reads and shown as "server can't be reached" instead of "Failed to fetch" ([aaf73af](https://github.com/rlei-odes/planlayer/commit/aaf73affa7e5daaac5521f24d403702aac8e35f6))
* **frontend:** clearer texts for handover, saving and planned salary on the personnel page ([2fc6f6f](https://github.com/rlei-odes/planlayer/commit/2fc6f6ff7c2a4330fe1efb4375db49814e4ae9e1))
* **frontend:** sheet links on Home's round cards stay on one line ([4be733f](https://github.com/rlei-odes/planlayer/commit/4be733f9bb3ce624dcc719400481a93caa8572cc))
* **frontend:** status bars on Home fill from the left, and the status page fits its approve buttons by naming who made the last change ([13e1a69](https://github.com/rlei-odes/planlayer/commit/13e1a69bf5e80668ed18efc92a22d0e02f0235d7))
* **frontend:** the actuals prompt explains how to sign credits such as activity absorption, for ledger and profit-positive sources ([214a04f](https://github.com/rlei-odes/planlayer/commit/214a04fcd7ffd51553f25bf25259abc2fa9851a8))
* **frontend:** the Counts in choice in a round's account setup opens wide enough to read its options ([61d6da5](https://github.com/rlei-odes/planlayer/commit/61d6da51997f227fdff24655077d90320b448e88))
* **frontend:** the title's step arrows stay in place, and the personnel costs list shows names with short counts ([0cc79d0](https://github.com/rlei-odes/planlayer/commit/0cc79d0fa73bdb9a8c9234c3529a03aaff30e42c))

## [0.8.4](https://github.com/rlei-odes/planlayer/compare/v0.8.3...v0.8.4) (2026-12-05)


### Bug Fixes

* **backend:** cost forwarding passes costs on in steps, so a receiver can forward what it received, and only a circle is refused ([afbab63](https://github.com/rlei-odes/planlayer/commit/afbab637a7b5e7b2d31df4417a903646d41e07e8))

## [0.8.3](https://github.com/rlei-odes/planlayer/compare/v0.8.2...v0.8.3) (2026-12-05)


### Bug Fixes

* **frontend:** Cost forwarding edits a forwarding in a dialog, and the Sources card explains what it lists ([1b0288a](https://github.com/rlei-odes/planlayer/commit/1b0288acd870a35b8ece9dd381e7fb1a7c95a460))
* **frontend:** Escape in the Cost forwarding dialog leaves a field first, and closes the dialog from anywhere else ([6bceac6](https://github.com/rlei-odes/planlayer/commit/6bceac6acf36b296c1e281b030f66adc1d87949d))
* **frontend:** every dialog asks before closing with unsaved changes, and Escape leaves a field before it closes the dialog ([aa0da3f](https://github.com/rlei-odes/planlayer/commit/aa0da3fe63ed0efa3fb4ff1347befa89c415cc08))
* **frontend:** the Cost forwarding dialog asks before closing with unsaved changes ([6cc83dc](https://github.com/rlei-odes/planlayer/commit/6cc83dcd79bfec7b8917d5b22bb52dfaf6ce5b50))
* **frontend:** the Cost forwarding dialog is as wide as the item list editor ([e9fd6a7](https://github.com/rlei-odes/planlayer/commit/e9fd6a785fce1fd2cc0e6902fd93c9099f8d5558))
* **frontend:** the receiver picker ticks the cost center clicked, and Cost forwarding asks before unsaved changes are lost ([63e2a36](https://github.com/rlei-odes/planlayer/commit/63e2a36f1264dece3e07b2f7a7e9ab7f4e466656))

## [0.8.2](https://github.com/rlei-odes/planlayer/compare/v0.8.1...v0.8.2) (2026-12-04)


### Bug Fixes

* **backend:** Master data's source previews show only that a salary is there, not its amount ([3551d36](https://github.com/rlei-odes/planlayer/commit/3551d360932612471c2a5cb5529affff9b7c40dc))
* **frontend:** the round in setup and Capacity's Workforce tab point to Add staff from HR while people aren't positions yet ([5523a48](https://github.com/rlei-odes/planlayer/commit/5523a48c8df8f49b8d8277ff2e073838730c7d3b))

## [0.8.1](https://github.com/rlei-odes/planlayer/compare/v0.8.0...v0.8.1) (2026-12-04)


### Bug Fixes

* **frontend:** a round in setup shows the controller what to check and opens from Home, Responsibilities and Review & save ([3c804db](https://github.com/rlei-odes/planlayer/commit/3c804dbcbc0fce104778c20dcf831f34a01bf467))
* **frontend:** Accounts' Included and account set switches turn a group partly off, as cost center switches do ([0066500](https://github.com/rlei-odes/planlayer/commit/0066500050703807c0ae38237aebe9884dc5c221))
* **frontend:** Capacity starts with the cost centers that own work centers, and a half-on group switch turns the whole group on ([798d38f](https://github.com/rlei-odes/planlayer/commit/798d38f6e8cef101cd6ebcabe1cc029d06c79ae8))

## [0.8.0](https://github.com/rlei-odes/planlayer/compare/v0.7.0...v0.8.0) (2026-12-04)


### Features

* **frontend:** Home's First sync step opens Sources while no dataset is mapped, then Sync ([dfac52d](https://github.com/rlei-odes/planlayer/commit/dfac52dddcd18e8a5d58b85fa2610c1dd62ab25d))
* **frontend:** round setup explains entry forms, sets the default form's spread, and starts new rounds with the actuals columns that have data ([98e5862](https://github.com/rlei-odes/planlayer/commit/98e58621e93eea64d482e2797108a4c1a939df88))
* **frontend:** Show columns maps unmapped fields to the query's columns of the same name ([eb06a40](https://github.com/rlei-odes/planlayer/commit/eb06a40a20d9606a78cfe4dc5a7aa25c41dcb153))
* **frontend:** Sources lists the tables and views queries can read, and a query naming a table outside its schema says where the table is ([c8e16ac](https://github.com/rlei-odes/planlayer/commit/c8e16ac64121813b6a026e73c4225cef03801dbd))
* **frontend:** the query editor on Sources highlights SQL, completes table names and marks the tables the source has ([d80be59](https://github.com/rlei-odes/planlayer/commit/d80be59f4eb89ee93dda5a544c92ac13652cf4c5))


### Bug Fixes

* **frontend:** the source check lists what the source role can read in each schema, marks the output schema as the destination and warns when there is nothing to read ([4d1b9b7](https://github.com/rlei-odes/planlayer/commit/4d1b9b7b159cf1442e52d2035f15c65d38877384))

## [0.7.0](https://github.com/rlei-odes/planlayer/compare/v0.6.1...v0.7.0) (2026-11-29)


### Features

* **backend:** Home lists what a new installation still needs, admins create local accounts with a password, and HR takes and confirms a copy of the pay key ([3f9069c](https://github.com/rlei-odes/planlayer/commit/3f9069cc882dea53d26be8683d7cc2b8b0123197))
* **backend:** plan only the account groups ticked for cost center planning, with total lines at the bottom of every sheet ([78436e5](https://github.com/rlei-odes/planlayer/commit/78436e5ca0c2c63b9662cb4ec80902f739f32824))
* **backend:** planlayer check lists what breaks the app store's rules: hierarchies, plan values outside open months, personnel costs and forwardings that differ from a recompute ([1414af2](https://github.com/rlei-odes/planlayer/commit/1414af2989dc77bf014aed5dcfccb9d24cc022a7))
* **backend:** PLANLAYER_WORKERS sets the number of server processes (default 2) ([10982ff](https://github.com/rlei-odes/planlayer/commit/10982ff11961828f960a12e69294d006e59da4e8))
* **backend:** schedule the sync and the backup on the Settings page, with their latest runs and a task on Home when one stops ([761f80e](https://github.com/rlei-odes/planlayer/commit/761f80efdd6af715130984b6b63febb6c4f24dae))
* **backend:** the sync preview warns when actuals look like ledger signs, and the Sources page shows how a query delivers them in natural signs ([626ebd1](https://github.com/rlei-odes/planlayer/commit/626ebd1ca8c4f3b79dc883b3013594d9ad0375ca))
* **backend:** when the database is overloaded, a request is refused as busy after a lock or statement timeout instead of waiting without end ([c912951](https://github.com/rlei-odes/planlayer/commit/c912951bac8c1762a950f9b2218cc977eef63a48))
* **frontend:** each dataset on Sources copies a prompt for an AI agent that writes its source query, with the grain, fields, hierarchy forms and an example ([8923596](https://github.com/rlei-odes/planlayer/commit/8923596a7ff858551dea84adca0d1df21b29dd68))
* **frontend:** in an open round, a setup save that clears plan values says what it clears per cost center and clears it on Clear and save ([43eb9ac](https://github.com/rlei-odes/planlayer/commit/43eb9acc42e328f131fcce776c0f711e0bdddb22))
* **frontend:** leaving a page with unsaved changes asks first, and quick edits of one cell on a sheet no longer report a conflict with themselves ([0ff2e87](https://github.com/rlei-odes/planlayer/commit/0ff2e87513d5e23635566352c397e375a17a8637))
* **frontend:** review a node's plan on the Overview and its largest deviations on the Deviations page ([9b37312](https://github.com/rlei-odes/planlayer/commit/9b3731272e676c4dfe8a05dc1882753db285c234))
* **frontend:** the Checks page shows admins and controllers what breaks the data's rules and what to do about it; the checks run daily and a problem shows on Home ([756f1e6](https://github.com/rlei-odes/planlayer/commit/756f1e613c2f2da417d89fd32ba3d1c1cb5b364a))
* **frontend:** the round setup is a guided page: round, cost centers and modules first, then a step per module and a review, with the previous round's settings beside the draft and a preview of the workforce sheet ([f83eea7](https://github.com/rlei-odes/planlayer/commit/f83eea7b6dc05e45bd3ce846cc3f0ebaf6cb50c4))
* **frontend:** the setup's capacity table groups its switches under Productive hours, by work centers or workforce positions ([591329a](https://github.com/rlei-odes/planlayer/commit/591329a55b37b455682ac0a0b545039dec41b629))


### Bug Fixes

* **backend:** cost centers and accounts can be mapped without a hierarchy, as a flat list; the mapping with None is no longer refused ([ac4d146](https://github.com/rlei-odes/planlayer/commit/ac4d14645f3e1cbd9d62f34121ec3055843d0773))
* **backend:** on a large installation, saving the pay rules and other round-wide changes no longer fail with too many values for one statement ([10982ff](https://github.com/rlei-odes/planlayer/commit/10982ff11961828f960a12e69294d006e59da4e8))
* **backend:** two saves on the same cost center at the same moment no longer fail with a server error; a remaining conflict is answered as busy, with nothing changed ([10982ff](https://github.com/rlei-odes/planlayer/commit/10982ff11961828f960a12e69294d006e59da4e8))
* **frontend:** a forecast's actual months are no longer coloured like credits on the sheets ([c518e1c](https://github.com/rlei-odes/planlayer/commit/c518e1c421b6edc167f58e88a326b9890333e71e))
* **frontend:** settings tabs keep unsaved changes across tabs and offer Discard next to Save, and the published signs choice is labelled as the setting ([60629d4](https://github.com/rlei-odes/planlayer/commit/60629d49ce6386faa526029fbae94319d23cc1d9))
* **frontend:** the hint under the Users page's forms lines up with the fields ([61300cd](https://github.com/rlei-odes/planlayer/commit/61300cd609135bb660a145fed41e2165e442581d))
* **store:** the change logs of positions, investments, capacity and notes are protected like their tables, and deleting a profile, capex type or position no longer scans whole tables ([e423ce1](https://github.com/rlei-odes/planlayer/commit/e423ce1a4af740f0ac490caa3505bd989a73f4c6))


### Performance

* **backend:** many people planning at once stay responsive: saves recompute only the cost centers they touch, the Overview of a whole company loads in about a second, and the server runs two processes ([10982ff](https://github.com/rlei-odes/planlayer/commit/10982ff11961828f960a12e69294d006e59da4e8))

## [0.6.1](https://github.com/rlei-odes/planlayer/compare/v0.6.0...v0.6.1) (2026-11-28)


### Bug Fixes

* **deploy:** new installations start on 0.6 ([d0459be](https://github.com/rlei-odes/planlayer/commit/d0459be448d4d31c5c29b6c561490a4338973575))
* **deploy:** the demo starts the newest release ([cf91612](https://github.com/rlei-odes/planlayer/commit/cf916124bd4b5085960c41a996a3c9e4e04d7b1b))
* **frontend:** names, comments and searches are capped at lengths that fit their fields ([db8cbfd](https://github.com/rlei-odes/planlayer/commit/db8cbfdc3668bcefb7168ca39849b520374901e6))

## [0.6.0](https://github.com/rlei-odes/planlayer/compare/v0.5.3...v0.6.0) (2026-11-28)


### Features

* **deploy:** the demo plans capacity, personnel costs and entry forms, publishes its approved cost centers, and adds a 6+6 forecast ([83ae967](https://github.com/rlei-odes/planlayer/commit/83ae9673c8852663be2bf7718f479d2a5748520d))
* **frontend:** a Log page shows controllers every change in the round, one entry per save, with filters ([b60a130](https://github.com/rlei-odes/planlayer/commit/b60a130ef5b9bc70f0fe9d78bdfad3b3b5d146e5))
* **frontend:** a new work center suggests the rate most of the cost center's lines of its activity type use ([5f524f0](https://github.com/rlei-odes/planlayer/commit/5f524f0015c1fd87f736970cb012e6d806f9be3a))
* **frontend:** a projection comparison column extrapolates actuals through a month to the full year ([43c4ed3](https://github.com/rlei-odes/planlayer/commit/43c4ed34b57fc8263eacb1305f0427f6a93410a7))
* **frontend:** categories and reordering in item lists ([d3aecff](https://github.com/rlei-odes/planlayer/commit/d3aecffcbd1884d7a9f321f328e7b07cb46c42ef))
* **frontend:** export item lists to Excel, your own or all you can see, one sheet per list ([8f5bb7d](https://github.com/rlei-odes/planlayer/commit/8f5bb7d3c2c1a52cdea0bc1590d158d8057e8265))
* **frontend:** export the investments you see, with their cash out, to Excel ([1fc03ab](https://github.com/rlei-odes/planlayer/commit/1fc03ab571373230f5eda380cea3d4cba37ea8d0))
* **frontend:** planners recall a submission and see why it came back; closing a round with open cost centers asks first; an unstarted round goes back to setup ([bcd0d74](https://github.com/rlei-odes/planlayer/commit/bcd0d74d3a9ce8c64403d27b272ace487ccdac9e))
* **frontend:** start item lists from My item lists, see which lines a round doesn't plan, move lists, and let controllers take over a disabled owner's lists ([5edf0bd](https://github.com/rlei-odes/planlayer/commit/5edf0bd30870b00d9d3621b78cbc7fe885d9ce9f))


### Bug Fixes

* **backend:** project lines are indented in the investments export ([70cd2ff](https://github.com/rlei-odes/planlayer/commit/70cd2ffd72dbac3f032cae19304ef56b1e6206c0))
* **deploy:** the demo's app reports healthy only once it answers ([88606f8](https://github.com/rlei-odes/planlayer/commit/88606f8e2f79afb112146780218a1a82b6f21f32))
* **frontend:** Home's sheet buttons wrap instead of covering a cost center's status ([55bd022](https://github.com/rlei-odes/planlayer/commit/55bd022b723fe2d2abf7a304218e9b1a9d8a04f7))

## [0.5.3](https://github.com/rlei-odes/planlayer/compare/v0.5.2...v0.5.3) (2026-11-22)


### Bug Fixes

* **backend:** personnel and forwarding accounts change in a round carrying values on cost centers it doesn't plan ([c5f7a77](https://github.com/rlei-odes/planlayer/commit/c5f7a77d62c72f0314ef2748e30a5d10b3a76830))
* **backend:** publishing leaves out cost centers the round doesn't plan ([b015ac8](https://github.com/rlei-odes/planlayer/commit/b015ac8b0e13a9b579195b157c957c9550106829))

## [0.5.2](https://github.com/rlei-odes/planlayer/compare/v0.5.1...v0.5.2) (2026-11-22)


### Bug Fixes

* **backend:** HR saves personnel rules in a round carrying values on cost centers it doesn't plan ([b9f2f13](https://github.com/rlei-odes/planlayer/commit/b9f2f132e1adb29396124ac3babc31a9b8f414bb))
* **frontend:** a new budget round's code and name follow its fiscal year until edited ([215df02](https://github.com/rlei-odes/planlayer/commit/215df02ed52615748d19a80b56f07bcb46471e3d))
* **frontend:** a planned switch on each cost center level in round setup turns all cost centers below it on or off ([4ead311](https://github.com/rlei-odes/planlayer/commit/4ead31114588a742cfb64f8bbbe2b572cfd3c29f))
* **frontend:** a refused round setup save shows its reason in the save bar, where it is on screen ([c3ed35d](https://github.com/rlei-odes/planlayer/commit/c3ed35d35bc072f5729693d17604f79699201e9f))
* **frontend:** capacity switches in round setup work per cost center level and only for planned cost centers ([eeca8e9](https://github.com/rlei-odes/planlayer/commit/eeca8e9a6df751b05a5a78318afad59b2af71932))
* **frontend:** capacity's "Add work center" offers a work center not on the sheet yet, else a new one ([f46f45c](https://github.com/rlei-odes/planlayer/commit/f46f45c5532945f50f46af4eae89aa1c39dcf566))
* **frontend:** new positions and workforce lines start with the cost center's usual staff type, else Employee ([7e3fccd](https://github.com/rlei-odes/planlayer/commit/7e3fccdaf1208fa67e4c327d0a026ddfceb03254))
* **frontend:** workforce capacity in round setup needs the round's hours per FTE, and the error says where to set them ([5818be3](https://github.com/rlei-odes/planlayer/commit/5818be324f0eabe9cb899e3600b4c93185273ede))
* workforce hours no longer replace a line's work center hours, and positions whose hours have no line are marked ([0f979ee](https://github.com/rlei-odes/planlayer/commit/0f979ee7e44e456869d44f5bc76535b0a3db1fae))

## [0.5.1](https://github.com/rlei-odes/planlayer/compare/v0.5.0...v0.5.1) (2026-11-22)


### Bug Fixes

* **backend:** demo logins work over plain HTTP from other machines - production deployments stay as they are ([7ed80af](https://github.com/rlei-odes/planlayer/commit/7ed80af75c593c0e15ce15f691a8311d476b73b6))
* **frontend:** long account names on the cost center sheet show in full on hover ([72f0be1](https://github.com/rlei-odes/planlayer/commit/72f0be1e219fe49dfbd8f58f9113c95f1b3aca03))
* **frontend:** master data's Members tab is now Records and comes first; Home's "Notes I started" is now "My notes" ([e413df0](https://github.com/rlei-odes/planlayer/commit/e413df04aafa1a0f31b4b729c8bb58a19fdec4bb))
* **frontend:** the app opens on Home after every login ([88bcee7](https://github.com/rlei-odes/planlayer/commit/88bcee745d25bd2f44eac05d7b8981c07f31347a))
* **frontend:** the capex list's cash-out pills are neutral, so the status beside them stands out ([633e6c4](https://github.com/rlei-odes/planlayer/commit/633e6c4b127b5d54f83f09588b28f03f6065daa9))
* **frontend:** the source check on Master data shows when it ran, without blanking the status ([b9f659d](https://github.com/rlei-odes/planlayer/commit/b9f659d85cc70ed5a1e37e0ac0f021c0cb3d907c))
* **frontend:** the update notice and the unsaved-changes bar are readable in dark mode ([7b1652b](https://github.com/rlei-odes/planlayer/commit/7b1652b4bcb150e5258a5c51e7740b112dd36d70))

## [0.5.0](https://github.com/rlei-odes/planlayer/releases/tag/v0.5.0) (2026-11-21)

The first release of Planlayer: budgeting and forecasting on your own Postgres.

### Features

- Cost center planning in an Excel-like grid: paste, fill-drag, undo, spreading, comparison columns with actuals
- Planning rounds: budgets by month or year, forecasts by quarter, set up with a live preview; carried over from earlier rounds
- Submit, approve and lock per cost center, enforced by the database; a status page per hierarchy node
- Modules: capacity, cost forwarding, workforce and personnel costs (pay encrypted at rest), capex
- Notes with mentions and tasks; item lists
- Sync from Postgres views with a preview; publishing to `planlayer_out` and as CSV or Parquet
- Login with OpenID Connect (Entra ID, Okta, Google Workspace, Keycloak) or LDAP
- One signed container image for amd64 and arm64, built-in backups, migrations with a backup first

# Changelog

## [0.14.0](https://github.com/rlei-odes/planlayer/compare/v0.13.0...v0.14.0) (2026-12-28)


### Features

* **capacity:** Clear capacity through Clear and save when disabling productive cost centers, and warn on cost centers without work centers in Setup ([da55133](https://github.com/rlei-odes/planlayer/commit/da5513372d8978661d2b3afe984f8a4fad6c45a4))
* **frontend:** Clarify goal check-ins and add board filters and progress trends (O-8) ([c153a4b](https://github.com/rlei-odes/planlayer/commit/c153a4bd725b3b72698c40e5ee1e4b283551d26a))
* **login:** Record logouts and ended sessions and show the login log on the Users page (E-15) ([19905b6](https://github.com/rlei-odes/planlayer/commit/19905b6c94b720506eaee0b289ca28c367ccac82))
* **review:** Mark hidden small-group lines on Overview and Deviations and scroll to the clicked line from Deviations (E-16) ([86ad0f4](https://github.com/rlei-odes/planlayer/commit/86ad0f411f41115eb5a9374a5c70355d3f5726d4))
* **testdata:** Seed workforce-driven capacity in the demo (TD-30) ([710bcf1](https://github.com/rlei-odes/planlayer/commit/710bcf1219439872787ae36e125bd7f04e21b793))
* **workflow:** Show HR review state and small groups on Status and Overview, block approval on small groups, and block closing rounds with open transfers ([5d81d4c](https://github.com/rlei-odes/planlayer/commit/5d81d4ca0a27a4f5ea42d277ddd3826731a4fa21))

## [0.13.0](https://github.com/rlei-odes/planlayer/compare/v0.12.0...v0.13.0) (2026-12-27)


### Features

* **backend:** OpenID Connect role groups from Zitadel's project roles claim ([de59a84](https://github.com/rlei-odes/planlayer/commit/de59a84c41b1b16a9e0f64ff7d513abebb0d7890))
* **backend:** The Checks page also checks capacity credits and FTE and headcount from positions against a recompute ([1d6a786](https://github.com/rlei-odes/planlayer/commit/1d6a786fbdfa13cbdcb3895450417a9833858e1c))
* **frontend:** Groundwork for German, French and Italian, starting with the setup's Review & save ([afaff78](https://github.com/rlei-odes/planlayer/commit/afaff7845fe4ab81b389a11fb77ddf1d45a07744))
* **frontend:** Shorter subtitles and hints throughout, and the Planning page is now called Cost center ([ff2a3f4](https://github.com/rlei-odes/planlayer/commit/ff2a3f4285a030ae5a011779af97dddcd1782a03))
* **frontend:** Undo and redo on the investments list, with Ctrl+Z and Ctrl+Y as on the sheets ([053e81d](https://github.com/rlei-odes/planlayer/commit/053e81de0ae8deef310c08fa7cc211909c4f98d7))
* Server messages, column names and Excel, slide and Markdown exports in the interface's language ([9509c3f](https://github.com/rlei-odes/planlayer/commit/9509c3f8767824b4793aa013c391e21d17474524))
* **store:** Capacity planning stays switched on in a round's setup before any cost center is productive ([11ea2cd](https://github.com/rlei-odes/planlayer/commit/11ea2cdf86f4334d2c39e6e33876aa5b2849a915))
* **store:** The Log page lists changes of investments, with each changed field, and confirmations as entries of their own ([92d0d39](https://github.com/rlei-odes/planlayer/commit/92d0d39a44c407847cc26845eb86fbe4b49e11ba))


### Bug Fixes

* **backend:** OpenID Connect logins check the ID token's signature against the provider's keys ([1a95859](https://github.com/rlei-odes/planlayer/commit/1a95859f414bba9398971cce7efc4f109d47f70f))
* **frontend:** Closing the new user or password form, or leaving the page, asks before typed text is discarded; so does leaving an investment's unfinished new row ([f63dd31](https://github.com/rlei-odes/planlayer/commit/f63dd3136905500e2cc39d508a85a90b8db9b791))

## [0.12.0](https://github.com/rlei-odes/planlayer/compare/v0.11.1...v0.12.0) (2026-12-19)


### Features

* **backend:** an entity's goals can be set by whoever approves all of its cost centers ([89e5f34](https://github.com/rlei-odes/planlayer/commit/89e5f347be5a324c0bdd3e1faaff23eb6e7668e4))
* **backend:** goals and strategic initiatives, with weighted contributions and the investments that serve each goal ([84f91d0](https://github.com/rlei-odes/planlayer/commit/84f91d0739ebbe1225203d10dcec84b73cd84dcd))
* **backend:** investments carry into a round of the same year; open goals and investments of the year before are kept, realized or discarded by those responsible in the new year ([2d8ab7a](https://github.com/rlei-odes/planlayer/commit/2d8ab7ace974593e343fc132bf43a13033b789f8))
* **backend:** key results and check-ins on goals, with progress, and a check for goal links a sync left behind ([6cd5980](https://github.com/rlei-odes/planlayer/commit/6cd5980eb1491f5eb31af43d017b3fd5a7088d56))
* **backend:** key results can be estimated, their progress typed in percent ([1d127cd](https://github.com/rlei-odes/planlayer/commit/1d127cdd77b343fd42e21bce9cc7fb64a6ef458d))
* **frontend:** estimated key results, check-ins added in the goal's dialog and saved with it, a month picker for due months, and Save active only after a change ([38dd60c](https://github.com/rlei-odes/planlayer/commit/38dd60c79bcf55c4d0e28c1695fe57f18b7f2d5e))
* **frontend:** export the goals page as a Markdown document ([60b9ece](https://github.com/rlei-odes/planlayer/commit/60b9ece128155a079b3091c4e9edd8d714fdd8b0))
* **frontend:** export the goals page as slides, in Planlayer's slide design ([3f8df02](https://github.com/rlei-odes/planlayer/commit/3f8df02d6d36223d483dc5945d8a511d158d8619))
* **frontend:** goals and investments taken over from the year before, with keep and discard on the goals and investments pages, and a task on Home for controllers ([889aefe](https://github.com/rlei-odes/planlayer/commit/889aefe335cc9e6e8bf2312db954e5fdd16585f9))
* **frontend:** goals page with initiatives, entity goals and cost center goals as chevron rows by level ([697f255](https://github.com/rlei-odes/planlayer/commit/697f255c37a84f96341cd22cb4a4af0523eac46a))
* **frontend:** goals show their progress and entity goals the money of the goals beneath; key results and check-ins in the goal's dialog ([13affa5](https://github.com/rlei-odes/planlayer/commit/13affa5c627e39c3df7d2aebd66b9262954ac52a))
* **frontend:** investments list marks the investments that serve a goal ([ecffe0c](https://github.com/rlei-odes/planlayer/commit/ecffe0c22de383f0c0039cb5b863926a059886b8))


### Bug Fixes

* **backend:** check contribution years, levels and kind in the goal links check ([d1bea13](https://github.com/rlei-odes/planlayer/commit/d1bea13b9c5421c7e34b09005084983ea66ed4b3))
* **backend:** keep disabled owners visible on goals and initiatives ([4fbd2ea](https://github.com/rlei-odes/planlayer/commit/4fbd2ea9c85b65c43573372cf476ca1cce75b1a3))
* **backend:** keep goals editable after an initiative they contribute to is closed ([e6f2e57](https://github.com/rlei-odes/planlayer/commit/e6f2e5719743667c5c45f84a9b73498b1c7a782d))
* **backend:** link investments with goal saves, version child edits and align goal permissions ([2324499](https://github.com/rlei-odes/planlayer/commit/2324499d1af91736286fff2dbafaa22f610bc0de))
* **backend:** maintain goal links when investments promote, move or carry over ([519cd2c](https://github.com/rlei-odes/planlayer/commit/519cd2c3af3389555ac31dddf099ce7203ac8d8a))
* **backend:** respect round scope, lock state and concurrent decisions in carry-over ([336fd26](https://github.com/rlei-odes/planlayer/commit/336fd26056fd5ad6cadbe8982139575bae390e85))
* **frontend:** goals page hints and messages cut to what each thing is ([7bd03b4](https://github.com/rlei-odes/planlayer/commit/7bd03b4158d68ceaeed1ab63f94acadec3e0d6bb))
* **frontend:** goals under an entity goal are sorted by cost center ([5ff1cc8](https://github.com/rlei-odes/planlayer/commit/5ff1cc897a468e94c24d4e22cb1e85d8b36820ce))
* **frontend:** guard goal dialogs, initiative years, stale focus and carry-over actions ([9c7fd6f](https://github.com/rlei-odes/planlayer/commit/9c7fd6f6d66215eb72606a75b5335e5ced427010))
* **frontend:** handle session expiry and errors when exporting goals ([e6961d1](https://github.com/rlei-odes/planlayer/commit/e6961d1e3f9dade3a593e867e740fa1e7b6afa8f))
* **frontend:** improve goals accessibility, contrast, MonthPicker focus and key result table layout ([1b79e54](https://github.com/rlei-odes/planlayer/commit/1b79e54b11721acd2ffde9c8279f6dc8a43f1545))
* **frontend:** investments list keeps its notes and menu aligned, the goal and threshold marks after them ([4a27c54](https://github.com/rlei-odes/planlayer/commit/4a27c54504d688c0c792383ca65a090962ff56e2))
* **frontend:** picking an initiative on the goals page no longer shifts the rows below ([8b64008](https://github.com/rlei-odes/planlayer/commit/8b64008b23728c8255c98a3faac612ecc114c8e0))
* **frontend:** polish goals formatting, progress display and slide subheading breaks ([1af0c85](https://github.com/rlei-odes/planlayer/commit/1af0c850c0c790334bacadd269d0d83e616509c8))
* **frontend:** show carry-over tasks on Home even when no other tasks are open ([1acd65e](https://github.com/rlei-odes/planlayer/commit/1acd65ecb610d92c990959bb19e4a6b9f8453e19))
* **frontend:** show goals without an entity or with a moved parent on the board and in exports ([9b3250e](https://github.com/rlei-odes/planlayer/commit/9b3250e8bb793fa956361c4f25f9213ef6980dcb))
* **store:** harden row-level security, triggers and indexes for goals and carry-over ([89f6428](https://github.com/rlei-odes/planlayer/commit/89f642870005b7965e5e45622390682939c0b43e))
* **store:** index workforce_transfer.position_id and fix new carry/goal DB test assertions ([ca85bd3](https://github.com/rlei-odes/planlayer/commit/ca85bd3b26ee51e9bcf21ebc65062d60099210eb))

## [0.11.1](https://github.com/rlei-odes/planlayer/compare/v0.11.0...v0.11.1) (2026-12-13)


### Bug Fixes

* **backend:** closing forecast months also clears sales plan values in those months ([c5d1f28](https://github.com/rlei-odes/planlayer/commit/c5d1f28b0472d87ae90f413d1beb52b50582ae1b))
* **backend:** empty workflow lists, oversized detail counts, spread overflows and unplanned figures return 422 or 404 instead of failing ([c827cbd](https://github.com/rlei-odes/planlayer/commit/c827cbdfb01dfb4756aef02a49f2f067a82ce307))
* **backend:** forecast year totals and prior-year spreading count Other customers' actuals ([d8e52f0](https://github.com/rlei-odes/planlayer/commit/d8e52f0ecd25f27497fa283cbf73644c617e4ce1))
* **backend:** sales actuals sync follows the year window and groups mid-month dates by month ([5fbba23](https://github.com/rlei-odes/planlayer/commit/5fbba233248ae596d17f780a891815daf1434d5f))
* **backend:** sales edits, line changes and prospects take locks in one order and keep edited customers' actuals ([d7312d5](https://github.com/rlei-odes/planlayer/commit/d7312d5b5d8211799a7a435259300d5fb82ccd75))
* **backend:** sales overview, cell edits and workflow actions run in batched queries and one transaction ([e8e7912](https://github.com/rlei-odes/planlayer/commit/e8e79126497a8eec96cf1563a07fe1a40a429d0b))
* **backend:** sales status skips disabled approvers, closed rounds disallow recall, and unauthorized workflow actions return 403 ([170f6e6](https://github.com/rlei-odes/planlayer/commit/170f6e608004320eb48e288f1ba3d16932c35d5c))
* **backend:** turning sales off or changing its line dimensions clears added lines ([8ef37de](https://github.com/rlei-odes/planlayer/commit/8ef37de070d6503f54c5590a1e1ad6bd141081a9))
* **backend:** two-dimension sales sheets no longer fail on empty entities, missing inner actuals or one-dimension comparisons ([3d3c0c1](https://github.com/rlei-odes/planlayer/commit/3d3c0c15ab459e59c091ba605c7c070e7235e7c0))
* **backend:** undoing a sales edit from before a line-dimension change is refused cleanly ([02f4d56](https://github.com/rlei-odes/planlayer/commit/02f4d5694d1d61e41d148df8fce3ad9ab899add8))
* **frontend:** publish button and preview summary reflect sales-only changes and removed sales ([fb9df4a](https://github.com/rlei-odes/planlayer/commit/fb9df4a7fba75030193b456faca6457d54966185))
* **frontend:** review decision buttons and sales responsibility controls guard against double clicks, stale responses and stacked banners ([2c32f75](https://github.com/rlei-odes/planlayer/commit/2c32f75d8b7cc3635c7971173118cfbae3d00d9f))
* **frontend:** sales add-line bar keeps inputs on error, refreshes prospects and resets across entities ([fc163e2](https://github.com/rlei-odes/planlayer/commit/fc163e2ee783ff6cd8548e98705a010dd888d026))
* **frontend:** sales customer detail rule follows the user's number format and separates nested form controls from radio labels ([f169887](https://github.com/rlei-odes/planlayer/commit/f16988790fa519cba5eeba3dedf542ee8f0fd6c4))
* **frontend:** sales navigation updates after round setup changes and Home status links open the chosen module ([b431641](https://github.com/rlei-odes/planlayer/commit/b431641a5841c93ec1f853638f09ec3a14860574))
* **frontend:** sales overview entity deviations use exact decimal arithmetic ([91067b8](https://github.com/rlei-odes/planlayer/commit/91067b8ea0002ff54b44d2885dc1449328a864b4))
* **frontend:** sales sheet opens cleanly on order-intake-only rounds ([465cbd6](https://github.com/rlei-odes/planlayer/commit/465cbd6033a647ac2c9923c101d4facaf023ab77))
* **frontend:** sales submit and recall guard against double clicks and entity switches, and remove buttons work by keyboard ([dd7b649](https://github.com/rlei-odes/planlayer/commit/dd7b649ce810b072be87f237c7231d1fb491bf3c))
* **store:** sales detail constraint rejects blank values for share and top, and sales triggers lock in key order ([aa57720](https://github.com/rlei-odes/planlayer/commit/aa577201265c70187bc9445dcc25cd01417fbd51))

## [0.11.0](https://github.com/rlei-odes/planlayer/compare/v0.10.0...v0.11.0) (2026-12-13)


### Features

* **backend:** carry sales lines and plan values into a new round, and plan sales in the demo ([950f4e3](https://github.com/rlei-odes/planlayer/commit/950f4e3f9caef177e79c9590ff6403f3c0ac5dfb))
* **backend:** publish sales and order intake to fact_plan_sales, with entities and the sales dimensions ([e239acb](https://github.com/rlei-odes/planlayer/commit/e239acb8a05df4fabe996147403e01114dd551a6))
* **backend:** sync business lines, customers, products, countries and sales actuals ([24683cd](https://github.com/rlei-odes/planlayer/commit/24683cd53a9538a2dcbcdc4e52b222ee084f30f4))
* **frontend:** choose how sales totals spread: evenly, like last year or by a seasonality profile ([8f1ca8a](https://github.com/rlei-odes/planlayer/commit/8f1ca8a653424568f646a0aa5a0d4438403b671d))
* **frontend:** choose the sales sheet's comparison columns: last year, the year to date or another round ([3366219](https://github.com/rlei-odes/planlayer/commit/336621936d4cf835f1b2275056dcdefba91463ac))
* **frontend:** plan customers in detail on the Sales page, with Other customers, prospects and sales planners ([e65ba98](https://github.com/rlei-odes/planlayer/commit/e65ba98090c4ca7f945a9bc52a391c34c933710a))
* **frontend:** plan sales and order intake per entity on the new Sales page ([fc50aac](https://github.com/rlei-odes/planlayer/commit/fc50aac7235b731a0cd5a12009199147aef2e539))
* **frontend:** review entities' sales on Status and Overview, and count them when a round closes ([68e4bc8](https://github.com/rlei-odes/planlayer/commit/68e4bc88eeb9dbe9577be44fa458099fa795e84e))
* **frontend:** show the sales a user plans and approves on Home, and count them in the publish warning ([540891b](https://github.com/rlei-odes/planlayer/commit/540891bf2b68aab3c249b51e6f8a7b5cf4e40398))

## [0.10.0](https://github.com/rlei-odes/planlayer/compare/v0.9.0...v0.10.0) (2026-12-09)


### Features

* **backend:** a password set for an HR user shows in the pay access log, and users who log in through the login provider no longer have a local password ([91a6eab](https://github.com/rlei-odes/planlayer/commit/91a6eab443b867db2d2677d37adaaa99427088e4))
* **backend:** admin queries on the source run only as a role that can't read Planlayer's own data; install.sql creates that source role ([4d3c12b](https://github.com/rlei-odes/planlayer/commit/4d3c12baa96702dc922adba00fd149ddf9ff8cc5))
* **backend:** PLANLAYER_TRUSTED_PROXIES names the reverse proxy, so the limit on failed logins counts per user's address behind it ([1477fed](https://github.com/rlei-odes/planlayer/commit/1477fedb6f74f88597dd0aa6f68401f101ad9b92))


### Bug Fixes

* **backend:** a CA certificate that doesn't load is refused when the login settings are saved, and fails a login with a message instead of an error ([16cc0de](https://github.com/rlei-odes/planlayer/commit/16cc0de6552ea982901a40977876c1c47fe3879f))
* **backend:** a cost center group with nothing below it shows as a group on the responsibilities page, not as a cost center ([09d3184](https://github.com/rlei-odes/planlayer/commit/09d3184d44bd28bc5d2f69b93dbd2a46fd5bf5bb))
* **backend:** a dataset the source delivers empty marks its synced members as no longer delivered ([6e8b22c](https://github.com/rlei-odes/planlayer/commit/6e8b22c17add708ae0bb1e6edb84a7161471abcb))
* **backend:** a download named after a code with quotes or non-ASCII characters gets a valid file name ([dd8f779](https://github.com/rlei-odes/planlayer/commit/dd8f7794544c48221e3d9cf288b336bc4f0f0f70))
* **backend:** a forecast's closed months publish the actuals on credit, forwarding and personnel cost accounts too ([0ba6771](https://github.com/rlei-odes/planlayer/commit/0ba6771dc891194ff0296b31e3122cae19d743c7))
* **backend:** a forecast's closed months show only actual hours, not hours planned before the month closed ([d27cd95](https://github.com/rlei-odes/planlayer/commit/d27cd950421d4878f5737ed48dc84ca2177eda53))
* **backend:** a forwarding of all costs counts accounts without a type beside cost accounts instead of dropping one of them ([e15b60a](https://github.com/rlei-odes/planlayer/commit/e15b60a43c4552cc830b4f6d4ba109a329d5b683))
* **backend:** a hierarchy change that would put a member below itself is refused instead of failing, also when a sync meets it ([c3f1fff](https://github.com/rlei-odes/planlayer/commit/c3f1fff19d1c98d2be9a8c4ee63ad8dac923150b))
* **backend:** a hung backup or restore stops after an hour, and the database tools no longer receive the pay key or other server secrets ([ccc9903](https://github.com/rlei-odes/planlayer/commit/ccc9903aa13e1a5d375803de252f385cc6737759))
* **backend:** a login test before any issuer is saved never sends the client secret from the environment ([2d5645d](https://github.com/rlei-odes/planlayer/commit/2d5645da8e7396bc3d1b33d6aae092e3886cb07d))
* **backend:** a malformed page link in the change log or a fiscal year out of range is refused instead of failing ([d215217](https://github.com/rlei-odes/planlayer/commit/d215217a7b230c458c6609bf84f6e344b17c3710))
* **backend:** a new line of a large project whose cost center is no longer planned is refused ([65ffd2e](https://github.com/rlei-odes/planlayer/commit/65ffd2ef021d42a9205b115cc4b8b04178c91325))
* **backend:** a publish compares with the output on the connection that holds its lock instead of opening more ([e41c1a1](https://github.com/rlei-odes/planlayer/commit/e41c1a119b9605c17512163d5173b4eb9fa93302))
* **backend:** a query preview takes at most its 20 rows from the source, whatever the query does to its limit ([40ca946](https://github.com/rlei-odes/planlayer/commit/40ca9464b3b6cb24ff464e7923a2c7a8ed39eba5))
* **backend:** a round's scope tells apart a cost center and an account that share a code ([6c65935](https://github.com/rlei-odes/planlayer/commit/6c65935d9f60289935d7e0f5c6f0e873a42e771a))
* **backend:** a salary file with an amount too large to store reports that row instead of failing the upload ([f0bbad3](https://github.com/rlei-odes/planlayer/commit/f0bbad3b122eeab06b5e52403fb2b3206f673a7c))
* **backend:** a schedule saved with a time that has seconds no longer runs its job right away ([a4b4351](https://github.com/rlei-odes/planlayer/commit/a4b4351b043d3f4658d260d94f0a396236ac7834))
* **backend:** a single sign-on login whose userinfo request fails is refused instead of losing the roles its groups give ([52a16eb](https://github.com/rlei-odes/planlayer/commit/52a16eb52d3442c53c0c59310a57d188aa4dcf7b))
* **backend:** a sync of a dataset with more than 65,535 members no longer fails ([231a631](https://github.com/rlei-odes/planlayer/commit/231a631af110423c5c2c5d4b0c9310f2c11a85e1))
* **backend:** a sync reports source rows without a required value as problems instead of failing, and no longer shows cost centers without an entity as changed ([d5109c6](https://github.com/rlei-odes/planlayer/commit/d5109c6c6caae393bd01f5dd7d20fdc8f4baa96a))
* **backend:** accounts at the top of the account hierarchy show on the sheet under Without group instead of failing edits and the review ([1cc0fa8](https://github.com/rlei-odes/planlayer/commit/1cc0fa8b4a2c00779fb4ba21572b585e6cf1b189))
* **backend:** add staff from HR no longer offers people whose position is on a cost center the planner can't read ([9653dd3](https://github.com/rlei-odes/planlayer/commit/9653dd3f4cfbfc3a5f15fe62078d15009597cd86))
* **backend:** an admin can remove a user's e-mail through the API ([7d434ad](https://github.com/rlei-odes/planlayer/commit/7d434ad81282c0f2fdde4b5017a527939b47d475))
* **backend:** an item whose quantity times unit price runs past 28 digits is refused instead of failing ([d9057b3](https://github.com/rlei-odes/planlayer/commit/d9057b3505f921907ef21580c7dde5c8ae9aa7f0))
* **backend:** an OpenID Connect e-mail is matched and kept only when the provider marks it verified as true or sends no such claim, not on "false" or 0 ([5a95fea](https://github.com/rlei-odes/planlayer/commit/5a95feab9a78cc35d350d9880947a3576ea2490a))
* **backend:** an OpenID Connect login completes only in the browser that started it, and each login is used once ([498089e](https://github.com/rlei-odes/planlayer/commit/498089ec4b6a451115045f9d679aea26d3c8ef2f))
* **backend:** an unreachable source, output or app store database fails after ten seconds instead of holding the request or job ([7288d82](https://github.com/rlei-odes/planlayer/commit/7288d82f289e169c399360de242af1a9c4a20ec3))
* **backend:** changing a member through the API keeps the attributes it leaves out and refuses an unknown entity ([053498b](https://github.com/rlei-odes/planlayer/commit/053498bdda58e710b21c2d349c4f78fd090a5a35))
* **backend:** changing one's password ends one's other sessions, and wrong current passwords count toward the limit on failed logins ([dcbfe30](https://github.com/rlei-odes/planlayer/commit/dcbfe3050134bc8d4c02c339799a94e83cbcad6d))
* **backend:** closing a forecast's months also clears the hours and workforce values planned in them, so closed months count their actuals only ([b380c22](https://github.com/rlei-odes/planlayer/commit/b380c22f6748074b2443c6682ece1c7de728168d))
* **backend:** concurrent staff, transfer, pay and investment changes take their locks in one order and no longer deadlock ([28dade5](https://github.com/rlei-odes/planlayer/commit/28dade556568715926e5c5e2dfbf2da507954eba))
* **backend:** deleting a seasonality profile a capacity line uses is refused with the round's name instead of failing ([c672518](https://github.com/rlei-odes/planlayer/commit/c672518ce49952a36db8e28610fd6a6f60c7152d))
* **backend:** forwardings saved at the same time can no longer form a circle, and a personnel cost account can't serve a forwarding ([1a5bcc8](https://github.com/rlei-odes/planlayer/commit/1a5bcc841989c8c2eb47a6c9f41458d6a1555b0b))
* **backend:** HR confirming pay, saving pay rules, deleting or transferring a position wait for a concurrent change instead of acting on what it replaced ([86103a7](https://github.com/rlei-odes/planlayer/commit/86103a79c2554e29190c95d4a269e9d4572f7a5e))
* **backend:** my notes on Home leave out threads on cost centers the user no longer reads, also without row-level security ([9ecd358](https://github.com/rlei-odes/planlayer/commit/9ecd35805bc1def2991443170cfab9f7ea0b1ff2))
* **backend:** one address can no longer flood single sign-on starts and block everyone's logins, and a login test's callback is answered once ([b53128f](https://github.com/rlei-odes/planlayer/commit/b53128ff788a2392194469ab4f4c4c0357d04542))
* **backend:** OpenID Connect sends the client secret only to the saved issuer, requires https:// for every provider endpoint, and follows no redirects ([ac9081f](https://github.com/rlei-odes/planlayer/commit/ac9081f9f9df06e92f3dfa7e2f927fd9f3a1cad7))
* **backend:** PLANLAYER_SESSION_HOURS below 1 is refused at start instead of logging everyone out at once ([e1f64bb](https://github.com/rlei-odes/planlayer/commit/e1f64bb714fd0fc3e27fafb4a0506fcfa3769e45))
* **backend:** position hours, rates and pay rule numbers that would round past their column, and item amounts too large to store, are refused instead of failing ([61ff6da](https://github.com/rlei-odes/planlayer/commit/61ff6da44bcfc16aec88e9c7a6dbf04fc53f69b6))
* **backend:** publishing reads the whole round in one snapshot whoever publishes, one publish writes at a time, and a preview no longer alters the output ([6c179a2](https://github.com/rlei-odes/planlayer/commit/6c179a22a1c16b54c0885b88e14a599f5b04755d))
* **backend:** row-level security is checked once the app store is migrated, not passed for good on an empty schema ([bf7c885](https://github.com/rlei-odes/planlayer/commit/bf7c885e1c25f7b2571bd932d6063256bc281dbf))
* **backend:** saving a round's account sets keeps the values forwardings and personnel costs write, instead of clearing them or asking to ([64c710a](https://github.com/rlei-odes/planlayer/commit/64c710a02d7f0e9e89b287dd26ed021c4dfdfe76))
* **backend:** scheduled syncs, publishes and backups are no longer cancelled after the five-minute limit of a request ([7255b76](https://github.com/rlei-odes/planlayer/commit/7255b765dd2fb0417db3b195e83e90f9f237c8fb))
* **backend:** single sign-on logins under way are capped, so starting them without an account can't grow the database without bound ([1bdd250](https://github.com/rlei-odes/planlayer/commit/1bdd2505274ef3416f5bc6eb5077cdcf0647f35b))
* **backend:** submitting or approving several cost centers while others plan them no longer runs into a deadlock ([2c600a5](https://github.com/rlei-odes/planlayer/commit/2c600a56c25cfb7976f5fa1068c8878a4f895446))
* **backend:** taking a cost center out of a round on the status page removes its forwarding values, so the source's edits keep working ([0a7c21b](https://github.com/rlei-odes/planlayer/commit/0a7c21b7b11d79ceb6fa905ce266d4eb8b33d410))
* **backend:** the API refuses writes from other sites, keeps its answers out of caches, and can't be framed ([7b7723d](https://github.com/rlei-odes/planlayer/commit/7b7723d390434f5aee7714fbed8e3aabb49fcfeb))
* **backend:** the update notice links only to release notes in Planlayer's repository ([d63615a](https://github.com/rlei-odes/planlayer/commit/d63615a4576585466eda9f477f46721e3f37b3b2))
* **backend:** two people saving a line's notepad at once no longer fails, and deleting a note checks its line is still read ([b50eefe](https://github.com/rlei-odes/planlayer/commit/b50eefe6fafeda31a5769bdd5f203ef37d93e3f8))
* **backend:** when the database isn't reachable at start, row-level security is checked before the first request instead of not at all ([91ecd4e](https://github.com/rlei-odes/planlayer/commit/91ecd4e73bdc7387bf6d7ef8183af438e7dba28d))
* **backend:** with a public URL set, a write is taken only from that exact origin, so an http:// page can't act on the https:// app ([1e23242](https://github.com/rlei-odes/planlayer/commit/1e23242c450fee163752df9830945fa6586bb326))
* **backend:** workforce, capacity, forwarding and investment changes take their locks in one order, so planners working at once no longer run into deadlocks ([51dcdd3](https://github.com/rlei-odes/planlayer/commit/51dcdd39a4acdfa8a4e12c49e365931f0b2a5b5a))
* **deploy:** the app container reports itself unhealthy when its API stops answering ([4b6012a](https://github.com/rlei-odes/planlayer/commit/4b6012ac8a7338f8bd7f1f9ab3463af5809911d4))
* **deploy:** the app container stops at once on docker compose down instead of being killed after ten seconds ([f0e44cf](https://github.com/rlei-odes/planlayer/commit/f0e44cf33421b694a63e12c2ec3b115d268f0538))
* **deploy:** the bundled database's first start takes passwords with @, # or quotes, and keeps them off command lines ([329c6c4](https://github.com/rlei-odes/planlayer/commit/329c6c4edb434613a96bedb1e5b6cb4072ca344e))
* **domain:** an anniversary award is no longer planned for someone who leaves before the anniversary day ([095e7f4](https://github.com/rlei-odes/planlayer/commit/095e7f478b60814805c932097fc9ce1dcb9d58e1))
* **frontend:** a cash-out schedule with an entry that isn't a number can't be saved instead of losing that entry, and leaving the page asks first ([816e59d](https://github.com/rlei-odes/planlayer/commit/816e59dd26b0e780bfb18a2bafc4dd521fd9c0db))
* **frontend:** a cycle in a scope tree stops walking instead of freezing the setup page ([acc6974](https://github.com/rlei-odes/planlayer/commit/acc6974bf150152a2b88b60bc568821111df7395))
* **frontend:** a default productive share typed just before choosing the default line is kept ([d5a3b3a](https://github.com/rlei-odes/planlayer/commit/d5a3b3adb1a4655b83e5caa64dd8d20bd24d998f))
* **frontend:** a double click on a workflow action, a login, the LDAP test, a user or member change or a new large project runs it once ([d588e14](https://github.com/rlei-odes/planlayer/commit/d588e14f0be3750524dbd33733b6c04a88475759))
* **frontend:** a failed delete, resolve or gridnote save in the notes no longer leaves an unhandled error behind ([1dc94f4](https://github.com/rlei-odes/planlayer/commit/1dc94f4bc8c6d7397e9bfd73c0be3cba791772c2))
* **frontend:** a mention whose name starts with another's is highlighted whole, change counts follow the user's number format, and a query preview with two columns of one name shows both ([6594f3e](https://github.com/rlei-odes/planlayer/commit/6594f3ecc083e21a7039a9bb0aabca1373c5c2bb))
* **frontend:** a page that fails to display shows a message with a reload button instead of an empty window ([f4ee911](https://github.com/rlei-odes/planlayer/commit/f4ee9111145d06ddae11bb442d152e7665630075))
* **frontend:** a paste from a spreadsheet on the capacity or workforce sheet no longer blanks the row below ([81c66a4](https://github.com/rlei-odes/planlayer/commit/81c66a4259e897c078d238f0cd22be20bcf160cb))
* **frontend:** a pay preview the server can't calculate says so instead of looking like it is still recalculating ([061310f](https://github.com/rlei-odes/planlayer/commit/061310fd234fd79cfb09c5610f1f3ad45dba879b))
* **frontend:** a refused input shows which field and why instead of [object Object], and an unexpected conflict answer no longer breaks the sheet ([9ac7f53](https://github.com/rlei-odes/planlayer/commit/9ac7f53986880a68545e090ccb9aef22ea8b6858))
* **frontend:** a spread, account, line or activation chosen just before switching cost center no longer draws over the next one, and a late item list or account list stays with its own ([be18b88](https://github.com/rlei-odes/planlayer/commit/be18b889241606b217f10347e7b6f6136d721b23))
* **frontend:** an expired session on the publish and setup pages shows the login again ([ea60fe5](https://github.com/rlei-odes/planlayer/commit/ea60fe5b657a601c1e752e6d63cd8ae8726ac8e5))
* **frontend:** changing a filter of the change log while older changes load no longer leaves the button stuck on Loading ([bd8e674](https://github.com/rlei-odes/planlayer/commit/bd8e674fc31bcd0fc94614f6d1aaff8f8714788e))
* **frontend:** changing the sync's entity after a preview asks for a new preview, and mapping fields by name keeps what was chosen while the preview ran ([80a4e11](https://github.com/rlei-odes/planlayer/commit/80a4e11094bd17aa101f128c398fd3ff75969490))
* **frontend:** editing a gridnote shows its amounts in the user's number format ([a31bf6a](https://github.com/rlei-odes/planlayer/commit/a31bf6abc76ec6ebde4cef0f483d3c82fa25e7c1))
* **frontend:** forwarding rates show all their decimals, a pasted 1 234,56 fills one receiver, and a cleared quantity counts as a change ([f00b836](https://github.com/rlei-odes/planlayer/commit/f00b836806be71eb4127620cc5d05d89c59943ee))
* **frontend:** forwarding shares that add up to exactly 100 % can be saved ([ff15504](https://github.com/rlei-odes/planlayer/commit/ff155042e8be73193a8db4405007f134c39c60e5))
* **frontend:** forwardings, item lists, log entries and overview figures open from the keyboard, and screen readers announce Select, the investment checkboxes and the open log entry ([9f74592](https://github.com/rlei-odes/planlayer/commit/9f745923bd9a640cf33f77e344990cff6dc766f4))
* **frontend:** item list quantities and prices are read in the user's number format, so 1,000 is a thousand ([19062d1](https://github.com/rlei-odes/planlayer/commit/19062d1e555671b7422f89cf0685d1fe360e32be))
* **frontend:** leaving a master data source not mapped yet asks before dropping the query typed for it ([89b2097](https://github.com/rlei-odes/planlayer/commit/89b20978872799a86a61ceb8a442dde238bd3b8b))
* **frontend:** leaving the page asks before dropping an unsaved note or gridnote, and a failed note send leaves no unhandled error ([a9a3a1b](https://github.com/rlei-odes/planlayer/commit/a9a3a1b67a938a914566c814c20b5c27d68d8dfc))
* **frontend:** numbers typed with a leading + or a typographic minus are read, and 1,2345 is refused instead of read as 12345 ([26a549f](https://github.com/rlei-odes/planlayer/commit/26a549f7b116d5b15589ac5ed9db30e0bc92cbd8))
* **frontend:** on the capacity workforce tab, a line chosen right after typing a percentage keeps that percentage ([7e7fc56](https://github.com/rlei-odes/planlayer/commit/7e7fc56da0c197b783af964732ccb0fd8703e4d0))
* **frontend:** page tabs and role switches tell screen readers which one is selected or on ([60d10b4](https://github.com/rlei-odes/planlayer/commit/60d10b4ccd6b0e5e841e9a9a7111829a63bbf7f0))
* **frontend:** page tabs, links to another round's page, a new round, closing the notes panel and a number format change ask before dropping unsaved changes ([55645cb](https://github.com/rlei-odes/planlayer/commit/55645cb67e5ca577fed966d588041ff7a097eab0))
* **frontend:** pay rules, contract percentages, setup numbers and deviation thresholds typed with a decimal comma are saved as typed ([1d5cc4d](https://github.com/rlei-odes/planlayer/commit/1d5cc4d837c938346949e332736978abb484b51a))
* **frontend:** productive hours on the capacity workforce tab are read in the user's number format, so 1,600 hours stay 1,600 ([9ff1270](https://github.com/rlei-odes/planlayer/commit/9ff1270d53a2d2e63f86848adfaa7326d57f5feb))
* **frontend:** quick edits on a sheet left before they saved no longer end in a false conflict, submitting waits for the last typed cell, and leaving while cells save asks first ([dcf67fa](https://github.com/rlei-odes/planlayer/commit/dcf67fa71943dee10e1d82edb57488f1c4319208))
* **frontend:** quick edits on a sheet no longer meet a false conflict when an earlier answer is drawn late ([676d8df](https://github.com/rlei-odes/planlayer/commit/676d8df244ec8f5389984fc4eab8a3a9e3c6a1ef))
* **frontend:** removing a mapping, deleting a manual member, disabling a user and removing the client secret ask before they act ([bde8737](https://github.com/rlei-odes/planlayer/commit/bde87371bcbb965661a616be2a15f338caa083d0))
* **frontend:** reopening an item list, a pay rule or a seasonality profile shows its numbers in the user's format, so a 1.234,56 user no longer saves 1.125 back as 1125 ([04b84ea](https://github.com/rlei-odes/planlayer/commit/04b84ea4fee772ccccb7972d7a863b2b7e2316c3))
* **frontend:** saving a new item list closes it, as saving an existing one does ([1ccb400](https://github.com/rlei-odes/planlayer/commit/1ccb400461fe6e57b7d6dac627a8b4f4a61c15ce))
* **frontend:** switching cost center closes the notes, item list and spread menu of the previous one's line ([44d053e](https://github.com/rlei-odes/planlayer/commit/44d053e877f3a462d6c7981248bcb226cec2dc49))
* **frontend:** switching cost center, round or dataset never shows the previous one's answer, such as one cost center's pay under another's name ([f309299](https://github.com/rlei-odes/planlayer/commit/f309299039b69d794002c05a030257e8a6a6d335))
* **frontend:** switching round or group on the item lists and deviations pages never shows an earlier answer ([bf65179](https://github.com/rlei-odes/planlayer/commit/bf65179a2cb1a7c4352456e51b57537566059707))
* **frontend:** Tab on a dialog's last control goes round to its first instead of leaving the page, and a dropdown in a dialog keeps the focus ([85f33c9](https://github.com/rlei-odes/planlayer/commit/85f33c9b576c9c6bab81a8534588f3ac877d2556))
* **frontend:** the investment types no longer count as unsaved while they load or when they can't be read ([0aaa204](https://github.com/rlei-odes/planlayer/commit/0aaa204274cd9ba9e8c272bda55520ea58a88cc3))
* **frontend:** the keyboard stays in an open dialog, which takes the focus when it opens and gives it back when it closes ([3511ced](https://github.com/rlei-odes/planlayer/commit/3511ced3c1f34bc0a69d5d3811960ca5025462de))
* **frontend:** two quick changes to an investment both save instead of the second being refused as a conflict ([c05c27b](https://github.com/rlei-odes/planlayer/commit/c05c27be4b51587323793dcc05df363d47eeff2e))
* **frontend:** typing over a new round's fiscal year no longer empties the window ([15f137a](https://github.com/rlei-odes/planlayer/commit/15f137a7a79cccf984e63def55003c91f928b5c8))
* **store:** a migration that fails while rewriting rows reports its own error instead of a follow-up one ([db04572](https://github.com/rlei-odes/planlayer/commit/db04572f844b3a649fc36b579e0cf800865ead64))


### Performance

* **backend:** a Parquet salary file with too many rows is refused before it is read into memory ([e126e79](https://github.com/rlei-odes/planlayer/commit/e126e795b2c33072f33ab50fcb618857850316fe))
* **backend:** a sync sums actuals batch by batch as the source sends them instead of holding every row at once ([4906a1a](https://github.com/rlei-odes/planlayer/commit/4906a1ae87be11f643c626ae81639f9b4b80bc79))
* **backend:** every request sets its user in one round trip to the database instead of three ([f078ee6](https://github.com/rlei-odes/planlayer/commit/f078ee617c76a14416dde7222f26dc3093a574c5))
* **backend:** group workflow actions and salary uploads read cost center statuses in one query ([2bafe91](https://github.com/rlei-odes/planlayer/commit/2bafe91edbcafa7ff96c2fea273138c113ed0232))
* **backend:** pages that list cost centers read their statuses in one query instead of one per cost center ([43939f4](https://github.com/rlei-odes/planlayer/commit/43939f40da35a8ba52b79273464bf90e71827d98))
* **frontend:** filtering the setup page's cost center and account trees stays quick on large trees ([c44b9d1](https://github.com/rlei-odes/planlayer/commit/c44b9d125132c5a611a01d3052892d506fd7abf7))
* **frontend:** opening Home reads its tasks once instead of twice ([2fa3d0f](https://github.com/rlei-odes/planlayer/commit/2fa3d0fe30ae8ebb2be6d30aba0a002dd579ad07))
* **frontend:** the app's first load is a third of its former size: each page loads when first opened ([21b276a](https://github.com/rlei-odes/planlayer/commit/21b276a9d747715e6162256666406eaa298e2201))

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

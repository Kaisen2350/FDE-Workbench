# Execution board

Working state of the build, so work can resume from here. States: READY, IN_PROGRESS, BLOCKED, REVIEW, INTEGRATED, VERIFIED. A task is VERIFIED only after the lead has integrated it and run the tests.

The lead owns `domain/`, `application/`, `infrastructure/`, `api/`, dependencies, `docs/architecture/`, this board and all merges.

| ID | Task | Owner | Files | Depends on | Done when | State |
|---|---|---|---|---|---|---|
| A1 | Domain, storage, audit, roles, sync, CSV, report, backup | Lead (A) | `flood_logistics/` except `web/` | none | 12 scenarios, sync and control tests pass on SQLite and PostgreSQL | VERIFIED |
| A2 | Shared contracts | Lead | `docs/architecture/`, `tools/render_contracts.py` | A1 | Generated tables match the code | VERIFIED |
| B1 | Device store, queue and service worker | Frontend (B) | `web/store.js`, `web/sw.js`, `web/manifest.webmanifest`, `web/icon.svg` | A2 | Contract rules 1 to 5 hold | VERIFIED |
| B2 | Operator screens in Spanish | Frontend (B) | `web/index.html`, `web/app.js`, `web/style.css` | A2 | The whole workflow can be done on a 360 px screen | VERIFIED |
| C1 | Adversarial server tests | QA (C) | `tests/test_adversarial.py` | A2 | Findings reported with a failing test each | VERIFIED |
| C2 | Browser tests, with the three mandatory offline ones | QA (C) | `tests/test_offline_browser.py` | A2; runs after B1, B2 | Pass on the integrated branch | VERIFIED |
| D1 | Threat model, operations, README, operator guide | Docs (D) | `README.md`, `docs/05-threat-model.md`, `docs/operations.md`, `docs/guia-operador.md` | A2 | Every claim matches code or a test | VERIFIED |
| D2 | Synthetic CSV datasets | Docs (D) | `examples/`, `tests/test_examples.py` | A2 | Good files import, bad files are refused | VERIFIED |
| I1 | Integration, full run on both databases, on-screen walkthrough | Lead | all | B, C, D | All tests pass; screens checked by eye | VERIFIED |
| P1 | Push the branch | Lead | none | GitHub access | Branch is on GitHub | VERIFIED |

## Review by Felix, 25 December 2026

| ID | Finding | Change | Evidence | State |
|---|---|---|---|---|
| R1 | Did not start on Python 3.11 | One f-string in `domain/policies.py` needed Python 3.12. Fixed | All 120 tests on 3.11. CI runs 3.11, 3.12 and 3.13, and compiles every file | VERIFIED |
| R2 | `site.check` without `base_version` skipped conflict detection | `site.check`, `request.update` and `delivery.report` are refused without it, online and offline. A delivery report is never judged by version alone, and the audit log keeps both versions | `test_changes_to_a_shared_record_must_say_which_version_was_on_screen`, `test_delivery_report_from_an_outdated_screen_is_kept_and_its_version_recorded` | VERIFIED |
| R3 | The real-data flag only changed a label | The flag is gone. The server refuses anything not marked as invented, and no setting changes that | `test_every_way_in_refuses_records_that_are_not_marked_as_invented`, `test_no_setting_opens_the_door_to_real_data`, `test_a_database_with_other_data_is_not_served` | VERIFIED |
| R4 | No CI for this folder | `.github/workflows/flood-logistics.yml`: server tests on three Python versions, PostgreSQL 16, and browser tests | [Runs on GitHub](https://github.com/Kaisen2350/FDE-Workbench/actions/workflows/flood-logistics.yml) | VERIFIED |
| R5 | Route sources looked verified | Each report says "Sin verificar" and "Fuente que declaró", with a warning on every screen that shows routes | `test_route_reports_are_shown_as_unverified` | VERIFIED |
| R6 | Prototype status | Shown at the top of every screen, in the README and in the demonstration script | Read by eye | VERIFIED |

Each of the tests for R2, R3 and R5 was seen to fail with its protection removed.

## Next

| ID | Task | State | What it needs |
|---|---|---|---|
| N1 | Offline test on real phones, [guide](07-trials.md) | BLOCKED | An Android phone, an iPhone and about two hours |
| N2 | Two devices under interrupted connections | VERIFIED in two desktop Chrome sessions (`test_two_devices_with_an_interrupted_connection_end_in_agreement`). BLOCKED on phones | Two phones |
| N3 | Usability test with someone new, [guide](07-trials.md#c-a-person-who-has-never-seen-it) | BLOCKED | One volunteer to begin with |
| N4 | [Demonstration](08-demostracion.md) | Script rehearsed on screen from start to finish. BLOCKED for the real one | N1 and N3 first, then an organization |
| N5 | Review of data protection | BLOCKED | A Paraguayan lawyer |
| N6 | Move the folder to `fde-reference-systems` | BLOCKED | That repository |

Out of scope for now, by Felix's decision: maps, automatic routing, AI agents and other integrations.

## Last check, 25 December 2026

- 120 tests: 111 on the server and 9 in Chrome. On PostgreSQL, 109 server tests pass and the 2 SQLite backup tests are skipped.
- The demonstration and the longer workflow were also driven on screen at 360 px.

## Update, 26 December 2026

- 121 tests: 112 on the server and 9 in a browser. The 9 also pass in Firefox and WebKit on GitHub.
- The whole demonstration was driven on screen at 390 px, over HTTPS behind Caddy on one computer.
- The report has the figures that a trial needs. They are computed on the server, so an observer must count the entries made.

## Remaining risks

1. **Offline on real phones is unproven.** Safari deletes stored data after 7 days without use unless the app is on the home screen.
2. **The invented-data check reads names, not truth.** Someone can add "demo" to a real name, or write real facts in notes and references.
3. **One person's unverified route report** is enough to show "dicen que se puede pasar". The approver must write a basis, but nothing checks it.
4. **Usability is unknown.** The rehearsal showed that the delivery form asks for litres while people count drums. It now shows both, but no outsider has used it.
5. **Every workflow rule and time limit is an assumption** from public sources. No operator has confirmed any.
6. The [threat model](05-threat-model.md) lists the rest, including unencrypted data on phones and backups.

Not checked: Safari itself, screen readers, a public HTTPS address, and the steps marked "not tested" in `operations.md`.

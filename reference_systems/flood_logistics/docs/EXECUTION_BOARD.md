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
| P1 | Push the branch and open a pull request | Lead | none | GitHub access | Branch is on GitHub | BLOCKED |

## Next

| ID | Task | Needs | State |
|---|---|---|---|
| N1 | Trial on real Android and iPhone devices over HTTPS, with a weak signal | A test address and two or more phones | BLOCKED |
| N2 | Someone who has not seen the system completes the workflow with the operator guide | One or more volunteers | BLOCKED |
| N3 | Demonstration to a potential operator, then correct the assumptions | An operator | BLOCKED |
| N4 | Review of data protection | A Paraguayan lawyer | BLOCKED |
| N5 | Move the folder to `fde-reference-systems` | That repository, with write access | BLOCKED |

## Last check, 25 December 2026

- SQLite: 113 tests pass, including 7 in Chrome. PostgreSQL: 104 pass and the 2 SQLite backup tests are skipped. The browser tests run on SQLite only.
- The whole workflow and the offline failures were also driven on screen at 360 px with the merged code.
- Not checked: real phones, Safari, Firefox, screen readers, HTTPS behind a proxy, and the steps marked "not tested" in `operations.md`.

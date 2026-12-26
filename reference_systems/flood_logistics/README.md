# Flood relief logistics

This application follows relief goods from a request, through stock, approval and dispatch, to a delivery that a second person has verified. It is meant for one small organization in Paraguay that supplies flood shelters, and for places where the connection fails. Requests, site checks, route reports and delivery reports are saved on the phone first and sent later.

It does not replace the emergency authorities. It does not direct evacuations, medical decisions or emergency dispatch, and it never says that a route is safe.

## Status

- This is a prototype. It is not ready for production. It accepts invented data only: it refuses records, places, routes and accounts that are not marked as invented, although it cannot judge free text.
- No organization, municipality or agency has agreed to use it.
- The workflow is based on [desk research](https://claude.ai/artifact/U6FzDZUY2fFDU9pNfnVuvk). Nobody has verified it in the field, and it has had no effect on any real relief work. Time limits, such as a site check being valid for 12 hours, are assumptions.
- The server has automated tests on SQLite and PostgreSQL. The interface was tested in desktop Chrome at phone size. The offline tests also pass in Firefox and in WebKit, the engine of Safari. It has not been tried on a real phone, or in Safari itself. The [execution board](docs/EXECUTION_BOARD.md) has the state of each part.
- Do not enter real personal data. A Paraguayan lawyer must review data protection first. The other conditions are at the end of the [threat model](docs/05-threat-model.md).

## Quick start

You need Python 3.11 or newer. Open a terminal in this folder, `reference_systems/flood_logistics`.

Linux or macOS:

```sh
python3 -m venv ~/flood-venv
. ~/flood-venv/bin/activate
pip install -r requirements.txt
python -m flood_logistics seed-demo
python -m flood_logistics serve --local-demo
```

Windows PowerShell:

```powershell
py -3 -m venv $HOME\flood-venv
$py = "$HOME\flood-venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -m flood_logistics seed-demo
& $py -m flood_logistics serve --local-demo
```

`seed-demo` prints one password for all the demo users. Write it down, because it is not shown again. Then open <http://127.0.0.1:8080> on the same computer and log in, for example as `demo-coordina`. Press Ctrl+C to stop.

The data is kept in `flood.sqlite3` in this folder. `seed-demo` works only on an empty database, so to start again, stop the server and delete the files whose names begin with `flood.sqlite3`. `--local-demo` works only on this computer. Phones need HTTPS, as [operations](docs/operations.md) explains.

## The workflow

1. Intake registers a request: site, item, quantity, unit, urgency and source.
2. A verifier, who must not be the person who registered it, checks it and records the verified need.
3. A coordinator proposes stock for it. An approver, who must be another person, authorizes it. Only then is the stock reserved.
4. The coordinator plans a dispatch. An approver authorizes it after a recent site check and a decision about the route.
5. The field operator records the departure and later reports what was received, with or without a connection.
6. A verifier, who must not be the person who reported, checks the evidence and verifies the delivery.
7. The warehouse accounts for anything that did not arrive. Needs that were not met stay visible.

When two devices send different versions of the same request or delivery, the server keeps both and a person decides.

## Tests

Use the same environment as above.

```sh
pip install -r requirements-dev.txt
python -m playwright install chromium
python tools/run_tests.py
```

This runs the test classes in parallel. `python -m unittest` runs the same tests one after another. Browser tests are in `tests/test_offline_browser.py` and need Chrome, Edge or the browser that Playwright installs. To choose one, put the path of the program in `FLOOD_TEST_BROWSER`. To use Firefox or the engine of Safari, install it with `python -m playwright install firefox webkit` and set `FLOOD_TEST_ENGINE` to `firefox` or `webkit`. That engine on Linux is not Safari on an iPhone. The last line of the output says how many tests were skipped.

To run them on PostgreSQL, create a database used for nothing else. **The tests erase everything in it.**

```sh
FLOOD_TEST_POSTGRES=postgresql://user:password@127.0.0.1:5432/flood_test python tools/run_tests.py
```

## Folders

| Folder | Content |
|---|---|
| `flood_logistics/domain` | Rules, records, states, units and roles |
| `flood_logistics/application` | Commands, CSV import and export, report |
| `flood_logistics/infrastructure` | Database, audit log, accounts, backup |
| `flood_logistics/api` | HTTP server |
| `flood_logistics/web` | Interface and storage on the device |
| `examples` | Invented CSV files, correct and incorrect |
| `tests`, `tools` | Automated tests, the script that runs them in parallel and the one that writes the contract tables |

## Documents

- [Operator guide, in Spanish](docs/guia-operador.md)
- [Installation and operation](docs/operations.md)
- [Threat model](docs/05-threat-model.md)
- [Minimum workflow](docs/03-minimum-workflow.md) and [first 72 hours](docs/06-first-72-hours.md)
- [Trial on phones and with a new operator](docs/07-trials.md) and [demonstration script, in Spanish](docs/08-demostracion.md)
- [Repository assessment](docs/01-repository-assessment.md)
- Contracts: [records](docs/architecture/DOMAIN_CONTRACTS.md), [API](docs/architecture/API_CONTRACTS.md), [offline sync](docs/architecture/OFFLINE_SYNC_CONTRACT.md), [states](docs/architecture/STATE_MACHINES.md)
- [Example files](examples/README.md)

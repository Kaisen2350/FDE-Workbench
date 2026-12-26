# FDE Workbench

Working code for one question that comes up in every operational AI deployment: **how do you stop a system from acting on data it misread, or on an approval nobody gave?**

It uses an invented Paraguayan exporter, with customs documents, truck weights and river drafts, because those are the kinds of records where a misplaced decimal point costs money.

**Status:** reference implementation on synthetic data. No customer has used it. It calls no language model and connects to no live system. [What is missing](#what-this-does-not-do) is listed below.

## Try it

Python 3.11 or newer.

```sh
git clone https://github.com/Kaisen2350/FDE-Workbench && cd FDE-Workbench
pip install -r requirements.txt
python run_workbench.py eval
```

`eval` sends 20 different synthetic cases through the input checks, the decision rules and the authorization check, and exits with an error if any gives the wrong answer. To see it fail, change `WEIGHT_TOLERANCE` in [`harness.py`](fde_workbench/evals/harness.py) to `1.0` and run it again.

`python run_workbench.py` starts a local web interface on http://127.0.0.1:8000. `python -m unittest discover -s tests` runs all the tests.

## What to look at

| Problem | What the code does | Where | Proof |
|---|---|---|---|
| A legacy export has `42000.50` where the system expects `42.000,50` | Quarantines the row and says why. It never stores a guess | [`legacy_connector.py`](fde_workbench/integrations/legacy_connector.py) | [`test_integrations.py`](tests/test_integrations.py) |
| A decision is marked done but nobody approved it | Refuses the record, both when it is created and when it is saved | [`decisions.py`](fde_workbench/domain/decisions.py) | [`test_events_and_decisions.py`](tests/test_events_and_decisions.py) |
| Someone edits the history | A SHA-256 chain shows edits. A hash kept outside the database also shows a rewritten or shortened chain | [`store.py`](fde_workbench/storage/store.py) | [`test_storage_hardening.py`](tests/test_storage_hardening.py) |
| An approval waits too long | Escalates to the next role on an explicit sweep, and records it | [`decisions.py`](fde_workbench/domain/decisions.py) | [`test_events_and_decisions.py`](tests/test_events_and_decisions.py) |
| A test suite that cannot fail | The tests break each rule on purpose and expect a failure | [`harness.py`](fde_workbench/evals/harness.py) | [`test_evals_and_telemetry.py`](tests/test_evals_and_telemetry.py) |

## How it fits together

```mermaid
flowchart LR
    A[Legacy CSV] --> B{Readable?}
    B -- no --> Q[Quarantine with reason]
    B -- yes --> C[Typed records with their source]
    C --> D{Rule check}
    D -- outside tolerance --> H[Hold]
    D -- within tolerance --> P[Draft]
    H --> R[Decision waits for a person]
    P --> R
    R -- authorization recorded --> X[Executed]
    R -- too slow --> E[Escalated]
    C & R & X & E --> L[(Audit chain)]
```

| Folder | Content |
|---|---|
| `fde_workbench/domain` | Records, decisions, evidence and the economic model |
| `fde_workbench/integrations` | The CSV connector |
| `fde_workbench/evals` | The rule checks |
| `fde_workbench/storage` | SQLite store and audit chain |
| `fde_workbench/api`, `ui` | Local web interface |
| `fde_workbench/domain/adapters` | Generators for agent configuration files. See the limits below |
| `case-studies` | Two worked examples with invented inputs |
| `docs` | Notes on discovery, provenance and control |

## What this does not do

- **No login.** `authorized_by` is text that the caller supplies. The code checks that an authorization exists, not who gave it. Run it on your own computer only.
- **The demo resets.** Starting the web interface reloads the synthetic company and clears the audit log.
- **The audit entry is a separate transaction.** A crash between the two writes can leave a change without its entry.
- **The platform adapters were never deployed.** They write configuration files and check their shape. The OpenAI one targets the Assistants API, which OpenAI [shut down on 26 August 2026](https://developers.openai.com/api/docs/assistants/migration).
- **The economics are arithmetic on assumptions.** No pilot has been run, so no figure in `case-studies` is a result.

[Flood relief logistics](https://github.com/Kaisen2350/FDE-Workbench/tree/flood-logistics/reference_systems/flood_logistics) is a second application that closes the first three gaps: it has accounts and roles, needs two different people for each approval, and writes the audit entry in the same transaction as the change.

## Contributing

The most useful contribution is a real mess: a CSV layout, number format or document mismatch from Mercosur trade that breaks the connector. Invent the values, keep the shape. See [CONTRIBUTING.md](CONTRIBUTING.md).

Issues are welcome in Spanish, Portuguese or English.

## License

[Apache-2.0](LICENSE)

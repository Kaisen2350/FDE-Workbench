# 1. Repository and architecture assessment

Inspected: `Kaisen2350/FDE-Workbench`, branch `main`, commit `4d3109c`, on 2026-12-25. All 79 existing tests pass on Python 3.13.

## Conclusion

Reuse the Workbench's ideas and vocabulary. Do not run operational data on its store or its API: both were built for a synthetic demonstration, and restarting the server erases what an operator entered.

## What blocks direct reuse

Each point was reproduced against the commit above, except where marked "read in code".

| Finding | Where | Consequence for relief work |
|---|---|---|
| Starting the API clears every table, including the audit log, and reseeds the AIDESA demo | `api/app.py` calls `seed_synthetic_company(store)` at import; `store.clear()` | A restart loses all requests and deliveries. An audit entry added before a restart was gone after it. |
| No login or roles. Anyone who can reach the port can reset the data | `POST /api/company/reset` returned 200 with no credentials; CORS allows every origin | No action can be attributed to an authorized person. |
| The audit entry is written in a second transaction, after the record | `add_evidence`, `add_entity` and others commit first, then call `log_audit` | With the audit write forced to fail, the record stayed with no audit entry. |
| Audit entries have no actor field | `audit_log` schema | "Who did it" depends on each caller remembering to say so. |
| Records are overwritten on ID conflict, with no version check | `ON CONFLICT(id) DO UPDATE` | Two devices editing one record would overwrite each other silently. |
| `authorized_by` is free text, and `execution_status` defaults to `EXECUTED` | `domain/decisions.py` (read in code) | Authorization is recorded, not enforced. |
| The ontology is fixed at 24 export-trade entities | `DEFINITION_OF_DONE.md`, invariant 4 | Relief entities belong outside it. |
| No packaging metadata (`pyproject.toml`) | repository root | Another repository cannot install it as a dependency. |

These are reasonable limits for a demonstration. They are listed because this application has different needs, not as defects to fix here.

## What is reused

| From the Workbench | How |
|---|---|
| Provenance vocabulary (`ProvenanceType`) | Same five values. A test compares them with the Workbench's enum. |
| SHA-256 chained audit log | Same method, extended with actor and role, and written in the same transaction as the change. |
| Evidence as a first-class record | `EvidenceItem` follows `EvidenceRecord`, without the numeric confidence score. |
| "Reported completion is not authoritative" | A reported delivery does not count as delivered until a second person verifies it. |
| Synthetic-only public data boundary (invariant 8) | Applied to all fixtures and scenarios. |
| FastAPI, Pydantic v2, SQLite in WAL mode, plain JavaScript, `unittest` | Same stack. |

## Where the code lives

The brief places vertical applications in `fde-reference-systems`. That repository was not among those visible to this work on 2026-12-25, so the application sits in `reference_systems/flood_logistics/`. It imports nothing from `fde_workbench` at runtime, so the folder can move unchanged.

**Recommendation:** create `fde-reference-systems` and move the folder there. Two parts are candidates for the shared foundation once a second application needs them: the offline outbox with conflict detection, and the audit log written in the same transaction as the change.

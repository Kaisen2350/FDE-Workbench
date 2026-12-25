# 6. Implementation plan: first 72 hours

The aim is a prototype that can be put in front of a potential operator. Each block ends with its acceptance tests passing.

| Hours | Work | Done when |
|---|---|---|
| 0–8 | Assessment, workflow, contracts, threat model. Offline protocol and server-side sync | Repeated, conflicting and rejected operations are covered by tests |
| 8–24 | Domain rules, stock ledger, roles, audit log. Allocation through verified delivery | The 12 synthetic scenarios pass |
| 24–36 | Mobile interface. Device storage and queue | The three mandatory offline tests pass in a browser |
| 36–48 | CSV import and export, audit report, backup and restore. PostgreSQL run | A restored backup matches the original and its audit log verifies |
| 48–60 | Trial on real phones over HTTPS with synthetic data. Weak-signal test. Fix what is confusing | Someone who has not seen it completes the workflow without help |
| 60–72 | Demonstration to a potential operator, if one is available. Record their corrections to the assumptions | Open questions 2 to 8 of the field document have answers, or named people to ask |

Hours 48 to 72 need people and devices. They cannot be completed by engineering alone.

## Before any real data

These are gates, not tasks for later:

1. A named organization agrees to use the system and names who may approve and dispatch.
2. A Paraguayan lawyer reviews data protection, including hosting location.
3. The app is served over HTTPS. Browsers disable offline mode without it.
4. Backups are copied to a second location, and a restore has been rehearsed there.
5. Real data stays in the operator's private environment, never in a public repository.

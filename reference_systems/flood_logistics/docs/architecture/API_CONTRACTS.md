# API contracts

All bodies are JSON. The session is an `HttpOnly` cookie. Every request that is not a GET must send the header `x-flood-client: 1`.
Errors are `{"code", "message"}`. `code` is stable. `message` is Spanish text for the operator, shown as it is.

| Method and path | Purpose |
|---|---|
| `POST /api/login` `{username, password}` | Returns `{username, roles[]}` and sets the cookie for 12 hours |
| `POST /api/logout` | Ends the session |
| `GET /api/snapshot` | Everything this person may see. The device keeps the last copy |
| `POST /api/commands` | One online command, see below |
| `POST /api/sync` `{operations: [...]}` | The device's queue, at most 200. See `OFFLINE_SYNC_CONTRACT.md` |
| `GET /api/report` | Metrics and the `pilot` figures for a trial (coordinator, auditor) |
| `GET /api/report.zip` | Report, CSV files and the full audit log (auditor) |
| `GET /api/history/{record_id}` | Audit entries of one record (coordinator, auditor) |
| `GET /api/template/{lots or requests}.csv` | Empty import file |
| `POST /api/import/{lots or requests}?commit=true` | Body is the CSV text. At most 1,000 rows. Without `commit`, only checks it. Returns `{rows, errors: [{row, message}], imported, ready}` |
| `GET /api/health` | `{ok: true}` |

Status codes: 401 not logged in, 403 not allowed, 404 not found, 409 refused by a rule, 413 too large, 422 invalid data.

## Commands

```json
{"op_id": "uuid", "command": "allocation.authorize", "payload": {"allocation_id": "ASG-…"}, "base_version": null}
```

Success: `{"outcome": "APPLIED", "id", "version", "state", …}`. Sending the same `op_id` again returns the first answer with `"repeated": true`.

`base_version` is the `version` of the record on the person's screen. Send it with `request.verify`, `request.reject`, `request.decide_duplicate`, `request.close_unmet`, `allocation.authorize`, `dispatch.authorize`, `dispatch.depart` and `delivery.verify`. When the record has changed since, the server refuses with `STALE_VERSION`, so nobody approves something they did not see. `null` skips this check for these eight. `request.update`, `site.check` and `delivery.report` always need it, see [offline sync](OFFLINE_SYNC_CONTRACT.md).

<!-- generated: commands -->
| Command | Roles | Offline | Payload |
|---|---|---|---|
| `request.create` | COORDINATOR, FIELD, INTAKE, VERIFIER | yes | `shelter_id`, `lines`, `urgency`, `channel`, `source_reference`, `needed_by`?, `notes`?, `owner`?, `provenance`? |
| `request.update` | COORDINATOR, FIELD, INTAKE, VERIFIER | yes | `request_id`, `lines`, `urgency`, `needed_by`?, `notes`? |
| `request.decide_duplicate` | VERIFIER |  | `request_id`, `is_duplicate`, `reason` |
| `request.verify` | VERIFIER |  | `request_id`, `source_checked`, `location_checked`, `quantity_checked`, `urgency_checked`, `method`, `lines` |
| `request.reject` | VERIFIER |  | `id`, `reason` |
| `request.assign_owner` | COORDINATOR |  | `request_id`, `owner` |
| `request.close_unmet` | COORDINATOR |  | `id`, `reason` |
| `site.create` | ADMIN, COORDINATOR |  | `id`, `name`, `district`, `provenance`? |
| `site.check` | COORDINATOR, FIELD, VERIFIER | yes | `shelter_id`, `location`, `status`, `source` |
| `site.set_authorization` | VERIFIER |  | `shelter_id`, `status`, `source` |
| `route.report` | COORDINATOR, FIELD, VERIFIER | yes | `route`, `status`, `source`, `notes`?, `provenance`? |
| `item.create` | ADMIN, WAREHOUSE |  | `id`, `name`, `category`, `base_unit`, `packs`?, `contents`?, `provenance`? |
| `lot.receive` | WAREHOUSE |  | `item_id`, `warehouse`, `supplied_by_org_id`, `amount`, `unit`, `expires_on`?, `source_document`, `provenance`? |
| `lot.adjust` | WAREHOUSE |  | `lot_id`, `counted_base`, `reason` |
| `lot.set_status` | WAREHOUSE |  | `id`, `state`, `reason` |
| `allocation.propose` | COORDINATOR |  | `request_id`, `line_id`, `lot_id`, `amount`, `unit` |
| `allocation.authorize` | APPROVER |  | `allocation_id`, `note`? |
| `allocation.reject` | APPROVER |  | `id`, `reason` |
| `allocation.release` | APPROVER, COORDINATOR |  | `id`, `reason` |
| `vehicle.create` | ADMIN, COORDINATOR |  | `id`, `label`, `mode`, `lent_by_org_id`?, `provenance`? |
| `vehicle.set_status` | COORDINATOR, WAREHOUSE |  | `id`, `state`, `reason` |
| `dispatch.plan` | COORDINATOR |  | `shelter_id`, `allocation_ids`, `vehicle_id`, `operator`, `route` |
| `dispatch.authorize` | APPROVER |  | `dispatch_id`, `route_basis`, `accept_uncertain_route`? |
| `dispatch.cancel` | APPROVER, COORDINATOR |  | `id`, `reason` |
| `dispatch.depart` | FIELD, WAREHOUSE |  | `dispatch_id` |
| `dispatch.fail` | COORDINATOR, FIELD |  | `id`, `reason` |
| `dispatch.record_cost` | COORDINATOR |  | `amount_pyg`, `document`, `dispatch_id` |
| `delivery.report` | FIELD | yes | `dispatch_id`, `lines`, `receiver_role`, `receiver_ref`?, `evidence`? |
| `delivery.add_evidence` | COORDINATOR, FIELD, VERIFIER |  | `kind`, `reference`, `description`?, `confirmation_id` |
| `delivery.choose` | VERIFIER |  | `confirmation_id`, `reason` |
| `delivery.verify` | VERIFIER |  | `confirmation_id`, `lines`, `note`? |
| `goods.account` | WAREHOUSE |  | `dispatch_id`, `lines`, `reason` |
| `exception.resolve` | COORDINATOR |  | `id`, `reason` |
| `conflict.resolve` | COORDINATOR, VERIFIER |  | `conflict_id`, `choice`, `reason` |
| `organization.create` | ADMIN |  | `id`, `name`, `is_sen`?, `provenance`? |
<!-- end -->

Values: `urgency` CRITICAL, HIGH, NORMAL. `channel` PHONE, MESSAGE, LIST, IN_PERSON. Site `status` OPEN, FULL, EVACUATED, CLOSED, UNKNOWN. Municipal `status` ENABLED, NOT_ENABLED, PENDING, UNKNOWN. Route `status` PASSABLE, RESTRICTED, CLOSED. `receiver_role` SITE_COORDINATOR, COMMITTEE_MEMBER, MUNICIPAL_STAFF, OTHER. Evidence `kind` SIGNED_RECEIPT, PHOTO_REFERENCE, PHONE_CONFIRMATION, VISUAL_CHECK, DOCUMENT. References match `[A-Za-z0-9._:/-]`, no spaces.

## Snapshot

`generated_at`, `policy`, `me {username, roles}`, `items`, `organizations`, `sites`, `requests`, `dispatches`, `allocations`, `confirmations`, `evidence`, `vehicles`. **Present only when the role may read them:** `lots`, `routes`, `exceptions`, `conflicts`, `users`. Field operators receive only their own requests and dispatches.

Records have the fields in `DOMAIN_CONTRACTS.md`, plus:

- `sites[]`: `current_check` (or null) and `municipal_status`. For `INTAKE`, `WAREHOUSE` and `ADMIN`, only the current check is sent, and its location reads "Reservada para su rol".
- `requests[]`: `overdue`, and `progress` by `line_id`: `{need, proposed, authorized, in_transit, delivered, uncovered, undelivered}`.
- `lots[]`: `on_hand`, `reserved`, `free`, and `problem` (Spanish text, or null).
- `routes[]`: `{route, verification, reporters, assessment, reports[]}`. `verification` is always `UNVERIFIED`, because `source` is whatever the reporter typed. `reporters` counts the people who reported. Screens must show both the word and that the source is only a claim.

## Synthetic data only

The server refuses with `SYNTHETIC_ONLY`: a `provenance` other than `SYNTHETIC`; an organization, site, district, warehouse, route or location whose text does not contain "demo", "ficticio" or "inventado"; and any coordinates. The rules are in `application/synthetic_gate.py`. No setting changes them.

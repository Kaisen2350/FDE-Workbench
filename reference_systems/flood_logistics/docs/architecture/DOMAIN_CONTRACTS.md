# Domain contracts

Source of truth: `flood_logistics/domain/models.py`. The tables here are generated from it by `tools/render_contracts.py`, and a test fails when they differ.

## Layers

`domain` holds rules and imports no storage or web code. `application` runs commands. `infrastructure` stores and audits. `api` handles HTTP. `web` runs on the device.

## Rules every record follows

- Common fields: `id`, `version`, `provenance`, `created_by`, `created_at`. `version` rises by one on each change.
- Unknown fields are refused, so personal data cannot arrive under a new field name.
- Free text is refused when it contains an ID number, a mobile phone or an e-mail address, and so are record codes that contain one. **A person's name cannot be detected**, so screens must tell the operator not to write one.
- Quantities are decimals sent as **strings**, exact to one thousandth. `base_amount` and every stock or progress figure are in the item's `base_unit`.
- Times are UTC in ISO 8601. Screens show Paraguay time (UTC−3).
- `created_by`, `owner`, `operator` and similar fields hold staff usernames. Recipients appear only as a role and an anonymous reference.

## Records

<!-- generated: records -->
| Record | Fields beyond the common ones (`?` = optional or has a default) |
|---|---|
| CoordinationOrganization | `name`, `is_sen`? |
| ResourceItem | `name`, `category`, `base_unit`, `packs`?, `contents`? |
| InventoryLot | `item_id`, `warehouse`, `supplied_by_org_id`, `received_amount`, `received_unit`, `received_base`, `expires_on`?, `source_document`, `state`? |
| Shelter | `name`, `district`, `checks`?, `authorizations`? |
| ReliefRequest | `shelter_id`, `lines`, `urgency`, `channel`, `source_reference`, `needed_by`?, `notes`?, `owner`, `captured_at`, `state`?, `possible_duplicate_of`?, `duplicate_of`?, `not_duplicates`?, `verification`?, `close_reason`? |
| Allocation | `request_id`, `line_id`, `lot_id`, `item_id`, `base_amount`, `state`?, `authorized_by`?, `authorized_at`?, `decision_note`?, `dispatch_id`?, `delivered`?, `returned`?, `lost`? |
| Vehicle | `label`, `mode`, `lent_by_org_id`?, `state`? |
| RouteCondition | `route`, `status`, `source`, `observed_at`, `notes`? |
| Dispatch | `shelter_id`, `allocation_ids`, `vehicle_id`, `operator`, `route`, `state`?, `route_decision`?, `approved_check_id`?, `departed_at`?, `failure_reason`?, `cost`? |
| EvidenceItem | `confirmation_id`, `kind`, `reference`, `description`?, `captured_at` |
| DeliveryConfirmation | `dispatch_id`, `lines`, `receiver_role`, `receiver_ref`?, `captured_at`, `state`?, `verified_by`?, `verified_at`?, `verification_note`? |
| ExceptionRecord | `kind`, `subject`?, `description`, `refs`?, `owner`?, `state`?, `resolution`?, `resolved_by`?, `resolved_at`? |
| SyncConflict | `command`, `record_id`, `base_version`, `server_version`, `server_copy`, `device_copy`, `captured_by`, `captured_at`, `exception_id`, `state`?, `choice`?, `reason`? |
<!-- end -->

## Units

<!-- generated: units -->
| Code | Dimension | Conversion |
|---|---|---|
| `unidad` | COUNT | 1 × smallest unit |
| `g` | MASS | 1 × smallest unit |
| `kg` | MASS | 1000 × smallest unit |
| `ml` | VOLUME | 1 × smallest unit |
| `l` | VOLUME | 1000 × smallest unit |
| `m` | LENGTH | 1 × smallest unit |
| `m2` | AREA | 1 × smallest unit |
| `caja` | PACK | only as each item defines it |
| `bolsa` | PACK | only as each item defines it |
| `paquete` | PACK | only as each item defines it |
| `bidon` | PACK | only as each item defines it |
| `palet` | PACK | only as each item defines it |
<!-- end -->

"Kit" is not a unit. An item whose name contains "kit" must list its `contents`.

## Rules worth knowing

| Rule | Behaviour |
|---|---|
| SEN eligibility | Applies only when the item is `SHELTER_MATERIAL` **and** the lot came from an organization with `is_sen`. The site must then be `ENABLED`. All other aid is unaffected |
| Fresh site check | Needed to authorize and to depart. Default 12 hours. Status must be `OPEN` or `FULL` |
| Site moved | Departure is refused if the location changed after authorization |
| Route assessment | `NO_REPORTS`, `STALE`, `CONFLICTING`, `REPORTED_PASSABLE`, `REPORTED_RESTRICTED` or `REPORTED_CLOSED`. Never "safe". Anything but `REPORTED_PASSABLE` needs a named person's explicit acceptance; `REPORTED_CLOSED` cannot be accepted |
| Two people | Proposer and authorizer differ. Planner and authorizer differ. Reporter and verifier of a delivery differ |
| Stock | Reserved on authorization, issued on departure, returned only when someone counts it back |
| Delivered | Counts only after verification with evidence |

The 12-hour, 6-hour (route reports) and 72-hour (duplicate search) limits, and the overdue times, are assumptions. No operator has confirmed them.

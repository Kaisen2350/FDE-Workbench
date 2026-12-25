# Offline sync contract

Offline is the normal path, not a fallback. Losing a request or a delivery confirmation is the worst failure this system can have.

## Device rules

1. **Save first.** An offline-capable command is written to IndexedDB, and the write has completed, before the screen says "saved" and before any network call. This holds with a connection too.
2. **One path.** The commands `request.create`, `request.update`, `site.check`, `route.report` and `delivery.report` always go through the queue and `POST /api/sync`. All others use `POST /api/commands` and need a connection.
3. **Nothing disappears by itself.** An operation leaves the "to resolve" list only when the server answered `APPLIED`, or when a person dismisses it. Applied operations stay visible for 7 days as sent.
4. **Logging out or an expired session never deletes the queue.** Operations wait for the user who captured them. Logging out does delete that person's snapshot.
5. If the device cannot store the operation, it says so plainly and keeps the form filled in.

## Operation

| Field | Meaning |
|---|---|
| `op_id` | UUID made on the device. The key for sending safely twice |
| `command`, `payload` | As in `API_CONTRACTS.md` |
| `base_version` | `version` of the record on screen when the person started. Required for `request.update`, `site.check` and `delivery.report`: without it the server refuses with `BASE_VERSION_REQUIRED`, on every path. `request.create` and `route.report` only add records and need none |
| `captured_at` | Device time with time zone. Required |
| `captured_by` | Username. Required. The server refuses another user's operation with `WRONG_USER` |
| `device_id` | Random ID created once per installation |

A new request's ID is known before sending: `PED-` plus the first 12 hexadecimal characters of `op_id`, without dashes, in capitals.

## Answers, one per operation and in order

| `outcome` | Meaning | Device state |
|---|---|---|
| `APPLIED` | Stored. `repeated: true` if it had arrived before | `SENT` |
| `CONFLICT` | Both versions are stored on the server and a person must choose. Nothing was overwritten | `CONFLICT`, visible until dismissed |
| `REJECTED` | Not stored, with `code` and `message` | `REJECTED`, visible. The person can copy it into a new form or dismiss it |
| `RETRY` | Server error | stays `PENDING` |

No answer, a 401 or a 5xx: everything stays `PENDING`. After a 401 the screen asks the person to log in and says how many entries are waiting. `WRONG_USER` also stays `PENDING`.

## What counts as a conflict

- **`request.update`** when `base_version` is not the current version and the content differs. Both copies go into a `SyncConflict`. The request cannot be verified until someone chooses.
- **`delivery.report`** is never judged by its version alone. A dispatch also changes for reasons that say nothing about the delivery, such as a recorded cost, and refusing a true report would be worse. The audit entry keeps `base_version` and the dispatch's version on arrival. It is a conflict when another report for that dispatch has different quantities. Both become `DISPUTED`.
- **`delivery.report`** for a dispatch already closed. Kept as a `SyncConflict`.
- **`site.check`** based on an old version that disagrees with a recent check. Both are kept, and dispatch to that site stops until someone checks again.

## Device storage

IndexedDB database `flood`, version 1:

| Store | Key | Content |
|---|---|---|
| `queue` | `op_id` | The operation, plus `state`, `seq` (creation order), `attempts`, `answer`, `sent_at` |
| `cache` | `name` | `snapshot:<username>`, `session` (`{username, roles}`), `device_id` |

`web/store.js` is the only file that touches IndexedDB. It exports an object `Store` on `window` with promise-returning functions: `enqueue(command, payload, base_version)`, `list()`, `sync()`, `dismiss(op_id)`, `saveSnapshot(s)`, `loadSnapshot()`, `session()`, `setSession(s)`. Only one tab sends at a time (`navigator.locks`). Batches hold at most 20 operations. The device asks for persistent storage.

The service worker caches the application files only. It never caches `/api/` answers.

Offline mode needs a secure context: HTTPS, or `localhost`.

On an iPhone the app must be added to the home screen and used from there. Safari deletes a site's stored data, the queue included, [after 7 days without anyone using the site](https://webkit.org/tracking-prevention/). Not verified on a device.

## Always on screen

The number waiting, the number needing attention, whether there is a connection, and when data was last received.

## Test hooks

Browser tests use `data-testid`. These names are part of the contract:

| Hook | Element |
|---|---|
| `login-user`, `login-password`, `login-submit` | Login form |
| `sync-status` | Bar with attributes `data-pending`, `data-attention`, `data-online` (`true` or `false`) |
| `sync-now` | Button that sends the queue |
| `nav-new-request`, `nav-requests`, `nav-stock`, `nav-dispatches`, `nav-sites`, `nav-exceptions`, `nav-queue`, `nav-report` | Navigation, shown by role |
| `request-form` with fields named `shelter_id`, `item_id`, `amount`, `unit`, `urgency`, `channel`, `source_reference`, `notes`; `request-save` | New and edit request |
| `request-<id>`, then `request-edit` in its detail | Request in the list |
| `dispatch-<id>`, then `delivery-open` in its detail | Dispatch in the list |
| `delivery-form` with fields `received-<allocation_id>`, `receiver_role`, `evidence_kind`, `evidence_reference`; `delivery-save` | Delivery report |
| `queue-item` with `data-state` and `data-command` | Entry in the queue screen |
| `conflict-<id>`, `conflict-keep-server`, `conflict-apply-device`, `conflict-reason` | Conflict decision |
| `action-<command>` | Button that starts any other command, for example `action-allocation.authorize` |
| `notice` | Last message to the operator |

## Mandatory acceptance tests

Run in a real browser against a real server:

1. A request can be created and saved with no network connection.
2. A delivery confirmation survives an application restart while offline.
3. Two devices update the same request independently, and synchronization detects the conflict.

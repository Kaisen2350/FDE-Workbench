# 3. Minimum viable workflow

One organization, one or more warehouses, requests made for sites rather than for named families. Everything below is a design based on [desk research](https://claude.ai/artifact/U6FzDZUY2fFDU9pNfnVuvk). No operator has confirmed it.

| Step | Who | Works offline | What the system insists on |
|---|---|---|---|
| 1. Register request | Intake | **Yes** | Site, item, quantity, unit, urgency, source and an accountable owner |
| 2. Verify | Verifier, not the person who registered it | No | Source, location, quantity and urgency each checked. A possible duplicate must be decided first |
| 3. Check stock | Anyone with access | Last synced copy | Expired, quarantined and reserved stock is not offered |
| 4. Propose allocation | Coordinator | No | Never more than the verified need or the free stock |
| 5. Authorize allocation | Approver, not the proposer | No | Stock is reserved only at this point |
| 6. Plan and authorize dispatch | Dispatcher plans, approver authorizes | No | Free vehicle, responsible operator, fresh site check, human decision on the route |
| 7. Depart, then report delivery | Field operator | Departure no, **delivery yes** | Quantity received for every item |
| 8. Verify delivery | Verifier, not the reporter | No | At least one evidence item |
| 9. Exceptions | Coordinator | No | Every shortfall is returned, lost or explained. Unmet need stays visible |
| 10. Report | Auditor, coordinator | No | Every figure traces to the audit log |

Site checks and edits to an unverified request also work offline.

## Rules from the approved field findings

- **Municipal authorization.** Each site records whether the municipality enabled it, with source and time. Only shelter materials provided by SEN require it. Other aid to a site that is not enabled goes ahead.
- **Relocation.** Dispatch and departure need a site check (location and operational status) no older than 12 hours. The 12 hours is an assumption and is configurable. Earlier locations and checks are kept.
- **Quantities.** Item, quantity and unit are always required. Units come from a fixed list. A pack converts only if that item defines the pack's contents. An item called "kit" must list what it contains.
- **Offline.** See below.

## Offline comes first

Every intake, edit, site check and delivery report is written to durable storage on the device before any network call, online or not. There is one path, so the offline path is exercised all day.

1. The device saves the operation with a unique ID, the user, the time and the version of the record it was based on.
2. When the server is reachable, the device sends its queue. Sending twice has the same effect as sending once.
3. The server answers per operation: **applied**, **conflict** or **rejected**. The device deletes nothing until it has an answer. Rejected and conflicting entries stay on screen until a person deals with them.
4. If the record changed after the device last saw it, the server keeps both versions, changes nothing, and opens an exception for a person to decide.

Three acceptance tests are mandatory, and run in a real browser:

- A request can be created and saved with no network connection.
- A delivery confirmation survives an application restart while offline.
- Two devices update the same request independently, and synchronization detects the conflict.

Allocation and dispatch authorization need a connection on purpose. Two disconnected approvers could otherwise promise the same stock.

## Left out on purpose

Route planning, maps, automatic allocation suggestions, messaging, photo storage, recipient records, and links to other organizations' systems.

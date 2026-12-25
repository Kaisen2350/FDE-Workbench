# State machines

Source of truth: `flood_logistics/domain/states.py`. Any change not listed is refused with `INVALID_TRANSITION`, and every change is audited with the person who made it.

<!-- generated: states -->
### ReliefRequest

| From | To |
|---|---|
| RECEIVED | DUPLICATE, REJECTED, VERIFIED |
| VERIFIED | CLOSED_UNMET, FULFILLED |
| FULFILLED | final |
| CLOSED_UNMET | final |
| DUPLICATE | final |
| REJECTED | final |

### Allocation

| From | To |
|---|---|
| PROPOSED | AUTHORIZED, REJECTED |
| AUTHORIZED | DISPATCHED, RELEASED |
| DISPATCHED | SETTLED |
| SETTLED | final |
| REJECTED | final |
| RELEASED | final |

### Dispatch

| From | To |
|---|---|
| PLANNED | AUTHORIZED, CANCELLED |
| AUTHORIZED | AUTHORIZED, CANCELLED, IN_TRANSIT |
| IN_TRANSIT | DELIVERY_REPORTED, FAILED |
| DELIVERY_REPORTED | DELIVERED, DELIVERED_WITH_DISCREPANCY, DELIVERY_CONFLICT |
| DELIVERY_CONFLICT | DELIVERY_REPORTED |
| DELIVERED | final |
| DELIVERED_WITH_DISCREPANCY | final |
| FAILED | final |
| CANCELLED | final |

### DeliveryConfirmation

| From | To |
|---|---|
| REPORTED | DISPUTED, VERIFIED |
| DISPUTED | REPORTED, SUPERSEDED |
| VERIFIED | final |
| SUPERSEDED | final |
| CORROBORATING | final |

### Vehicle

| From | To |
|---|---|
| AVAILABLE | ASSIGNED, OUT_OF_SERVICE |
| ASSIGNED | AVAILABLE, OUT_OF_SERVICE |
| OUT_OF_SERVICE | AVAILABLE |

### InventoryLot

| From | To |
|---|---|
| AVAILABLE | QUARANTINED, UNAVAILABLE |
| QUARANTINED | AVAILABLE, UNAVAILABLE |
| UNAVAILABLE | AVAILABLE |

### ExceptionRecord

| From | To |
|---|---|
| OPEN | RESOLVED |
| RESOLVED | final |

### SyncConflict

| From | To |
|---|---|
| OPEN | RESOLVED |
| RESOLVED | final |
<!-- end -->

## Notes

- `AUTHORIZED` to `AUTHORIZED` on a dispatch is a new authorization, needed when the site or the route changed.
- `CORROBORATING` is a second delivery report with the same quantities. It is kept and changes nothing.
- A dispatched allocation becomes `SETTLED` when delivered, returned and lost add up to what left the warehouse.
- `DISPATCH_FAILED`, `PARTIAL_DELIVERY`, conflicts, duplicates and missing evidence close when the cause is dealt with. Writing a note does not close them.

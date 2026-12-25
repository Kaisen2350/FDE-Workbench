"""Who may do what. The command name is the permission."""

from enum import Enum
from typing import Dict, FrozenSet, Iterable


class Role(str, Enum):
    INTAKE = "INTAKE"
    VERIFIER = "VERIFIER"
    WAREHOUSE = "WAREHOUSE"
    COORDINATOR = "COORDINATOR"
    APPROVER = "APPROVER"
    FIELD = "FIELD"
    AUDITOR = "AUDITOR"
    ADMIN = "ADMIN"


R = Role


def _r(*roles: Role) -> FrozenSet[Role]:
    return frozenset(roles)


PERMISSIONS: Dict[str, FrozenSet[Role]] = {
    # Requests
    "request.create": _r(R.INTAKE, R.VERIFIER, R.COORDINATOR, R.FIELD),
    "request.update": _r(R.INTAKE, R.VERIFIER, R.COORDINATOR, R.FIELD),
    "request.decide_duplicate": _r(R.VERIFIER),
    "request.verify": _r(R.VERIFIER),
    "request.reject": _r(R.VERIFIER),
    "request.assign_owner": _r(R.COORDINATOR),
    "request.close_unmet": _r(R.COORDINATOR),
    # Sites and routes
    "site.create": _r(R.ADMIN, R.COORDINATOR),
    "site.check": _r(R.VERIFIER, R.FIELD, R.COORDINATOR),
    "site.set_authorization": _r(R.VERIFIER),
    "route.report": _r(R.FIELD, R.VERIFIER, R.COORDINATOR),
    # Stock
    "item.create": _r(R.ADMIN, R.WAREHOUSE),
    "lot.receive": _r(R.WAREHOUSE),
    "lot.adjust": _r(R.WAREHOUSE),
    "lot.set_status": _r(R.WAREHOUSE),
    # Allocation and dispatch
    "allocation.propose": _r(R.COORDINATOR),
    "allocation.authorize": _r(R.APPROVER),
    "allocation.reject": _r(R.APPROVER),
    "allocation.release": _r(R.COORDINATOR, R.APPROVER),
    "vehicle.create": _r(R.ADMIN, R.COORDINATOR),
    "vehicle.set_status": _r(R.COORDINATOR, R.WAREHOUSE),
    "dispatch.plan": _r(R.COORDINATOR),
    "dispatch.authorize": _r(R.APPROVER),
    "dispatch.cancel": _r(R.COORDINATOR, R.APPROVER),
    "dispatch.depart": _r(R.FIELD, R.WAREHOUSE),
    "dispatch.fail": _r(R.FIELD, R.COORDINATOR),
    "dispatch.record_cost": _r(R.COORDINATOR),
    # Delivery
    "delivery.report": _r(R.FIELD),
    "delivery.add_evidence": _r(R.FIELD, R.VERIFIER, R.COORDINATOR),
    "delivery.choose": _r(R.VERIFIER),
    "delivery.verify": _r(R.VERIFIER),
    "goods.account": _r(R.WAREHOUSE),
    # Follow-up
    "exception.resolve": _r(R.COORDINATOR),
    "conflict.resolve": _r(R.VERIFIER, R.COORDINATOR),
    # Setup
    "organization.create": _r(R.ADMIN),
    # Reading
    "read.requests": _r(R.INTAKE, R.VERIFIER, R.WAREHOUSE, R.COORDINATOR, R.APPROVER, R.AUDITOR),
    "read.stock": _r(R.WAREHOUSE, R.COORDINATOR, R.APPROVER, R.AUDITOR),
    "read.dispatches": _r(R.VERIFIER, R.WAREHOUSE, R.COORDINATOR, R.APPROVER, R.AUDITOR),
    "read.routes": _r(R.FIELD, R.VERIFIER, R.COORDINATOR, R.APPROVER),
    "read.exceptions": _r(R.VERIFIER, R.WAREHOUSE, R.COORDINATOR, R.APPROVER, R.AUDITOR),
    "read.report": _r(R.COORDINATOR, R.AUDITOR),
    "read.audit": _r(R.AUDITOR),
    "import.lots": _r(R.WAREHOUSE),
    "import.requests": _r(R.INTAKE, R.COORDINATOR),
}


def allowed(roles: Iterable[Role], permission: str) -> bool:
    return bool(PERMISSIONS[permission] & set(roles))

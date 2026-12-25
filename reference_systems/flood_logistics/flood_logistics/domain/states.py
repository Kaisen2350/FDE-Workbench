"""Every legal state change. Anything not listed here is refused."""

from typing import Dict, FrozenSet

from flood_logistics.domain.errors import DomainError


def _t(**rows: str) -> Dict[str, FrozenSet[str]]:
    return {state: frozenset(targets.split()) for state, targets in rows.items()}


TRANSITIONS: Dict[str, Dict[str, FrozenSet[str]]] = {
    "ReliefRequest": _t(
        RECEIVED="VERIFIED DUPLICATE REJECTED",
        VERIFIED="FULFILLED CLOSED_UNMET",
        FULFILLED="", CLOSED_UNMET="", DUPLICATE="", REJECTED=""),
    "Allocation": _t(
        PROPOSED="AUTHORIZED REJECTED",
        AUTHORIZED="DISPATCHED RELEASED",
        DISPATCHED="SETTLED",
        SETTLED="", REJECTED="", RELEASED=""),
    "Dispatch": _t(
        PLANNED="AUTHORIZED CANCELLED",
        AUTHORIZED="AUTHORIZED IN_TRANSIT CANCELLED",  # may be authorized again if the site or route changed
        IN_TRANSIT="DELIVERY_REPORTED FAILED",
        DELIVERY_REPORTED="DELIVERED DELIVERED_WITH_DISCREPANCY DELIVERY_CONFLICT",
        DELIVERY_CONFLICT="DELIVERY_REPORTED",
        DELIVERED="", DELIVERED_WITH_DISCREPANCY="", FAILED="", CANCELLED=""),
    "DeliveryConfirmation": _t(
        REPORTED="VERIFIED DISPUTED",
        DISPUTED="REPORTED SUPERSEDED",
        VERIFIED="", SUPERSEDED="", CORROBORATING=""),
    "Vehicle": _t(
        AVAILABLE="ASSIGNED OUT_OF_SERVICE",
        ASSIGNED="AVAILABLE OUT_OF_SERVICE",
        OUT_OF_SERVICE="AVAILABLE"),
    "InventoryLot": _t(
        AVAILABLE="QUARANTINED UNAVAILABLE",
        QUARANTINED="AVAILABLE UNAVAILABLE",
        UNAVAILABLE="AVAILABLE"),
    "ExceptionRecord": _t(OPEN="RESOLVED", RESOLVED=""),
    "SyncConflict": _t(OPEN="RESOLVED", RESOLVED=""),
}


def check_transition(kind: str, current: str, target: str) -> None:
    if target not in TRANSITIONS[kind].get(current, frozenset()):
        raise DomainError("INVALID_TRANSITION", f"No se puede pasar de {current} a {target}.")

"""Read models. Each person receives only the sections their role can read."""

from datetime import datetime, timedelta
from typing import Any, Dict, List

from flood_logistics.application.handlers import PARAGUAY, line_progress
from flood_logistics.application.service import Actor, Service
from flood_logistics.domain import models as m
from flood_logistics.domain import policies
from flood_logistics.domain.errors import DomainError, NotAuthorized
from flood_logistics.domain.roles import allowed
from flood_logistics.infrastructure.repository import Repository


def _dump(record: m.Record) -> Dict[str, Any]:
    return record.model_dump(mode="json")


def is_overdue(request: m.ReliefRequest, now: datetime, policy: policies.Policy) -> bool:
    if request.state not in ("RECEIVED", "VERIFIED"):
        return False
    late = now - request.captured_at > timedelta(hours=policy.overdue_hours[request.urgency.value])
    return late or bool(request.needed_by and now.astimezone(PARAGUAY).date() > request.needed_by)


def snapshot(service: Service, actor: Actor) -> Dict[str, Any]:
    """Everything this person's device needs, in one response it can keep for offline use."""
    now, policy = service.clock(), service.policy
    can = lambda permission: allowed(actor.roles, permission)  # noqa: E731
    with service.db.reading() as tx:
        repo = Repository(tx, now)
        requests = repo.list(m.ReliefRequest)
        if not can("read.requests"):
            requests = [r for r in requests if r.created_by == actor.username]
        dispatches = repo.list(m.Dispatch)
        if not can("read.dispatches"):
            dispatches = [d for d in dispatches if d.operator == actor.username]
        out: Dict[str, Any] = {
            "generated_at": now.isoformat(), "policy": policy.model_dump(),
            "me": {"username": actor.username, "roles": sorted(r.value for r in actor.roles)},
            "items": [_dump(x) for x in repo.list(m.ResourceItem)],
            "organizations": [_dump(x) for x in repo.list(m.CoordinationOrganization)],
            "sites": [_site(s, any(can(p) for p in ("site.check", "dispatch.authorize", "read.audit"))) for s in repo.list(m.Shelter)],
            "requests": [{**_dump(r), "overdue": is_overdue(r, now, policy),
                          "progress": {k: {n: str(v) for n, v in p.items()} for k, p in line_progress(repo, r).items()}}
                         for r in requests],
            "dispatches": [_dump(d) for d in dispatches],
        }
        ids = {d.id for d in dispatches}
        everything = can("read.dispatches")
        out["allocations"] = [_dump(a) for a in repo.list(m.Allocation) if everything or a.dispatch_id in ids]
        confirmations = [x for x in repo.list(m.DeliveryConfirmation) if x.dispatch_id in ids]
        out["confirmations"] = [_dump(x) for x in confirmations]
        shown = {x.id for x in confirmations}
        out["evidence"] = [_dump(x) for x in repo.list(m.EvidenceItem) if x.confirmation_id in shown]
        vehicles = {d.vehicle_id for d in dispatches}
        out["vehicles"] = [_dump(v) for v in repo.list(m.Vehicle) if everything or v.id in vehicles]
        if can("read.stock"):
            out["lots"] = _lots(repo, now)
        if can("read.routes"):
            reports = repo.list(m.RouteCondition)
            if not everything:
                mine = {d.route for d in dispatches}
                reports = [r for r in reports if r.route in mine or r.created_by == actor.username]
            routes = sorted({r.route for r in reports} | {d.route for d in dispatches})
            # Each source is whatever its author typed. Nothing in the system checks it, so the answer says so.
            out["routes"] = [{"route": route, "verification": "UNVERIFIED",
                              "reporters": len({r.created_by for r in reports if r.route == route}),
                              "assessment": policies.assess_route([r for r in reports if r.route == route], now, policy),
                              "reports": [_dump(r) for r in reports if r.route == route][-10:]} for route in routes]
        if can("read.exceptions"):
            out["exceptions"] = [_dump(e) for e in repo.list(m.ExceptionRecord)]
            out["conflicts"] = [_dump(x) for x in repo.list(m.SyncConflict, state="OPEN")]
        if can("allocation.propose") or can("request.assign_owner"):
            out["users"] = [{"username": u, "roles": r.split(",")} for u, r in
                            tx.all("SELECT username, roles FROM users WHERE active = 1 ORDER BY username")]
    return out


def _site(site: m.Shelter, with_location: bool) -> Dict[str, Any]:
    """Roles that do not need to find a site see its state but not where it is or was."""
    checks = site.checks if with_location else [
        c.model_copy(update={"location": m.Location(description="Reservada para su rol")}) for c in site.checks if c is site.current_check]
    shown = site.model_copy(update={"checks": checks})
    return {**_dump(shown), "current_check": shown.current_check.model_dump(mode="json") if shown.current_check else None,
            "municipal_status": site.municipal_status.value}


def _lots(repo: Repository, now: datetime) -> List[Dict[str, Any]]:
    stock, today, out = repo.stock_all(), now.astimezone(PARAGUAY).date(), []
    for lot in repo.list(m.InventoryLot):
        on_hand, reserved = stock[lot.id]
        problem = policies.lot_problem(lot, today)
        out.append({**_dump(lot), "on_hand": str(on_hand), "reserved": str(reserved),
                    "free": "0" if problem else str(on_hand - reserved), "problem": problem})
    return out


def history(service: Service, actor: Actor, record_id: str) -> List[Dict[str, Any]]:
    if not allowed(actor.roles, "read.audit") and not allowed(actor.roles, "read.report"):
        raise NotAuthorized()
    with service.db.reading() as tx:
        rows = tx.all("SELECT seq, at, actor, command, outcome, record_kind, from_state, to_state, details FROM audit_log "
                      "WHERE record_id = ? ORDER BY seq", (record_id,))
    if not rows:
        raise DomainError("NOT_FOUND", "No hay historial para ese registro.")
    return [dict(zip(("seq", "at", "actor", "command", "outcome", "record_kind", "from_state", "to_state", "details"), r))
            for r in rows]

"""The operational report. Every figure is computed from stored records and the audit log."""

import io
import json
import zipfile
from datetime import datetime
from decimal import Decimal
from statistics import median
from typing import Any, Dict, List, Optional

from flood_logistics.application.csv_io import write_csv
from flood_logistics.application.handlers import line_progress
from flood_logistics.application.queries import is_overdue
from flood_logistics.application.service import Actor, Service
from flood_logistics.domain import models as m
from flood_logistics.domain.errors import NotAuthorized
from flood_logistics.domain.roles import allowed
from flood_logistics.infrastructure import audit
from flood_logistics.infrastructure.repository import Repository

ZERO = Decimal(0)


def _hours(pairs: List[tuple]) -> Dict[str, Any]:
    values = [(end - start).total_seconds() / 3600 for start, end in pairs]
    return {"median_hours": round(median(values), 2) if values else None, "count": len(values)}


def _rate(part: int, whole: int) -> Dict[str, Any]:
    return {"rate": round(part / whole, 4) if whole else None, "part": part, "whole": whole}


def build(service: Service, actor: Actor) -> Dict[str, Any]:
    if not allowed(actor.roles, "read.report"):
        raise NotAuthorized()
    now = service.clock()
    with service.db.reading() as tx:
        return _build(Repository(tx, now), now, service)


def _build(repo: Repository, now: datetime, service: Service) -> Dict[str, Any]:
    requests, allocations = repo.list(m.ReliefRequest), repo.list(m.Allocation)
    dispatches, exceptions = repo.list(m.Dispatch), repo.list(m.ExceptionRecord)
    items = {i.id: i for i in repo.list(m.ResourceItem)}
    confirmations = {x.dispatch_id: x for x in repo.list(m.DeliveryConfirmation, state="VERIFIED")}
    counted = [r for r in requests if r.verification]
    first_allocation: Dict[str, datetime] = {}
    for a in allocations:
        if a.authorized_at:
            first_allocation[a.request_id] = min(a.authorized_at, first_allocation.get(a.request_id, a.authorized_at))

    rows, full_lines, all_lines = [], 0, 0
    for r in requests:
        progress = line_progress(repo, r)
        for line in r.lines:
            p = progress[line.line_id]
            if r.verification and p["need"]:
                all_lines += 1
                full_lines += p["undelivered"] == 0
            rows.append([r.id, r.provenance.value, r.shelter_id, line.item_id, items[line.item_id].base_unit, line.base_amount,
                         line.verified_base, p["authorized"], p["in_transit"], p["delivered"],
                         p["undelivered"] if r.verification else None, r.state, r.urgency.value, r.owner,
                         r.captured_at.isoformat(), r.verification.verified_at.isoformat() if r.verification else None,
                         is_overdue(r, now, service.policy), r.close_reason])

    departed = [d for d in dispatches if d.departed_at]
    delivered = [d for d in departed if d.id in confirmations]
    costed = [d for d in delivered if d.cost]
    proposals = repo.tx.one("SELECT COUNT(*) FROM audit_log WHERE command = 'allocation.propose' AND outcome = 'APPLIED' AND record_kind = 'Allocation'")[0]
    refused = sum(1 for (details,) in repo.tx.all(
        "SELECT details FROM audit_log WHERE command = 'allocation.propose' AND outcome = 'REFUSED'")
        if json.loads(details)["code"] == "DUPLICATE_ALLOCATION")
    over = 0
    for r in counted:
        for p in line_progress(repo, r).values():
            over += p["proposed"] + p["authorized"] + p["in_transit"] + p["delivered"] > p["need"]
    unaccounted = [{"allocation_id": a.id, "dispatch_id": a.dispatch_id, "item_id": a.item_id,
                    "amount": str(a.base_amount - a.delivered - a.returned - a.lost), "unit": items[a.item_id].base_unit}
                   for a in allocations if a.state == "DISPATCHED"
                   and repo.get(m.Dispatch, a.dispatch_id).state in ("FAILED", "DELIVERED_WITH_DISCREPANCY")]
    open_kinds: Dict[str, int] = {}
    for e in exceptions:
        if e.state == "OPEN":
            open_kinds[e.kind.value] = open_kinds.get(e.kind.value, 0) + 1
    records: List[m.Record] = [*requests, *dispatches, *repo.list(m.InventoryLot)]
    cost: Optional[float] = round(sum(d.cost.amount_pyg for d in costed) / len(costed)) if costed else None
    return {
        "generated_at": now.isoformat(),
        "synthetic_only": all(r.provenance == m.Provenance.SYNTHETIC for r in records),
        "audit": audit.verify(repo.tx),
        "metrics": {
            "request_to_verification": _hours([(r.captured_at, r.verification.verified_at) for r in counted]),
            "verification_to_allocation": _hours([(r.verification.verified_at, first_allocation[r.id])
                                                  for r in counted if r.id in first_allocation]),
            "fulfillment_rate": _rate(full_lines, all_lines),
            "delivery_confirmation_rate": _rate(len(delivered), len(departed)),
            "inventory_discrepancies": sum(e.kind == m.ExceptionKind.STOCK_DISCREPANCY for e in exceptions),
            "goods_lost_lines": sum(a.lost > ZERO for a in allocations),
            "goods_unaccounted": unaccounted,
            "duplicate_allocations": {"stored": int(over), "attempts_refused": refused, "proposals_accepted": proposals},
            "overdue_requests": sum(is_overdue(r, now, service.policy) for r in requests),
            "cost_per_verified_delivery": {"average_pyg": cost, "deliveries_with_documented_cost": len(costed),
                                           "verified_deliveries": len(delivered)},
        },
        "open_exceptions": open_kinds,
        "request_rows": rows,
    }


REQUEST_COLUMNS = ["request_id", "provenance", "site_id", "item_id", "unit", "requested", "verified_need", "authorized", "in_transit",
                   "delivered_verified", "undelivered", "state", "urgency", "owner", "captured_at", "verified_at", "overdue", "close_reason"]


def export_zip(service: Service, actor: Actor) -> bytes:
    """Report, requests, dispatches, exceptions, stock and the full audit log, as open files."""
    if not allowed(actor.roles, "read.audit"):
        raise NotAuthorized()
    now = service.clock()
    with service.db.reading() as tx:
        repo = Repository(tx, now)
        report = _build(repo, now, service)
        rows = report.pop("request_rows")
        stock = repo.stock_all()
        files = {
            "requests.csv": write_csv(REQUEST_COLUMNS, rows),
            # Routes are left out: this file travels, and routes are operationally sensitive.
            "dispatches.csv": write_csv(
                ["dispatch_id", "site_id", "vehicle_id", "operator", "state", "planned_by", "authorized_by", "departed_at", "failure_reason"],
                [[d.id, d.shelter_id, d.vehicle_id, d.operator, d.state, d.created_by, d.route_decision.decided_by if d.route_decision else "",
                  d.departed_at.isoformat() if d.departed_at else "", d.failure_reason] for d in repo.list(m.Dispatch)]),
            "allocations.csv": write_csv(
                ["allocation_id", "request_id", "line_id", "lot_id", "item_id", "amount", "state", "proposed_by", "authorized_by",
                 "delivered_verified", "returned", "lost", "dispatch_id"],
                [[a.id, a.request_id, a.line_id, a.lot_id, a.item_id, a.base_amount, a.state, a.created_by, a.authorized_by,
                  a.delivered, a.returned, a.lost, a.dispatch_id] for a in repo.list(m.Allocation)]),
            "exceptions.csv": write_csv(
                ["exception_id", "kind", "state", "description", "opened_by", "opened_at", "resolution", "resolved_by"],
                [[e.id, e.kind.value, e.state, "" if e.kind == m.ExceptionKind.CONFLICTING_ROUTE else e.description, e.created_by,
                  e.created_at.isoformat(), e.resolution, e.resolved_by] for e in repo.list(m.ExceptionRecord)]),
            "stock.csv": write_csv(
                ["lot_id", "item_id", "warehouse", "supplied_by", "received", "on_hand", "reserved", "expires_on", "state", "source_document"],
                [[x.id, x.item_id, x.warehouse, x.supplied_by_org_id, x.received_base, *stock[x.id], x.expires_on, x.state, x.source_document]
                 for x in repo.list(m.InventoryLot)]),
        }
        # JSON lines, unmodified, so the hash chain can be checked by someone else.
        audit_rows = tx.all(f"SELECT {', '.join(audit.COLUMNS)} FROM audit_log ORDER BY seq")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("report.json", json.dumps(report, ensure_ascii=False, indent=2, default=str))
        for name, content in files.items():
            archive.writestr(name, content)
        archive.writestr("audit_log.jsonl", "\n".join(audit.canonical(dict(zip(audit.COLUMNS, row))) for row in audit_rows))
    return out.getvalue()

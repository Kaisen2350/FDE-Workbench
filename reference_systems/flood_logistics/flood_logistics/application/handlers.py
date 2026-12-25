"""What each command does. Every write goes through Repository, which audits it."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional

from flood_logistics.application import commands as c
from flood_logistics.domain import models as m
from flood_logistics.domain import policies
from flood_logistics.domain.errors import DomainError
from flood_logistics.domain.roles import allowed
from flood_logistics.domain.units import check_precision, to_base
from flood_logistics.infrastructure.repository import Repository

ZERO = Decimal(0)
PARAGUAY = timezone(timedelta(hours=-3))  # UTC-3 all year since October 2024


@dataclass
class Context:
    repo: Repository
    actor: Any
    policy: policies.Policy
    now: datetime
    captured_at: datetime
    op: c.Operation

    @property
    def user(self) -> str:
        return self.actor.username

    @property
    def today(self):
        return self.now.astimezone(PARAGUAY).date()

    def other_person(self, first: Optional[str], action: str) -> None:
        if self.policy.require_two_people and first == self.user:
            raise DomainError("SAME_PERSON", f"Otra persona debe {action}.")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


def done(record: m.Record, **extra: Any) -> Dict[str, Any]:
    return {"id": record.id, "version": record.version, "state": getattr(record, "state", ""), **extra}


def _own_dispatch(ctx: Context, dispatch: m.Dispatch) -> None:
    if not allowed(ctx.actor.roles, "read.dispatches") and dispatch.operator != ctx.user:
        raise DomainError("NOT_YOUR_DISPATCH", "Este despacho está a cargo de otra persona.")


# Exceptions

def open_exception(repo: Repository, kind: str, description: str, refs: Dict[str, str], owner: str = "") -> m.ExceptionRecord:
    subject = next(iter(refs.values()), "")
    for existing in repo.list(m.ExceptionRecord, state="OPEN", parent=subject):
        if existing.kind.value == kind and existing.refs == refs:
            return existing
    return repo.add(m.ExceptionRecord(id=new_id("EXC"), kind=kind, subject=subject, description=description, refs=refs, owner=owner))


def open_exceptions(repo: Repository, kind: str, subject: str) -> List[m.ExceptionRecord]:
    """`subject` is the first reference given to open_exception: the record that needs fixing."""
    return [e for e in repo.list(m.ExceptionRecord, state="OPEN", parent=subject) if e.kind.value == kind]


def close_exceptions(ctx: Context, kind: str, resolution: str, subject: str) -> None:
    for record in open_exceptions(ctx.repo, kind, subject):
        record.resolution, record.resolved_by, record.resolved_at = resolution, ctx.user, ctx.now
        ctx.repo.update(record, "RESOLVED")


def store_conflict(ctx: Context, record: m.Record, device_copy: dict, message: str) -> Dict[str, Any]:
    """Keep both versions and change nothing else."""
    exception = open_exception(ctx.repo, "SYNC_CONFLICT", message,
                               {"record_id": record.id, "op_id": ctx.op.op_id})
    conflict = ctx.repo.add(m.SyncConflict(
        id=new_id("CNF"), command=ctx.op.command, record_id=record.id, base_version=ctx.op.base_version,
        server_version=record.version, server_copy=record.model_dump(mode="json"), device_copy=device_copy,
        captured_by=ctx.user, captured_at=ctx.captured_at, exception_id=exception.id))
    return {"outcome": "CONFLICT", "id": record.id, "conflict_id": conflict.id, "message": message}


# Requests

def _lines(repo: Repository, lines: List[c.LineInput]) -> List[m.RequestLine]:
    if len({line.item_id for line in lines}) != len(lines):
        raise DomainError("REPEATED_ITEM", "Cada artículo va una sola vez por pedido.")
    out = []
    for number, line in enumerate(lines, start=1):
        item = repo.get(m.ResourceItem, line.item_id)
        out.append(m.RequestLine(line_id=f"L{number}", item_id=item.id, amount=line.amount, unit=line.unit,
                                 base_amount=to_base(line.amount, line.unit, item.base_unit, item.packs)))
    return out


def _known_user(repo: Repository, username: str) -> str:
    if not repo.tx.one("SELECT 1 FROM users WHERE username = ? AND active = 1", (username,)):
        raise DomainError("UNKNOWN_USER", f"No hay un usuario activo «{username}».")
    return username


def _flag_duplicate(ctx: Context, request: m.ReliefRequest) -> None:
    match = policies.find_duplicate(request, ctx.repo.site_requests(request.shelter_id), ctx.policy)
    request.possible_duplicate_of = match.id if match else None
    if match:
        same = policies.same_quantities(request, match)
        open_exception(ctx.repo, "POSSIBLE_DUPLICATE" if same else "CONFLICTING_QUANTITY",
                       f"El pedido {request.id} coincide con {match.id} en sitio y artículo"
                       + ("." if same else ", con cantidades distintas."),
                       {"request_id": request.id, "other_id": match.id}, request.owner)


def create_request(ctx: Context, data: c.CreateRequest) -> Dict[str, Any]:
    ctx.repo.get(m.Shelter, data.shelter_id)
    request = m.ReliefRequest(
        # The ID comes from the operation, so the device knows it before it has a connection.
        id=f"PED-{ctx.op.op_id.replace('-', '')[:12].upper()}", provenance=data.provenance, shelter_id=data.shelter_id,
        lines=_lines(ctx.repo, data.lines), urgency=data.urgency, channel=data.channel,
        source_reference=data.source_reference, needed_by=data.needed_by, notes=data.notes,
        owner=_known_user(ctx.repo, data.owner or ctx.user), captured_at=ctx.captured_at)
    _flag_duplicate(ctx, request)
    ctx.repo.add(request)
    return done(request, possible_duplicate_of=request.possible_duplicate_of)


def _editable(request: m.ReliefRequest) -> dict:
    return {"lines": [(x.item_id, x.base_amount) for x in request.lines], "urgency": request.urgency,
            "needed_by": request.needed_by, "notes": request.notes}


def update_request(ctx: Context, data: c.UpdateRequest) -> Dict[str, Any]:
    request = ctx.repo.get(m.ReliefRequest, data.request_id)
    if not allowed(ctx.actor.roles, "read.requests") and request.created_by != ctx.user:
        raise DomainError("NOT_YOUR_REQUEST", "Este pedido lo registró otra persona.")
    if ctx.op.base_version is None:
        raise DomainError("BASE_VERSION_REQUIRED", "Falta la versión sobre la que se hizo el cambio.")
    changed = request.model_copy(deep=True)
    changed.lines, changed.urgency = _lines(ctx.repo, data.lines), data.urgency
    changed.needed_by, changed.notes = data.needed_by, data.notes
    if ctx.op.base_version != request.version:
        if _editable(changed) == _editable(request):
            return done(request, unchanged=True)
        return store_conflict(ctx, request, data.model_dump(mode="json"),
                              f"El pedido {request.id} cambió en otro dispositivo. Se guardaron las dos versiones.")
    if request.state != "RECEIVED":
        raise DomainError("ALREADY_VERIFIED", "El pedido ya fue verificado o cerrado. Registre un pedido nuevo.")
    _apply_request_change(ctx, request, changed)
    return done(changed)


def _apply_request_change(ctx: Context, before: m.ReliefRequest, changed: m.ReliefRequest) -> None:
    for kind in ("POSSIBLE_DUPLICATE", "CONFLICTING_QUANTITY"):
        close_exceptions(ctx, kind, "El pedido cambió y se comparó de nuevo.", changed.id)
    _flag_duplicate(ctx, changed)
    ctx.repo.update(changed, before=_editable(before), after=_editable(changed))


def decide_duplicate(ctx: Context, data: c.DecideDuplicate) -> Dict[str, Any]:
    request = ctx.repo.get(m.ReliefRequest, data.request_id)
    if not request.possible_duplicate_of:
        raise DomainError("NO_DUPLICATE_FLAG", "Este pedido no está marcado como posible duplicado.")
    for kind in ("POSSIBLE_DUPLICATE", "CONFLICTING_QUANTITY"):
        close_exceptions(ctx, kind, data.reason, request.id)
    if data.is_duplicate:
        request.duplicate_of, request.close_reason = request.possible_duplicate_of, data.reason
        ctx.repo.update(request, "DUPLICATE", reason=data.reason)
    else:
        request.not_duplicates.append(request.possible_duplicate_of)
        request.possible_duplicate_of = None
        # There may be a second look-alike behind the one just decided.
        _flag_duplicate(ctx, request)
        ctx.repo.update(request, decision="NOT_A_DUPLICATE", reason=data.reason)
    return done(request)


def _blocking(repo: Repository, request: m.ReliefRequest) -> None:
    if open_exceptions(repo, "SYNC_CONFLICT", request.id):
        raise DomainError("OPEN_CONFLICT", "Primero hay que decidir entre las dos versiones de este pedido.")
    if open_exceptions(repo, "POSSIBLE_DUPLICATE", request.id) \
            or open_exceptions(repo, "CONFLICTING_QUANTITY", request.id):
        raise DomainError("DUPLICATE_UNDECIDED", "Primero hay que decidir si este pedido es un duplicado.")


def verify_request(ctx: Context, data: c.VerifyRequest) -> Dict[str, Any]:
    request = ctx.repo.get(m.ReliefRequest, data.request_id)
    ctx.other_person(request.created_by, "verificar este pedido")
    _blocking(ctx.repo, request)
    if not (data.source_checked and data.location_checked and data.quantity_checked and data.urgency_checked):
        raise DomainError("INCOMPLETE_VERIFICATION", "Hay que verificar origen, ubicación, cantidad y urgencia.")
    verified = {line.line_id: line.verified_base for line in data.lines}
    if sorted(line.line_id for line in data.lines) != sorted(line.line_id for line in request.lines):
        raise DomainError("INCOMPLETE_VERIFICATION", "Falta la cantidad verificada de algún artículo.")
    if not any(verified.values()):
        raise DomainError("INCOMPLETE_VERIFICATION", "Ninguna cantidad fue verificada. Rechace el pedido.")
    for line in request.lines:
        item = ctx.repo.get(m.ResourceItem, line.item_id)
        line.verified_base = check_precision(verified[line.line_id], item.base_unit)
    request.verification = m.RequestVerification(
        **data.model_dump(exclude={"request_id", "lines"}), verified_by=ctx.user, verified_at=ctx.now)
    ctx.repo.update(request, "VERIFIED", changed_quantities=[
        x.line_id for x in request.lines if x.verified_base != x.base_amount])
    return done(request)


def reject_request(ctx: Context, data: c.WithReason) -> Dict[str, Any]:
    request = ctx.repo.get(m.ReliefRequest, data.id)
    _blocking(ctx.repo, request)
    request.close_reason = data.reason
    return done(ctx.repo.update(request, "REJECTED", reason=data.reason))


def assign_owner(ctx: Context, data: c.AssignOwner) -> Dict[str, Any]:
    request = ctx.repo.get(m.ReliefRequest, data.request_id)
    before, request.owner = request.owner, _known_user(ctx.repo, data.owner)
    return done(ctx.repo.update(request, before=before, after=data.owner))


def line_progress(repo: Repository, request: m.ReliefRequest) -> Dict[str, Dict[str, Decimal]]:
    """Where each line's verified need stands. Goods from a failed trip no longer count toward it."""
    out = {line.line_id: {"need": line.verified_base or ZERO, "proposed": ZERO, "authorized": ZERO,
                          "in_transit": ZERO, "delivered": ZERO} for line in request.lines}
    for a in repo.list(m.Allocation, parent=request.id):
        row = out[a.line_id]
        row["delivered"] += a.delivered
        if a.state == "PROPOSED":
            row["proposed"] += a.base_amount
        elif a.state == "AUTHORIZED":
            row["authorized"] += a.base_amount
        elif a.state == "DISPATCHED" and repo.get(m.Dispatch, a.dispatch_id or "").state in (
                "IN_TRANSIT", "DELIVERY_REPORTED", "DELIVERY_CONFLICT"):
            row["in_transit"] += a.base_amount
    for row in out.values():
        row["uncovered"] = max(ZERO, row["need"] - row["proposed"] - row["authorized"] - row["in_transit"] - row["delivered"])
        row["undelivered"] = max(ZERO, row["need"] - row["delivered"])
    return out


def close_unmet(ctx: Context, data: c.WithReason) -> Dict[str, Any]:
    request = ctx.repo.get(m.ReliefRequest, data.id)
    progress = line_progress(ctx.repo, request)
    if any(p["proposed"] or p["authorized"] or p["in_transit"] for p in progress.values()):
        raise DomainError("STILL_ACTIVE", "Hay asignaciones o entregas en curso para este pedido.")
    request.close_reason = data.reason
    ctx.repo.update(request, "CLOSED_UNMET", reason=data.reason,
                    undelivered={k: str(p["undelivered"]) for k, p in progress.items()})
    open_exception(ctx.repo, "UNMET_NEED", f"El pedido {request.id} se cerró con necesidades sin cubrir.",
                   {"request_id": request.id}, request.owner)
    return done(request)


# Sites and routes

def create_site(ctx: Context, data: c.CreateSite) -> Dict[str, Any]:
    return done(ctx.repo.add(m.Shelter(**data.model_dump())))


def _place(location: m.Location) -> tuple:
    return " ".join(location.description.lower().split()), location.latitude, location.longitude


def check_site(ctx: Context, data: c.CheckSite) -> Dict[str, Any]:
    site = ctx.repo.get(m.Shelter, data.shelter_id)
    before = site.current_check
    check = m.SiteCheck(id=new_id("CHK"), location=data.location, status=data.status, source=data.source,
                        observed_at=ctx.captured_at, received_at=ctx.now, recorded_by=ctx.user)
    stale = ctx.op.base_version is not None and ctx.op.base_version != site.version
    differs = before is not None and (_place(before.location), before.status) != (_place(check.location), check.status)
    recent = before is not None and abs(check.observed_at - before.observed_at) <= timedelta(hours=ctx.policy.site_check_hours)
    site.checks.append(check)
    ctx.repo.update(site, check_id=check.id, previous_check=before.id if before else None,
                    relocated=bool(before and _place(before.location) != _place(check.location)))
    if stale and differs and recent:
        message = f"Dos verificaciones recientes del sitio {site.id} no coinciden. Se guardaron ambas."
        open_exception(ctx.repo, "CONFLICTING_SITE_CHECK", message, {"shelter_id": site.id})
        return done(site, outcome="CONFLICT", message=message)
    if site.current_check is check:
        close_exceptions(ctx, "CONFLICTING_SITE_CHECK", f"Verificación nueva {check.id}", site.id)
    return done(site)


def set_authorization(ctx: Context, data: c.SetAuthorization) -> Dict[str, Any]:
    site = ctx.repo.get(m.Shelter, data.shelter_id)
    before = site.municipal_status
    site.authorizations.append(m.MunicipalAuthorization(
        status=data.status, source=data.source, verified_at=ctx.now, verified_by=ctx.user))
    ctx.repo.update(site, before=before, after=data.status)
    if data.status == m.MunicipalStatus.ENABLED:
        close_exceptions(ctx, "SITE_NOT_ENABLED", "La municipalidad habilitó el sitio.", site.id)
    return done(site)


def _route_assessment(ctx: Context, route: str) -> str:
    return policies.assess_route(ctx.repo.list(m.RouteCondition, parent=route), ctx.now, ctx.policy)


def report_route(ctx: Context, data: c.ReportRoute) -> Dict[str, Any]:
    report = ctx.repo.add(m.RouteCondition(id=new_id("RUT"), observed_at=ctx.captured_at, **data.model_dump()))
    assessment = _route_assessment(ctx, data.route)
    if assessment == "CONFLICTING":
        open_exception(ctx.repo, "CONFLICTING_ROUTE", f"Hay informes recientes que no coinciden sobre {data.route}.",
                       {"route": data.route})
    else:
        close_exceptions(ctx, "CONFLICTING_ROUTE", "Los informes recientes coinciden.", data.route)
    return done(report, assessment=assessment)


# Stock

def create_item(ctx: Context, data: c.CreateItem) -> Dict[str, Any]:
    return done(ctx.repo.add(m.ResourceItem(**data.model_dump())))


def receive_lot(ctx: Context, data: c.ReceiveLot) -> Dict[str, Any]:
    item = ctx.repo.get(m.ResourceItem, data.item_id)
    ctx.repo.get(m.CoordinationOrganization, data.supplied_by_org_id)
    if any(lot.item_id == item.id and lot.warehouse == data.warehouse and lot.supplied_by_org_id == data.supplied_by_org_id
           and lot.expires_on == data.expires_on for lot in ctx.repo.list(m.InventoryLot, parent=data.source_document)):
        raise DomainError("LOT_ALREADY_RECEIVED", f"El comprobante {data.source_document} ya fue cargado para {item.name}.")
    base = to_base(data.amount, data.unit, item.base_unit, item.packs)
    lot = ctx.repo.add(m.InventoryLot(
        id=new_id("LOT"), received_amount=data.amount, received_unit=data.unit, received_base=base,
        **data.model_dump(exclude={"amount", "unit"})))
    ctx.repo.move_stock(lot.id, "RECEIVE", data.source_document, on_hand=base)
    return done(lot)


def adjust_lot(ctx: Context, data: c.AdjustLot) -> Dict[str, Any]:
    lot = ctx.repo.get(m.InventoryLot, data.lot_id)
    counted = check_precision(data.counted_base, ctx.repo.get(m.ResourceItem, lot.item_id).base_unit)
    on_hand, reserved = ctx.repo.stock(lot.id)
    if counted < reserved:
        raise DomainError("RESERVED_STOCK", "El conteo es menor que lo ya reservado. Libere asignaciones primero.",
                          "STOCK_DISCREPANCY", {"lot_id": lot.id})
    if counted != on_hand:
        ctx.repo.move_stock(lot.id, "ADJUST", data.reason, on_hand=counted - on_hand)
        open_exception(ctx.repo, "STOCK_DISCREPANCY",
                       f"El conteo del lote {lot.id} fue {counted} y el registro decía {on_hand}. Motivo: {data.reason}",
                       {"lot_id": lot.id, "op_id": ctx.op.op_id})
    return done(lot, difference=str(counted - on_hand))


def set_lot_status(ctx: Context, data: c.SetState) -> Dict[str, Any]:
    return done(ctx.repo.update(ctx.repo.get(m.InventoryLot, data.id), data.state, reason=data.reason))


# Allocation

def _usable_lot(ctx: Context, lot_id: str, site: m.Shelter) -> m.InventoryLot:
    lot = ctx.repo.get(m.InventoryLot, lot_id)
    problem = policies.lot_problem(lot, ctx.today)
    if problem:
        raise DomainError("LOT_UNUSABLE", problem, "LOT_UNUSABLE", {"lot_id": lot.id})
    policies.check_sen_rule(ctx.repo.get(m.ResourceItem, lot.item_id),
                            ctx.repo.get(m.CoordinationOrganization, lot.supplied_by_org_id), site)
    return lot


def _free_stock(ctx: Context, lot: m.InventoryLot, wanted: Decimal) -> None:
    on_hand, reserved = ctx.repo.stock(lot.id)
    if wanted > on_hand - reserved:
        raise DomainError("INSUFFICIENT_STOCK", f"Quedan {on_hand - reserved} libres en el lote y se piden {wanted}.",
                          "INSUFFICIENT_STOCK", {"lot_id": lot.id})


def propose_allocation(ctx: Context, data: c.ProposeAllocation) -> Dict[str, Any]:
    request = ctx.repo.get(m.ReliefRequest, data.request_id)
    if request.state != "VERIFIED":
        raise DomainError("REQUEST_NOT_VERIFIED", "Solo se asigna a pedidos verificados.")
    line = next((x for x in request.lines if x.line_id == data.line_id), None)
    if line is None:
        raise DomainError("NOT_FOUND", "Ese artículo no está en el pedido.")
    lot = _usable_lot(ctx, data.lot_id, ctx.repo.get(m.Shelter, request.shelter_id))
    if lot.item_id != line.item_id:
        raise DomainError("WRONG_ITEM", "El lote es de otro artículo.")
    item = ctx.repo.get(m.ResourceItem, lot.item_id)
    amount = to_base(data.amount, data.unit, item.base_unit, item.packs)
    uncovered = line_progress(ctx.repo, request)[line.line_id]["uncovered"]
    if amount > uncovered:
        raise DomainError("DUPLICATE_ALLOCATION", f"Solo falta cubrir {uncovered} {item.base_unit}. El resto ya está asignado o entregado.",
                          "DUPLICATE_ALLOCATION", {"request_id": request.id, "line_id": line.line_id})
    _free_stock(ctx, lot, amount)
    return done(ctx.repo.add(m.Allocation(
        id=new_id("ASG"), request_id=request.id, line_id=line.line_id, lot_id=lot.id, item_id=item.id, base_amount=amount)))


def authorize_allocation(ctx: Context, data: c.AuthorizeAllocation) -> Dict[str, Any]:
    allocation = ctx.repo.get(m.Allocation, data.allocation_id)
    ctx.other_person(allocation.created_by, "autorizar esta asignación")
    request = ctx.repo.get(m.ReliefRequest, allocation.request_id)
    lot = _usable_lot(ctx, allocation.lot_id, ctx.repo.get(m.Shelter, request.shelter_id))
    allocation.authorized_by, allocation.authorized_at, allocation.decision_note = ctx.user, ctx.now, data.note
    ctx.repo.update(allocation, "AUTHORIZED", note=data.note)
    _free_stock(ctx, lot, allocation.base_amount)
    ctx.repo.move_stock(lot.id, "RESERVE", allocation.id, reserved=allocation.base_amount)
    return done(allocation)


def reject_allocation(ctx: Context, data: c.WithReason) -> Dict[str, Any]:
    allocation = ctx.repo.get(m.Allocation, data.id)
    allocation.decision_note = data.reason
    return done(ctx.repo.update(allocation, "REJECTED", reason=data.reason))


def release_allocation(ctx: Context, data: c.WithReason) -> Dict[str, Any]:
    allocation = ctx.repo.get(m.Allocation, data.id)
    if allocation.dispatch_id:
        raise DomainError("ALREADY_PLANNED", "Está en un despacho. Cancele el despacho primero.")
    allocation.decision_note = data.reason
    ctx.repo.update(allocation, "RELEASED", reason=data.reason)
    ctx.repo.move_stock(allocation.lot_id, "RELEASE", allocation.id, reserved=-allocation.base_amount)
    return done(allocation)


# Vehicles and dispatch

def create_vehicle(ctx: Context, data: c.CreateVehicle) -> Dict[str, Any]:
    if data.lent_by_org_id:
        ctx.repo.get(m.CoordinationOrganization, data.lent_by_org_id)
    return done(ctx.repo.add(m.Vehicle(**data.model_dump())))


def set_vehicle_status(ctx: Context, data: c.SetState) -> Dict[str, Any]:
    vehicle = ctx.repo.get(m.Vehicle, data.id)
    if data.state not in ("AVAILABLE", "OUT_OF_SERVICE") or vehicle.state == "ASSIGNED" and data.state == "AVAILABLE":
        raise DomainError("INVALID_TRANSITION", "Un vehículo asignado se libera al terminar o cancelar su despacho.")
    if data.state == "AVAILABLE" and any(d.vehicle_id == vehicle.id for state in ("PLANNED", "AUTHORIZED", "IN_TRANSIT")
                                         for d in ctx.repo.list(m.Dispatch, state=state)):
        raise DomainError("VEHICLE_IN_USE", "El vehículo sigue en un despacho. Termine o cancele ese despacho primero.")
    return done(ctx.repo.update(vehicle, data.state, reason=data.reason))


def _operator(ctx: Context, username: str) -> str:
    row = ctx.repo.tx.one("SELECT roles FROM users WHERE username = ? AND active = 1", (username,))
    if not row or "FIELD" not in row[0].split(","):
        raise DomainError("UNKNOWN_OPERATOR", f"«{username}» no es un operador de campo activo.")
    return username


def _vehicle_problem(vehicle: m.Vehicle) -> DomainError:
    return DomainError("VEHICLE_UNAVAILABLE", f"El vehículo {vehicle.label} no está disponible ({vehicle.state}).",
                       "VEHICLE_UNAVAILABLE", {"vehicle_id": vehicle.id})


def plan_dispatch(ctx: Context, data: c.PlanDispatch) -> Dict[str, Any]:
    ctx.repo.get(m.Shelter, data.shelter_id)
    vehicle = ctx.repo.get(m.Vehicle, data.vehicle_id)
    if vehicle.state != "AVAILABLE":
        raise _vehicle_problem(vehicle)
    if len(set(data.allocation_ids)) != len(data.allocation_ids):
        raise DomainError("DUPLICATE_ALLOCATION", "Una asignación aparece dos veces.")
    dispatch = m.Dispatch(id=new_id("DSP"), **{**data.model_dump(), "operator": _operator(ctx, data.operator)})
    for allocation_id in data.allocation_ids:
        allocation = ctx.repo.get(m.Allocation, allocation_id)
        if allocation.state != "AUTHORIZED" or allocation.dispatch_id:
            raise DomainError("ALLOCATION_NOT_READY", f"La asignación {allocation.id} no está autorizada o ya tiene despacho.")
        if ctx.repo.get(m.ReliefRequest, allocation.request_id).shelter_id != data.shelter_id:
            raise DomainError("WRONG_SITE", f"La asignación {allocation.id} es para otro sitio.")
        allocation.dispatch_id = dispatch.id
        ctx.repo.update(allocation, dispatch_id=dispatch.id)
    ctx.repo.update(vehicle, "ASSIGNED", dispatch_id=dispatch.id)
    return done(ctx.repo.add(dispatch))


def _check_ready(ctx: Context, dispatch: m.Dispatch) -> m.Shelter:
    site = ctx.repo.get(m.Shelter, dispatch.shelter_id)
    if open_exceptions(ctx.repo, "CONFLICTING_SITE_CHECK", site.id):
        raise DomainError("SITE_CHECK_CONFLICT", "Hay verificaciones del sitio que no coinciden. Haga una nueva.")
    policies.check_site_ready(site, ctx.now, ctx.policy)
    vehicle = ctx.repo.get(m.Vehicle, dispatch.vehicle_id)
    if vehicle.state != "ASSIGNED":
        raise _vehicle_problem(vehicle)
    for allocation_id in dispatch.allocation_ids:
        _usable_lot(ctx, ctx.repo.get(m.Allocation, allocation_id).lot_id, site)
    return site


def authorize_dispatch(ctx: Context, data: c.AuthorizeDispatch) -> Dict[str, Any]:
    dispatch = ctx.repo.get(m.Dispatch, data.dispatch_id)
    ctx.other_person(dispatch.created_by, "autorizar este despacho")
    site = _check_ready(ctx, dispatch)
    assessment = _route_assessment(ctx, dispatch.route)
    if assessment == "REPORTED_CLOSED":
        raise DomainError("ROUTE_CLOSED", "El informe más reciente dice que la ruta está cerrada. Use otra ruta.")
    if assessment != "REPORTED_PASSABLE" and not data.accept_uncertain_route:
        raise DomainError("ROUTE_UNCERTAIN",
                          "No hay informes recientes y coincidentes de paso. Confirme la ruta por su cuenta y acéptela de forma expresa.")
    dispatch.route_decision = m.RouteDecision(assessment=assessment, basis=data.route_basis, decided_by=ctx.user, decided_at=ctx.now)
    dispatch.approved_check_id = site.current_check.id
    return done(ctx.repo.update(dispatch, "AUTHORIZED", route_assessment=assessment, basis=data.route_basis))


def depart(ctx: Context, data: c.DispatchId) -> Dict[str, Any]:
    dispatch = ctx.repo.get(m.Dispatch, data.dispatch_id)
    if dispatch.state != "AUTHORIZED":
        raise DomainError("DISPATCH_NOT_AUTHORIZED", "El despacho no está autorizado para salir.")
    _own_dispatch(ctx, dispatch)
    site = _check_ready(ctx, dispatch)
    approved = next(x for x in site.checks if x.id == dispatch.approved_check_id)
    if _place(site.current_check.location) != _place(approved.location):
        raise DomainError("SITE_MOVED", "El sitio cambió de lugar después de la autorización. Hay que autorizar de nuevo.")
    if _route_assessment(ctx, dispatch.route) not in (dispatch.route_decision.assessment, "REPORTED_PASSABLE"):
        raise DomainError("ROUTE_CHANGED", "Los informes de la ruta cambiaron después de la autorización. Hay que autorizar de nuevo.")
    dispatch.departed_at = ctx.now
    ctx.repo.update(dispatch, "IN_TRANSIT")
    for allocation_id in dispatch.allocation_ids:
        allocation = ctx.repo.get(m.Allocation, allocation_id)
        ctx.repo.update(allocation, "DISPATCHED")
        ctx.repo.move_stock(allocation.lot_id, "ISSUE", allocation.id, -allocation.base_amount, -allocation.base_amount)
    return done(dispatch)


def _release_vehicle(ctx: Context, dispatch: m.Dispatch) -> None:
    vehicle = ctx.repo.get(m.Vehicle, dispatch.vehicle_id)
    if vehicle.state == "ASSIGNED":
        ctx.repo.update(vehicle, "AVAILABLE", dispatch_id=dispatch.id)


def cancel_dispatch(ctx: Context, data: c.WithReason) -> Dict[str, Any]:
    dispatch = ctx.repo.get(m.Dispatch, data.id)
    dispatch.failure_reason = data.reason
    ctx.repo.update(dispatch, "CANCELLED", reason=data.reason)
    for allocation_id in dispatch.allocation_ids:
        allocation = ctx.repo.get(m.Allocation, allocation_id)
        allocation.dispatch_id = None
        ctx.repo.update(allocation, cancelled_dispatch=dispatch.id)
    _release_vehicle(ctx, dispatch)
    return done(dispatch)


def fail_dispatch(ctx: Context, data: c.WithReason) -> Dict[str, Any]:
    dispatch = ctx.repo.get(m.Dispatch, data.id)
    _own_dispatch(ctx, dispatch)
    dispatch.failure_reason = data.reason
    ctx.repo.update(dispatch, "FAILED", reason=data.reason)
    _release_vehicle(ctx, dispatch)
    open_exception(ctx.repo, "DISPATCH_FAILED", f"El despacho {dispatch.id} no llegó: {data.reason}. Falta rendir la carga.",
                   {"dispatch_id": dispatch.id})
    return done(dispatch)


def record_cost(ctx: Context, data: c.RecordCost) -> Dict[str, Any]:
    dispatch = ctx.repo.get(m.Dispatch, data.dispatch_id)
    before, dispatch.cost = dispatch.cost, m.TransportCost(amount_pyg=data.amount_pyg, document=data.document)
    return done(ctx.repo.update(dispatch, before=before.model_dump() if before else None, after=dispatch.cost.model_dump()))


# Delivery

def _check_lines(ctx: Context, dispatch: m.Dispatch, lines: List[Any], fields: List[str]) -> None:
    if sorted(x.allocation_id for x in lines) != sorted(dispatch.allocation_ids):
        raise DomainError("INCOMPLETE_LINES", "Hay que indicar la cantidad de cada artículo del despacho.")
    for line in lines:
        item = ctx.repo.get(m.ResourceItem, ctx.repo.get(m.Allocation, line.allocation_id).item_id)
        for field in fields:
            check_precision(getattr(line, field), item.base_unit)


def _add_evidence(ctx: Context, confirmation: m.DeliveryConfirmation, evidence: c.EvidenceInput) -> None:
    ctx.repo.add(m.EvidenceItem(id=new_id("EVI"), confirmation_id=confirmation.id, kind=evidence.kind, reference=evidence.reference,
                                description=evidence.description, captured_at=ctx.captured_at, provenance=confirmation.provenance))


def report_delivery(ctx: Context, data: c.ReportDelivery) -> Dict[str, Any]:
    dispatch = ctx.repo.get(m.Dispatch, data.dispatch_id)
    _own_dispatch(ctx, dispatch)
    if dispatch.state in ("PLANNED", "AUTHORIZED"):
        raise DomainError("NOT_DEPARTED", "Este despacho todavía no registró su salida.")
    _check_lines(ctx, dispatch, data.lines, ["received"])
    if dispatch.state not in ("IN_TRANSIT", "DELIVERY_REPORTED", "DELIVERY_CONFLICT"):
        return store_conflict(ctx, dispatch, data.model_dump(mode="json"),
                              f"El despacho {dispatch.id} ya estaba cerrado ({dispatch.state}). Se guardó este informe aparte.")
    confirmation = m.DeliveryConfirmation(
        id=new_id("ENT"), dispatch_id=dispatch.id, receiver_role=data.receiver_role, receiver_ref=data.receiver_ref,
        lines=[m.DeliveredLine(**x.model_dump()) for x in data.lines], captured_at=ctx.captured_at, provenance=dispatch.provenance)
    received = {x.allocation_id: x.received for x in data.lines}
    earlier = [x for x in ctx.repo.list(m.DeliveryConfirmation, parent=dispatch.id) if x.state in ("REPORTED", "DISPUTED")]
    differing = [x for x in earlier if {y.allocation_id: y.received for y in x.lines} != received]
    if earlier and not differing:
        confirmation.state = "CORROBORATING"
    elif earlier:
        confirmation.state = "DISPUTED"
    ctx.repo.add(confirmation)
    for evidence in data.evidence:
        _add_evidence(ctx, confirmation, evidence)
    corroborating = confirmation.state == "CORROBORATING"
    if not data.evidence and not corroborating:
        open_exception(ctx.repo, "MISSING_EVIDENCE", f"La entrega {confirmation.id} no tiene evidencia.",
                       {"confirmation_id": confirmation.id, "dispatch_id": dispatch.id}, ctx.user)
    sent = {a: ctx.repo.get(m.Allocation, a).base_amount for a in dispatch.allocation_ids}
    if any(received[a] > sent[a] for a in sent) and not corroborating:
        open_exception(ctx.repo, "QUANTITY_MISMATCH", f"En {dispatch.id} se informó más de lo despachado.",
                       {"confirmation_id": confirmation.id, "dispatch_id": dispatch.id})
    if differing:
        for other in earlier:
            if other.state == "REPORTED":
                ctx.repo.update(other, "DISPUTED", disputed_with=confirmation.id)
        if dispatch.state != "DELIVERY_CONFLICT":
            ctx.repo.update(dispatch, "DELIVERY_CONFLICT")
        message = f"Hay dos informes distintos de la entrega {dispatch.id}. Se guardaron ambos."
        open_exception(ctx.repo, "DELIVERY_CONFLICT", message, {"dispatch_id": dispatch.id})
        return done(confirmation, outcome="CONFLICT", message=message)
    if dispatch.state == "IN_TRANSIT":
        ctx.repo.update(dispatch, "DELIVERY_REPORTED")
        _release_vehicle(ctx, dispatch)
    return done(confirmation)


def add_evidence(ctx: Context, data: c.AddEvidence) -> Dict[str, Any]:
    confirmation = ctx.repo.get(m.DeliveryConfirmation, data.confirmation_id)
    _own_dispatch(ctx, ctx.repo.get(m.Dispatch, confirmation.dispatch_id))
    _add_evidence(ctx, confirmation, data)
    close_exceptions(ctx, "MISSING_EVIDENCE", f"Evidencia {data.reference}", confirmation.id)
    return done(confirmation)


def choose_delivery(ctx: Context, data: c.ChooseDelivery) -> Dict[str, Any]:
    chosen = ctx.repo.get(m.DeliveryConfirmation, data.confirmation_id)
    dispatch = ctx.repo.get(m.Dispatch, chosen.dispatch_id)
    ctx.repo.update(chosen, "REPORTED", reason=data.reason)
    for other in ctx.repo.list(m.DeliveryConfirmation, state="DISPUTED", parent=dispatch.id):
        ctx.repo.update(other, "SUPERSEDED", chosen=chosen.id, reason=data.reason)
        close_exceptions(ctx, "MISSING_EVIDENCE", "Se eligió otro informe.", other.id)
        close_exceptions(ctx, "QUANTITY_MISMATCH", "Se eligió otro informe.", other.id)
    ctx.repo.update(dispatch, "DELIVERY_REPORTED", chosen=chosen.id)
    close_exceptions(ctx, "DELIVERY_CONFLICT", data.reason, dispatch.id)
    return done(chosen)


def verify_delivery(ctx: Context, data: c.VerifyDelivery) -> Dict[str, Any]:
    confirmation = ctx.repo.get(m.DeliveryConfirmation, data.confirmation_id)
    dispatch = ctx.repo.get(m.Dispatch, confirmation.dispatch_id)
    ctx.other_person(confirmation.created_by, "verificar esta entrega")
    if confirmation.state != "REPORTED" or dispatch.state != "DELIVERY_REPORTED":
        raise DomainError("INVALID_TRANSITION", "Esta entrega no está lista para verificar.")
    if not ctx.repo.list(m.EvidenceItem, parent=confirmation.id):
        raise DomainError("MISSING_EVIDENCE", "Sin evidencia la entrega no se puede verificar.")
    _check_lines(ctx, dispatch, data.lines, ["received"])
    accepted = {x.allocation_id: x.received for x in data.lines}
    allocations = [ctx.repo.get(m.Allocation, a) for a in dispatch.allocation_ids]
    if any(accepted[a.id] > a.base_amount for a in allocations):
        raise DomainError("MORE_THAN_SENT", "No se puede verificar más de lo despachado.")
    if any(accepted[x.allocation_id] != x.received for x in confirmation.lines) and not data.note:
        raise DomainError("NOTE_REQUIRED", "Explique por qué la cantidad verificada difiere de la informada.")
    for line in confirmation.lines:
        line.verified = accepted[line.allocation_id]
    confirmation.verified_by, confirmation.verified_at, confirmation.verification_note = ctx.user, ctx.now, data.note
    ctx.repo.update(confirmation, "VERIFIED", note=data.note)
    short = False
    for allocation in allocations:
        allocation.delivered = accepted[allocation.id]
        complete = allocation.delivered == allocation.base_amount
        short = short or not complete
        ctx.repo.update(allocation, "SETTLED" if complete else None, delivered=str(allocation.delivered))
    ctx.repo.update(dispatch, "DELIVERED_WITH_DISCREPANCY" if short else "DELIVERED")
    close_exceptions(ctx, "QUANTITY_MISMATCH", "Cantidad verificada.", confirmation.id)
    if short:
        open_exception(ctx.repo, "PARTIAL_DELIVERY", f"El despacho {dispatch.id} llegó incompleto. Falta rendir la diferencia.",
                       {"dispatch_id": dispatch.id})
    for request_id in sorted({a.request_id for a in allocations}):
        request = ctx.repo.get(m.ReliefRequest, request_id)
        if request.state == "VERIFIED" and not any(p["undelivered"] for p in line_progress(ctx.repo, request).values()):
            ctx.repo.update(request, "FULFILLED")
    return done(dispatch)


def account_goods(ctx: Context, data: c.AccountGoods) -> Dict[str, Any]:
    """Say what happened to goods that left the warehouse and were not delivered."""
    dispatch = ctx.repo.get(m.Dispatch, data.dispatch_id)
    if dispatch.state not in ("FAILED", "DELIVERED_WITH_DISCREPANCY"):
        raise DomainError("NOTHING_TO_ACCOUNT", "Este despacho no tiene carga pendiente de rendir.")
    for line in data.lines:
        if line.allocation_id not in dispatch.allocation_ids:
            raise DomainError("NOT_FOUND", "Esa asignación no está en el despacho.")
        allocation = ctx.repo.get(m.Allocation, line.allocation_id)
        unit = ctx.repo.get(m.ResourceItem, allocation.item_id).base_unit
        returned, lost = check_precision(line.returned, unit), check_precision(line.lost, unit)
        missing = allocation.base_amount - allocation.delivered - allocation.returned - allocation.lost
        if returned + lost > missing:
            raise DomainError("MORE_THAN_MISSING", f"Solo faltan rendir {missing} {unit}.")
        if not returned + lost:
            continue
        allocation.returned += returned
        allocation.lost += lost
        ctx.repo.update(allocation, "SETTLED" if returned + lost == missing else None,
                        returned=str(returned), lost=str(lost), reason=data.reason)
        if returned:
            ctx.repo.move_stock(allocation.lot_id, "RETURN", allocation.id, on_hand=returned)
    if all(ctx.repo.get(m.Allocation, a).state == "SETTLED" for a in dispatch.allocation_ids):
        for kind in ("DISPATCH_FAILED", "PARTIAL_DELIVERY"):
            close_exceptions(ctx, kind, data.reason, dispatch.id)
    return done(dispatch)


# Follow-up

# These close when the underlying problem is dealt with, not by writing a note.
SELF_CLOSING = {
    "POSSIBLE_DUPLICATE": "Decida si el pedido es un duplicado.",
    "CONFLICTING_QUANTITY": "Decida si el pedido es un duplicado.",
    "SYNC_CONFLICT": "Elija una de las dos versiones.",
    "CONFLICTING_SITE_CHECK": "Haga una verificación nueva del sitio.",
    "DISPATCH_FAILED": "Rinda la carga del despacho.",
    "PARTIAL_DELIVERY": "Rinda la carga del despacho.",
    "DELIVERY_CONFLICT": "Elija uno de los informes de entrega.",
    "MISSING_EVIDENCE": "Agregue la evidencia de la entrega.",
}


def resolve_exception(ctx: Context, data: c.WithReason) -> Dict[str, Any]:
    record = ctx.repo.get(m.ExceptionRecord, data.id)
    if record.kind.value in SELF_CLOSING:
        raise DomainError("RESOLVE_AT_SOURCE", SELF_CLOSING[record.kind.value])
    record.resolution, record.resolved_by, record.resolved_at = data.reason, ctx.user, ctx.now
    return done(ctx.repo.update(record, "RESOLVED", reason=data.reason))


def resolve_conflict(ctx: Context, data: c.ResolveConflict) -> Dict[str, Any]:
    conflict = ctx.repo.get(m.SyncConflict, data.conflict_id)
    if conflict.state != "OPEN":
        raise DomainError("INVALID_TRANSITION", "Este conflicto ya fue resuelto.")
    if data.choice == "APPLY_DEVICE":
        if conflict.command != "request.update":
            raise DomainError("CANNOT_APPLY", "El despacho ya está cerrado. Conserve la versión del servidor y registre lo que falte.")
        request = ctx.repo.get(m.ReliefRequest, conflict.record_id)
        if request.state != "RECEIVED":
            raise DomainError("ALREADY_VERIFIED", "El pedido ya fue verificado o cerrado. Registre un pedido nuevo.")
        if request.version != conflict.server_version:
            raise DomainError("STALE_VERSION", "El pedido volvió a cambiar. Compare con la versión actual y edítelo.")
        change = c.UpdateRequest.model_validate(conflict.device_copy)
        changed = request.model_copy(deep=True)
        changed.lines, changed.urgency = _lines(ctx.repo, change.lines), change.urgency
        changed.needed_by, changed.notes = change.needed_by, change.notes
        _apply_request_change(ctx, request, changed)
    conflict.choice, conflict.reason = data.choice, data.reason
    ctx.repo.update(conflict, "RESOLVED", choice=data.choice, reason=data.reason)
    exception = ctx.repo.get(m.ExceptionRecord, conflict.exception_id)
    exception.resolution, exception.resolved_by, exception.resolved_at = f"{data.choice}: {data.reason}", ctx.user, ctx.now
    ctx.repo.update(exception, "RESOLVED")
    return done(conflict)


def create_organization(ctx: Context, data: c.CreateOrganization) -> Dict[str, Any]:
    return done(ctx.repo.add(m.CoordinationOrganization(**data.model_dump())))


HANDLERS: Dict[str, Callable[[Context, Any], Dict[str, Any]]] = {
    "request.create": create_request, "request.update": update_request, "request.decide_duplicate": decide_duplicate,
    "request.verify": verify_request, "request.reject": reject_request, "request.assign_owner": assign_owner,
    "request.close_unmet": close_unmet,
    "site.create": create_site, "site.check": check_site, "site.set_authorization": set_authorization,
    "route.report": report_route,
    "item.create": create_item, "lot.receive": receive_lot, "lot.adjust": adjust_lot, "lot.set_status": set_lot_status,
    "allocation.propose": propose_allocation, "allocation.authorize": authorize_allocation,
    "allocation.reject": reject_allocation, "allocation.release": release_allocation,
    "vehicle.create": create_vehicle, "vehicle.set_status": set_vehicle_status,
    "dispatch.plan": plan_dispatch, "dispatch.authorize": authorize_dispatch, "dispatch.cancel": cancel_dispatch,
    "dispatch.depart": depart, "dispatch.fail": fail_dispatch, "dispatch.record_cost": record_cost,
    "delivery.report": report_delivery, "delivery.add_evidence": add_evidence, "delivery.choose": choose_delivery,
    "delivery.verify": verify_delivery, "goods.account": account_goods,
    "exception.resolve": resolve_exception, "conflict.resolve": resolve_conflict,
    "organization.create": create_organization,
}

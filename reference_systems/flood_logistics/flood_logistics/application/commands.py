"""Inputs for every command. The command name doubles as the permission (see domain/roles.py)."""

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple, Type

from pydantic import Field, field_validator, model_validator

from flood_logistics.domain import models as m
from flood_logistics.domain.models import Amount, AmountOrZero, Contract, Id, NewId, OptionalText, Ref, Text, UnitCode


class LineInput(Contract):
    item_id: Id
    amount: Amount
    unit: UnitCode


class CreateRequest(Contract):
    shelter_id: Id
    lines: List[LineInput] = Field(min_length=1, max_length=30)
    urgency: m.Urgency
    channel: m.SourceChannel
    source_reference: Ref
    needed_by: Optional[date] = None
    notes: OptionalText = ""
    owner: Optional[Id] = Field(None, description="Defaults to whoever registers it")
    provenance: m.Provenance = m.Provenance.SYNTHETIC


class UpdateRequest(Contract):
    request_id: Id
    lines: List[LineInput] = Field(min_length=1, max_length=30)
    urgency: m.Urgency
    needed_by: Optional[date] = None
    notes: OptionalText = ""


class DecideDuplicate(Contract):
    request_id: Id
    is_duplicate: bool
    reason: Text


class VerifiedLine(Contract):
    line_id: Id
    verified_base: AmountOrZero = Field(description="Verified need, in the item's base unit")


class VerifyRequest(Contract):
    request_id: Id
    source_checked: bool
    location_checked: bool
    quantity_checked: bool
    urgency_checked: bool
    method: Text
    lines: List[VerifiedLine]


class WithReason(Contract):
    id: Id
    reason: Text


class AssignOwner(Contract):
    request_id: Id
    owner: Id


class CreateSite(Contract):
    id: NewId
    name: Text
    district: Text
    provenance: m.Provenance = m.Provenance.SYNTHETIC


class CheckSite(Contract):
    shelter_id: Id
    location: m.Location
    status: m.SiteStatus
    source: Text


class SetAuthorization(Contract):
    shelter_id: Id
    status: m.MunicipalStatus
    source: Text


class ReportRoute(Contract):
    route: Ref
    status: m.RouteStatus
    source: Text
    notes: OptionalText = ""
    provenance: m.Provenance = m.Provenance.SYNTHETIC


class CreateItem(Contract):
    id: NewId
    name: Text
    category: m.ItemCategory
    base_unit: UnitCode
    packs: Dict[UnitCode, Amount] = Field(default_factory=dict)
    contents: OptionalText = ""
    provenance: m.Provenance = m.Provenance.SYNTHETIC


class ReceiveLot(Contract):
    item_id: Id
    warehouse: Ref
    supplied_by_org_id: Id
    amount: Amount
    unit: UnitCode
    expires_on: Optional[date] = None
    source_document: Ref
    provenance: m.Provenance = m.Provenance.SYNTHETIC


class AdjustLot(Contract):
    lot_id: Id
    counted_base: AmountOrZero = Field(description="Physical count, in the item's base unit")
    reason: Text


class SetState(Contract):
    id: Id
    state: str
    reason: Text


class ProposeAllocation(Contract):
    request_id: Id
    line_id: Id
    lot_id: Id
    amount: Amount
    unit: UnitCode


class AuthorizeAllocation(Contract):
    allocation_id: Id
    note: OptionalText = ""


class CreateVehicle(Contract):
    id: NewId
    label: Ref
    mode: m.VehicleMode
    lent_by_org_id: Optional[Id] = None
    provenance: m.Provenance = m.Provenance.SYNTHETIC


class PlanDispatch(Contract):
    shelter_id: Id
    allocation_ids: List[Id] = Field(min_length=1, max_length=50)
    vehicle_id: Id
    operator: Id
    route: Ref


class AuthorizeDispatch(Contract):
    dispatch_id: Id
    route_basis: Text = Field(description="Why this person accepts the route, e.g. who confirmed it")
    accept_uncertain_route: bool = False


class DispatchId(Contract):
    dispatch_id: Id


class RecordCost(m.TransportCost):
    dispatch_id: Id


class EvidenceInput(Contract):
    kind: m.EvidenceKind
    reference: Ref
    description: OptionalText = ""


class ReportedLine(Contract):
    allocation_id: Id
    received: AmountOrZero


class ReportDelivery(Contract):
    dispatch_id: Id
    lines: List[ReportedLine] = Field(min_length=1)
    receiver_role: m.ReceiverRole
    receiver_ref: Optional[Ref] = None
    evidence: List[EvidenceInput] = Field(default_factory=list, max_length=10)


class AddEvidence(EvidenceInput):
    confirmation_id: Id


class ChooseDelivery(Contract):
    confirmation_id: Id
    reason: Text


class VerifyDelivery(Contract):
    confirmation_id: Id
    lines: List[ReportedLine] = Field(min_length=1, description="Quantities the verifier accepts")
    note: OptionalText = ""


class AccountedLine(Contract):
    allocation_id: Id
    returned: AmountOrZero = Decimal(0)
    lost: AmountOrZero = Decimal(0)


class AccountGoods(Contract):
    dispatch_id: Id
    lines: List[AccountedLine] = Field(min_length=1)
    reason: Text


class ResolveConflict(Contract):
    conflict_id: Id
    choice: str = Field(pattern="^(KEEP_SERVER|APPLY_DEVICE)$")
    reason: Text


class CreateOrganization(Contract):
    id: NewId
    name: Text
    is_sen: bool = False
    provenance: m.Provenance = m.Provenance.SYNTHETIC


PAYLOADS: Dict[str, Type[Contract]] = {
    "request.create": CreateRequest, "request.update": UpdateRequest, "request.decide_duplicate": DecideDuplicate,
    "request.verify": VerifyRequest, "request.reject": WithReason, "request.assign_owner": AssignOwner,
    "request.close_unmet": WithReason,
    "site.create": CreateSite, "site.check": CheckSite, "site.set_authorization": SetAuthorization,
    "route.report": ReportRoute,
    "item.create": CreateItem, "lot.receive": ReceiveLot, "lot.adjust": AdjustLot, "lot.set_status": SetState,
    "allocation.propose": ProposeAllocation, "allocation.authorize": AuthorizeAllocation,
    "allocation.reject": WithReason, "allocation.release": WithReason,
    "vehicle.create": CreateVehicle, "vehicle.set_status": SetState,
    "dispatch.plan": PlanDispatch, "dispatch.authorize": AuthorizeDispatch, "dispatch.cancel": WithReason,
    "dispatch.depart": DispatchId, "dispatch.fail": WithReason, "dispatch.record_cost": RecordCost,
    "delivery.report": ReportDelivery, "delivery.add_evidence": AddEvidence, "delivery.choose": ChooseDelivery,
    "delivery.verify": VerifyDelivery, "goods.account": AccountGoods,
    "exception.resolve": WithReason, "conflict.resolve": ResolveConflict,
    "organization.create": CreateOrganization,
}

# These work without a connection. They record what a person saw. None of them commits stock or a vehicle.
OFFLINE = frozenset({"request.create", "request.update", "site.check", "route.report", "delivery.report"})
# Of those, the ones about a record that others may have changed meanwhile. The device must say which version it had.
NEEDS_BASE = frozenset({"request.update", "site.check", "delivery.report"})


class Operation(Contract):
    """One command as sent by a device. `op_id` makes sending it twice harmless."""
    op_id: str = Field(pattern=r"^[A-Za-z0-9-]{16,64}$")
    command: str
    payload: dict
    base_version: Optional[int] = Field(None, description="Version of the record the person was looking at")
    captured_at: Optional[datetime] = None
    captured_by: Optional[str] = None
    device_id: Optional[Id] = None

    @field_validator("captured_at")
    @classmethod
    def _utc(cls, value: Optional[datetime]) -> Optional[datetime]:
        if value is None:
            return None
        # A phone that lost its clock may say 1970. That entry is still kept.
        try:
            if value.tzinfo is not None:
                return value.astimezone(timezone.utc)
        except OverflowError:
            pass
        raise ValueError("La fecha del equipo no es válida.")

    @model_validator(mode="after")
    def _storable(self) -> "Operation":
        try:
            text = json.dumps([self.command, self.payload], ensure_ascii=False, allow_nan=False, default=str)
            text.encode("utf-8")
        except ValueError:  # half a character, or a number that is not one
            raise ValueError("El texto tiene un carácter dañado.")
        return self


# Commands about one record. When the device says which version was on screen, a newer one is refused.
SUBJECTS: Dict[str, Tuple[Type[m.Record], str]] = {
    "request.verify": (m.ReliefRequest, "request_id"), "request.reject": (m.ReliefRequest, "id"),
    "request.decide_duplicate": (m.ReliefRequest, "request_id"), "request.close_unmet": (m.ReliefRequest, "id"),
    "allocation.authorize": (m.Allocation, "allocation_id"), "dispatch.authorize": (m.Dispatch, "dispatch_id"),
    "dispatch.depart": (m.Dispatch, "dispatch_id"), "delivery.verify": (m.DeliveryConfirmation, "confirmation_id"),
}

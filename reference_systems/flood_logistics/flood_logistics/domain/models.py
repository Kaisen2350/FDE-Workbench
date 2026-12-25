"""Typed contracts for the relief workflow.

Unknown fields are refused, so a caller cannot attach personal data under a new name.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Annotated, ClassVar, Dict, List, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from flood_logistics.domain.errors import DomainError
from flood_logistics.domain.privacy import check_text
from flood_logistics.domain.units import MAX_AMOUNT, UNITS, get_unit


def _text(value: str) -> str:
    try:
        return check_text(value)
    except DomainError as error:
        raise ValueError(error.message)


def _required_text(value: str) -> str:
    value = _text(value)
    if not value:
        raise ValueError("Falta completar este dato.")
    return value


def _exact(value: Decimal) -> Decimal:
    # Longer numbers would be rounded silently by decimal arithmetic.
    if len(value.as_tuple().digits) > 25 or value.as_tuple().exponent < -9:  # type: ignore[operator]
        raise ValueError("La cantidad tiene demasiados decimales.")
    return value


def _unit(value: str) -> str:
    try:
        get_unit(value)
    except DomainError as error:
        raise ValueError(error.message)
    return value


OptionalText = Annotated[str, Field(max_length=500), AfterValidator(_text)]
Ref = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9ÁÉÍÓÚÑáéíóúñ._:/-]+$"), AfterValidator(_text)]
Id = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._:-]+$")]
NewId = Annotated[Id, AfterValidator(_text)]  # typed by a person, unlike the IDs the system makes
Text = Annotated[str, Field(max_length=500), AfterValidator(_required_text)]
UnitCode = Annotated[str, AfterValidator(_unit)]
Amount = Annotated[Decimal, Field(gt=0, le=MAX_AMOUNT), AfterValidator(_exact)]
AmountOrZero = Annotated[Decimal, Field(ge=0, le=MAX_AMOUNT), AfterValidator(_exact)]


class Provenance(str, Enum):
    """Same values as FDE-Workbench's ProvenanceType."""
    SYNTHETIC = "SYNTHETIC"
    CUSTOMER_OBSERVED = "CUSTOMER_OBSERVED"
    PUBLIC_SOURCE = "PUBLIC_SOURCE"
    CUSTOMER_PROVIDED = "CUSTOMER_PROVIDED"
    DERIVED = "DERIVED"


class Urgency(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    NORMAL = "NORMAL"


class SourceChannel(str, Enum):
    PHONE = "PHONE"
    MESSAGE = "MESSAGE"
    LIST = "LIST"
    IN_PERSON = "IN_PERSON"


class ItemCategory(str, Enum):
    FOOD = "FOOD"
    WATER = "WATER"
    HYGIENE = "HYGIENE"
    BEDDING = "BEDDING"
    SHELTER_MATERIAL = "SHELTER_MATERIAL"
    OTHER = "OTHER"


class SiteStatus(str, Enum):
    OPEN = "OPEN"
    FULL = "FULL"
    EVACUATED = "EVACUATED"
    CLOSED = "CLOSED"
    UNKNOWN = "UNKNOWN"


class MunicipalStatus(str, Enum):
    ENABLED = "ENABLED"
    NOT_ENABLED = "NOT_ENABLED"
    PENDING = "PENDING"
    UNKNOWN = "UNKNOWN"


class RouteStatus(str, Enum):
    PASSABLE = "PASSABLE"
    RESTRICTED = "RESTRICTED"
    CLOSED = "CLOSED"


class VehicleMode(str, Enum):
    TRUCK = "TRUCK"
    PICKUP = "PICKUP"
    BOAT = "BOAT"
    AIRCRAFT = "AIRCRAFT"
    OTHER = "OTHER"


class ReceiverRole(str, Enum):
    """The role of whoever received the goods. Their name is never recorded."""
    SITE_COORDINATOR = "SITE_COORDINATOR"
    COMMITTEE_MEMBER = "COMMITTEE_MEMBER"
    MUNICIPAL_STAFF = "MUNICIPAL_STAFF"
    OTHER = "OTHER"


class EvidenceKind(str, Enum):
    SIGNED_RECEIPT = "SIGNED_RECEIPT"
    PHOTO_REFERENCE = "PHOTO_REFERENCE"
    PHONE_CONFIRMATION = "PHONE_CONFIRMATION"
    VISUAL_CHECK = "VISUAL_CHECK"
    DOCUMENT = "DOCUMENT"


class ExceptionKind(str, Enum):
    POSSIBLE_DUPLICATE = "POSSIBLE_DUPLICATE"
    CONFLICTING_QUANTITY = "CONFLICTING_QUANTITY"
    SYNC_CONFLICT = "SYNC_CONFLICT"
    INSUFFICIENT_STOCK = "INSUFFICIENT_STOCK"
    LOT_UNUSABLE = "LOT_UNUSABLE"
    DUPLICATE_ALLOCATION = "DUPLICATE_ALLOCATION"
    SITE_NOT_ENABLED = "SITE_NOT_ENABLED"
    CONFLICTING_SITE_CHECK = "CONFLICTING_SITE_CHECK"
    VEHICLE_UNAVAILABLE = "VEHICLE_UNAVAILABLE"
    CONFLICTING_ROUTE = "CONFLICTING_ROUTE"
    DISPATCH_FAILED = "DISPATCH_FAILED"
    PARTIAL_DELIVERY = "PARTIAL_DELIVERY"
    QUANTITY_MISMATCH = "QUANTITY_MISMATCH"
    MISSING_EVIDENCE = "MISSING_EVIDENCE"
    DELIVERY_CONFLICT = "DELIVERY_CONFLICT"
    STOCK_DISCREPANCY = "STOCK_DISCREPANCY"
    UNMET_NEED = "UNMET_NEED"


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Record(Contract):
    """A stored record. `version` rises by one on every change and drives conflict detection."""
    KIND: ClassVar[str] = ""
    id: Id
    version: int = 0
    provenance: Provenance = Provenance.SYNTHETIC
    created_by: str = ""
    created_at: Optional[datetime] = None


class CoordinationOrganization(Record):
    KIND: ClassVar[str] = "CoordinationOrganization"
    name: Text
    is_sen: bool = Field(False, description="Stock from this organization follows SEN's site eligibility rule")


class ResourceItem(Record):
    KIND: ClassVar[str] = "ResourceItem"
    name: Text
    category: ItemCategory
    base_unit: UnitCode
    packs: Dict[UnitCode, Amount] = Field(default_factory=dict, description="Base units in one pack, e.g. {'caja': 12}")
    contents: OptionalText = Field("", description="Required when the item is a kit")

    @model_validator(mode="after")
    def _explicit(self) -> "ResourceItem":
        if UNITS[self.base_unit].dimension == "PACK":
            raise ValueError("La unidad base no puede ser un envase.")
        if any(UNITS[u].dimension != "PACK" for u in self.packs):
            raise ValueError("Solo se define el contenido de los envases.")
        if "kit" in self.name.lower() and not self.contents:
            raise ValueError("Un kit debe detallar su contenido.")
        return self


class InventoryLot(Record):
    KIND: ClassVar[str] = "InventoryLot"
    item_id: Id
    warehouse: Ref
    supplied_by_org_id: Id
    received_amount: Amount
    received_unit: UnitCode
    received_base: Decimal
    expires_on: Optional[date] = None
    source_document: Ref = Field(description="Receipt or delivery note number. Unique, so a repeated import adds nothing")
    state: str = "AVAILABLE"


class Location(Contract):
    description: Text = Field(description="Place, never a person's home address")
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)


class SiteCheck(Contract):
    """One observation of where a site is and whether it operates. Never edited or deleted."""
    id: Id
    location: Location
    status: SiteStatus
    source: Text
    observed_at: datetime
    received_at: datetime
    recorded_by: str


class MunicipalAuthorization(Contract):
    status: MunicipalStatus
    source: Text
    verified_at: datetime
    verified_by: str


class Shelter(Record):
    KIND: ClassVar[str] = "Shelter"
    name: Text
    district: Text
    checks: List[SiteCheck] = Field(default_factory=list)
    authorizations: List[MunicipalAuthorization] = Field(default_factory=list)

    @property
    def current_check(self) -> Optional[SiteCheck]:
        # The latest observation, not the latest arrival. On equal times the one recorded last wins.
        return max(reversed(self.checks), key=lambda c: c.observed_at, default=None)

    @property
    def municipal_status(self) -> MunicipalStatus:
        return self.authorizations[-1].status if self.authorizations else MunicipalStatus.UNKNOWN


class RequestLine(Contract):
    line_id: Id
    item_id: Id
    amount: Amount
    unit: UnitCode
    base_amount: Decimal
    verified_base: Optional[Decimal] = None


class RequestVerification(Contract):
    source_checked: bool
    location_checked: bool
    quantity_checked: bool
    urgency_checked: bool
    method: Text
    verified_by: str
    verified_at: datetime


class ReliefRequest(Record):
    KIND: ClassVar[str] = "ReliefRequest"
    shelter_id: Id
    lines: List[RequestLine] = Field(min_length=1, max_length=30)
    urgency: Urgency
    channel: SourceChannel
    source_reference: Ref = Field(description="Anonymous reference, e.g. LISTA-07. Never a name or phone")
    needed_by: Optional[date] = None
    notes: OptionalText = ""
    owner: str = Field(description="User accountable for this request")
    captured_at: datetime
    state: str = "RECEIVED"
    possible_duplicate_of: Optional[Id] = None
    duplicate_of: Optional[Id] = None
    not_duplicates: List[Id] = Field(default_factory=list, description="Requests a person already compared with this one")
    verification: Optional[RequestVerification] = None
    close_reason: str = ""


class Allocation(Record):
    KIND: ClassVar[str] = "Allocation"
    request_id: Id
    line_id: Id
    lot_id: Id
    item_id: Id
    base_amount: Decimal
    state: str = "PROPOSED"
    authorized_by: Optional[str] = None
    authorized_at: Optional[datetime] = None
    decision_note: str = ""
    dispatch_id: Optional[Id] = None
    delivered: Decimal = Decimal(0)
    returned: Decimal = Decimal(0)
    lost: Decimal = Decimal(0)


class Vehicle(Record):
    KIND: ClassVar[str] = "Vehicle"
    label: Ref
    mode: VehicleMode
    lent_by_org_id: Optional[Id] = None
    state: str = "AVAILABLE"


class RouteCondition(Record):
    KIND: ClassVar[str] = "RouteCondition"
    route: Ref
    status: RouteStatus
    source: Text
    observed_at: datetime
    notes: OptionalText = ""


class RouteDecision(Contract):
    """A named person's decision to use a route. The system never declares a route safe."""
    assessment: str
    basis: Text
    decided_by: str
    decided_at: datetime


class TransportCost(Contract):
    amount_pyg: int = Field(gt=0, le=10**12)
    document: Ref


class Dispatch(Record):
    KIND: ClassVar[str] = "Dispatch"
    shelter_id: Id
    allocation_ids: List[Id] = Field(min_length=1)
    vehicle_id: Id
    operator: str = Field(description="User responsible for transport and the delivery report")
    route: Ref
    state: str = "PLANNED"
    route_decision: Optional[RouteDecision] = None
    approved_check_id: Optional[Id] = None
    departed_at: Optional[datetime] = None
    failure_reason: str = ""
    cost: Optional[TransportCost] = None


class EvidenceItem(Record):
    KIND: ClassVar[str] = "EvidenceItem"
    confirmation_id: Id
    kind: EvidenceKind
    reference: Ref = Field(description="Receipt number or file reference held by the organization")
    description: OptionalText = ""
    captured_at: datetime


class DeliveredLine(Contract):
    allocation_id: Id
    received: AmountOrZero = Field(description="Received in good condition, in the item's base unit")
    verified: Optional[AmountOrZero] = None


class DeliveryConfirmation(Record):
    KIND: ClassVar[str] = "DeliveryConfirmation"
    dispatch_id: Id
    lines: List[DeliveredLine] = Field(min_length=1)
    receiver_role: ReceiverRole
    receiver_ref: Optional[Ref] = Field(None, description="Anonymous reference")
    captured_at: datetime
    state: str = "REPORTED"
    verified_by: Optional[str] = None
    verified_at: Optional[datetime] = None
    verification_note: str = ""


class ExceptionRecord(Record):
    KIND: ClassVar[str] = "ExceptionRecord"
    kind: ExceptionKind
    subject: str = Field("", description="ID of the record to fix")
    description: str
    refs: Dict[str, str] = Field(default_factory=dict)
    owner: str = ""
    state: str = "OPEN"
    resolution: str = ""
    resolved_by: Optional[str] = None
    resolved_at: Optional[datetime] = None


class SyncConflict(Record):
    """Two versions of one record. Both are kept until a person chooses."""
    KIND: ClassVar[str] = "SyncConflict"
    command: str
    record_id: Id
    base_version: Optional[int]
    server_version: int
    server_copy: dict
    device_copy: dict
    captured_by: str
    captured_at: datetime
    exception_id: Id
    state: str = "OPEN"
    choice: str = ""
    reason: str = ""


RECORD_TYPES = {cls.KIND: cls for cls in (
    CoordinationOrganization, ResourceItem, InventoryLot, Shelter, ReliefRequest, Allocation, Vehicle,
    RouteCondition, Dispatch, EvidenceItem, DeliveryConfirmation, ExceptionRecord, SyncConflict)}

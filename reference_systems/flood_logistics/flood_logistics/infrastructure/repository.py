"""Record storage. Saving a record and auditing it are one operation, so neither happens alone."""

import json
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple, Type, TypeVar

from flood_logistics.domain.errors import DomainError, NotFound
from flood_logistics.domain.models import RECORD_TYPES, Provenance, Record, ReliefRequest
from flood_logistics.domain.states import check_transition
from flood_logistics.domain.units import from_milli, to_milli
from flood_logistics.infrastructure import audit
from flood_logistics.infrastructure.database import TABLES, Transaction

T = TypeVar("T", bound=Record)
PARENT_FIELDS = {"Allocation": "request_id", "InventoryLot": "source_document", "EvidenceItem": "confirmation_id",
                 "DeliveryConfirmation": "dispatch_id", "RouteCondition": "route", "ReliefRequest": "shelter_id",
                 "SyncConflict": "record_id", "ExceptionRecord": "subject"}


class Repository:
    def __init__(self, tx: Transaction, now: datetime, actor: str = "", roles: str = "", command: str = "",
                 context: Optional[Dict[str, Any]] = None, provenance: Provenance = Provenance.SYNTHETIC):
        self.tx, self.now, self.actor, self.roles, self.command = tx, now, actor, roles, command
        self.context, self.provenance = context or {}, provenance
        self._read_only: Dict[Tuple[str, int], ReliefRequest] = {}

    # Reading

    def get(self, cls: Type[T], record_id: str) -> T:
        found = self.find(cls, record_id)
        if found is None:
            raise NotFound(cls.KIND, record_id)
        return found

    def find(self, cls: Type[T], record_id: str) -> Optional[T]:
        row = self.tx.one(f"SELECT payload FROM {TABLES[cls.KIND]} WHERE id = ?", (record_id,))
        return cls.model_validate_json(row[0]) if row else None

    def list(self, cls: Type[T], state: Optional[str] = None, parent: Optional[str] = None) -> List[T]:
        sql, params = f"SELECT payload FROM {TABLES[cls.KIND]} WHERE 1 = 1", []
        if state is not None:
            sql, params = sql + " AND state = ?", params + [state]
        if parent is not None:
            sql, params = sql + " AND parent = ?", params + [parent]
        return [cls.model_validate_json(row[0]) for row in self.tx.all(sql + " ORDER BY id", params)]

    def site_requests(self, shelter_id: str) -> List[ReliefRequest]:
        """For comparing only: these objects are shared, so never change one. Keeps large imports fast."""
        keys = self.tx.all("SELECT id, version FROM requests WHERE parent = ? ORDER BY id", (shelter_id,))
        for key in keys:
            if tuple(key) not in self._read_only:
                self._read_only[tuple(key)] = self.get(ReliefRequest, key[0])
        return [self._read_only[tuple(key)] for key in keys]

    # Writing

    def add(self, record: T, **details: Any) -> T:
        if self.find(type(record), record.id):
            raise DomainError("ALREADY_EXISTS", f"Ya existe {record.KIND} {record.id}.")
        if "provenance" not in record.model_fields_set:
            record.provenance = self.provenance
        record.created_by, record.created_at = self.actor, self.now
        self._write(record, "", details)
        return record

    def update(self, record: T, new_state: Optional[str] = None, **details: Any) -> T:
        old_state = getattr(record, "state", "")
        if new_state is not None:
            check_transition(record.KIND, old_state, new_state)
            record.state = new_state  # type: ignore[attr-defined]
        self._write(record, old_state, details)
        return record

    def _write(self, record: Record, old_state: str, details: Dict[str, Any]) -> None:
        # Re-validate, because attributes changed in place skip the contract.
        original, record = record, RECORD_TYPES[record.KIND].model_validate(record.model_dump())
        expected, table = record.version, TABLES[record.KIND]
        record.version = expected + 1
        payload = audit.canonical(record.model_dump(mode="json"))
        state = getattr(record, "state", "")
        parent = str(getattr(record, PARENT_FIELDS.get(record.KIND, ""), "") or "")
        if expected == 0:
            self.tx.execute(f"INSERT INTO {table} (id, version, state, parent, payload, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                            (record.id, record.version, state, parent, payload, self.now.isoformat()))
        elif self.tx.execute(
                f"UPDATE {table} SET version = ?, state = ?, parent = ?, payload = ?, updated_at = ? WHERE id = ? AND version = ?",
                (record.version, state, parent, payload, self.now.isoformat(), record.id, expected)).rowcount != 1:
            raise DomainError("STALE_VERSION", "Otra persona cambió este registro. Vuelva a abrirlo.")
        original.version = record.version
        self.log("APPLIED", record.KIND, record.id, old_state, state,
                 {**details, "version": record.version, "record_sha256": audit.digest(payload)})

    def log(self, outcome: str, kind: str = "", record_id: str = "", from_state: str = "", to_state: str = "",
            details: Optional[Dict[str, Any]] = None) -> None:
        audit.append(self.tx, self.now, self.actor, self.roles, self.command, outcome, kind, record_id,
                     from_state, to_state, {**self.context, **(details or {})})

    # Stock ledger

    def move_stock(self, lot_id: str, kind: str, ref: str, on_hand: Decimal = Decimal(0), reserved: Decimal = Decimal(0)) -> None:
        seq = self.tx.one("SELECT COALESCE(MAX(seq), 0) FROM stock_movements")[0] + 1
        row = [seq, lot_id, kind, to_milli(on_hand), to_milli(reserved), ref, self.actor, self.now.isoformat()]
        self.tx.execute("INSERT INTO stock_movements (seq, lot_id, kind, on_hand_delta, reserved_delta, ref, actor, at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", row)
        on_hand_now, reserved_now = self.stock(lot_id)
        if on_hand_now < 0 or reserved_now < 0 or reserved_now > on_hand_now:
            raise DomainError("INSUFFICIENT_STOCK", f"El lote {lot_id} no tiene stock libre suficiente.",
                              "INSUFFICIENT_STOCK", {"lot_id": lot_id})
        self.log("APPLIED", "StockMovement", lot_id, details={
            "movement": seq, "kind": kind, "ref": ref, "on_hand": str(on_hand), "reserved": str(reserved),
            "movement_sha256": audit.digest(audit.canonical(row))})

    def stock(self, lot_id: str) -> Tuple[Decimal, Decimal]:
        row = self.tx.one("SELECT COALESCE(SUM(on_hand_delta), 0), COALESCE(SUM(reserved_delta), 0) "
                          "FROM stock_movements WHERE lot_id = ?", (lot_id,))
        return from_milli(row[0]), from_milli(row[1])

    def stock_all(self) -> Dict[str, Tuple[Decimal, Decimal]]:
        return {row[0]: (from_milli(row[1]), from_milli(row[2])) for row in self.tx.all(
            "SELECT lot_id, SUM(on_hand_delta), SUM(reserved_delta) FROM stock_movements GROUP BY lot_id")}

    # Settings and processed operations

    def processed(self, op_id: str) -> Optional[Tuple[str, str, Dict[str, Any]]]:
        row = self.tx.one("SELECT fingerprint, actor, result FROM processed_operations WHERE op_id = ?", (op_id,))
        return (row[0], row[1], json.loads(row[2])) if row else None

    def remember(self, op_id: str, fingerprint: str, result: Dict[str, Any]) -> None:
        self.tx.execute("INSERT INTO processed_operations (op_id, fingerprint, actor, result, at) VALUES (?, ?, ?, ?, ?)",
                        (op_id, fingerprint, self.actor, audit.canonical(result), self.now.isoformat()))

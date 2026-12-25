"""Shared test setup. Set FLOOD_TEST_POSTGRES to run every test on PostgreSQL instead of SQLite."""

import os
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Optional

from flood_logistics.application import queries
from flood_logistics.application.commands import NEEDS_BASE
from flood_logistics.application.service import Service
from flood_logistics.domain.errors import DomainError
from flood_logistics.domain.policies import Policy
from flood_logistics.infrastructure import audit
from flood_logistics.infrastructure.database import Database
from flood_logistics.synthetic import actor, seed_reference

PASSWORD = "clave-de-prueba"
POSTGRES = os.environ.get("FLOOD_TEST_POSTGRES")


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


class WorkflowCase(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.clock = Clock()
        if POSTGRES:
            import psycopg
            with psycopg.connect(POSTGRES, autocommit=True) as connection:
                connection.execute("DROP SCHEMA public CASCADE")
                connection.execute("CREATE SCHEMA public")
            self.db = Database(POSTGRES)
        else:
            self.db = Database(str(Path(self.folder.name) / "test.sqlite3"))
        self.service = Service(self.db, Policy(), self.clock)
        self.lots = seed_reference(self.service, PASSWORD)

    def tearDown(self) -> None:
        # Whatever a test did, the audit log must account for every record.
        with self.db.reading() as tx:
            result = audit.verify(tx)
        self.assertTrue(result["valid"], result)

    # Shortcuts

    def run_as(self, who: str, command: str, payload: Optional[Dict[str, Any]] = None, **fields: Any) -> Dict[str, Any]:
        payload = payload or fields
        return self.service.run(actor(f"demo-{who}"), command, payload, base_version=self.on_screen(command, payload))

    def on_screen(self, command: str, payload: Dict[str, Any]) -> Optional[int]:
        """The version a device that has just refreshed would send."""
        if command not in NEEDS_BASE:
            return None
        table, key = {"request.update": ("requests", "request_id"), "site.check": ("shelters", "shelter_id"),
                      "delivery.report": ("dispatches", "dispatch_id")}[command]
        with self.db.reading() as tx:
            row = tx.one(f"SELECT version FROM {table} WHERE id = ?", (payload.get(key),))
        return row[0] if row else 1

    def refused(self, code: str, who: str, command: str, **payload: Any) -> DomainError:
        with self.assertRaises(DomainError) as caught:
            self.run_as(who, command, payload)
        self.assertEqual(caught.exception.code, code, caught.exception.message)
        return caught.exception

    def view(self, who: str = "coordina") -> Dict[str, Any]:
        return queries.snapshot(self.service, actor(f"demo-{who}"))

    def find(self, section: str, record_id: str, who: str = "coordina") -> Dict[str, Any]:
        return next(x for x in self.view(who)[section] if x["id"] == record_id)

    def open_kinds(self) -> list:
        return sorted(e["kind"] for e in self.view()["exceptions"] if e["state"] == "OPEN")

    def free(self, lot: str) -> Decimal:
        return Decimal(self.find("lots", self.lots[lot])["free"])

    def operation(self, command: str, payload: Dict[str, Any], who: str = "campo", device: str = "tel-1", **extra: Any) -> Dict[str, Any]:
        return {"op_id": str(uuid.uuid4()), "command": command, "payload": payload, "base_version": self.on_screen(command, payload), "captured_by": f"demo-{who}",
                "captured_at": self.clock().isoformat(), "device_id": device, **extra}

    def sync(self, who: str, *operations: Dict[str, Any]) -> list:
        return self.service.sync(actor(f"demo-{who}"), list(operations))

    # Workflow steps

    @staticmethod
    def request_payload(item: str = "AGUA-BIDON", amount: Any = 40, unit: str = "bidon", site: str = "SITIO-A", ref: str = "LISTA-01") -> Dict[str, Any]:
        return {"shelter_id": site, "lines": [{"item_id": item, "amount": amount, "unit": unit}], "urgency": "HIGH",
                "channel": "LIST", "source_reference": ref}

    def new_request(self, **kwargs: Any) -> str:
        return self.run_as("carga", "request.create", self.request_payload(**kwargs))["id"]

    def verify(self, request_id: str, base: Any = 800) -> None:
        self.run_as("verifica", "request.verify", request_id=request_id, source_checked=True, location_checked=True,
                    quantity_checked=True, urgency_checked=True, method="Llamada de vuelta",
                    lines=[{"line_id": "L1", "verified_base": base}])

    def verified_request(self, base: Any = 800, **kwargs: Any) -> str:
        request_id = self.new_request(**kwargs)
        self.verify(request_id, base)
        return request_id

    def propose(self, request_id: str, lot: str = "water", amount: Any = 40, unit: str = "bidon") -> str:
        return self.run_as("coordina", "allocation.propose", request_id=request_id, line_id="L1", lot_id=self.lots[lot],
                           amount=amount, unit=unit)["id"]

    def allocated(self, request_id: str, **kwargs: Any) -> str:
        allocation = self.propose(request_id, **kwargs)
        self.run_as("autoriza", "allocation.authorize", allocation_id=allocation)
        return allocation

    def planned(self, *allocations: str, site: str = "SITIO-A", route: str = "RUTA-DEMO-1") -> str:
        return self.run_as("coordina", "dispatch.plan", shelter_id=site, allocation_ids=list(allocations),
                           vehicle_id="CAMION-1", operator="demo-campo", route=route)["id"]

    def in_transit(self, *allocations: str, **kwargs: Any) -> str:
        dispatch = self.planned(*allocations, **kwargs)
        self.run_as("autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="Informe vial de hoy")
        self.run_as("campo", "dispatch.depart", dispatch_id=dispatch)
        return dispatch

    @staticmethod
    def delivery(dispatch: str, allocation: str, received: Any, evidence: bool = True) -> Dict[str, Any]:
        return {"dispatch_id": dispatch, "lines": [{"allocation_id": allocation, "received": received}],
                "receiver_role": "COMMITTEE_MEMBER",
                "evidence": [{"kind": "SIGNED_RECEIPT", "reference": "REC-0001"}] if evidence else []}

    def verify_delivery(self, confirmation: str, allocation: str, received: Any, note: str = "") -> None:
        self.run_as("verifica", "delivery.verify", confirmation_id=confirmation, note=note,
                    lines=[{"allocation_id": allocation, "received": received}])

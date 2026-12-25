"""Roles, sessions, audit, concurrency, CSV, backup, and agreement with FDE-Workbench."""

import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from pydantic import ValidationError

from flood_logistics.api.app import create_app, from_environment
from flood_logistics.application import csv_io, report, synthetic_gate
from flood_logistics.application.commands import OFFLINE, PAYLOADS
from flood_logistics.application.handlers import HANDLERS
from flood_logistics.application.service import Service
from flood_logistics.domain.errors import DomainError
from flood_logistics.domain.models import Provenance, ResourceItem
from flood_logistics.domain.policies import Policy
from flood_logistics.domain.roles import PERMISSIONS, Role
from flood_logistics.domain.states import TRANSITIONS
from flood_logistics.infrastructure import audit, backup, users
from flood_logistics.infrastructure.database import Database
from flood_logistics.infrastructure.repository import Repository
from flood_logistics.infrastructure.users import save_user
from flood_logistics.synthetic import actor
from tests.support import PASSWORD, POSTGRES, WorkflowCase

HEADERS = {"x-flood-client": "1"}


class Structure(unittest.TestCase):
    def test_every_command_has_a_contract_a_handler_and_a_permission(self):
        self.assertEqual(set(PAYLOADS), set(HANDLERS))
        self.assertLessEqual(set(PAYLOADS), set(PERMISSIONS))

    def test_administrators_cannot_allocate_dispatch_or_verify(self):
        for command in PAYLOADS:
            if command.split(".")[0] in ("request", "allocation", "dispatch", "delivery", "goods", "lot"):
                self.assertNotIn(Role.ADMIN, PERMISSIONS[command], command)

    def test_every_target_state_is_defined(self):
        for kind, rows in TRANSITIONS.items():
            for targets in rows.values():
                self.assertLessEqual(targets, set(rows), kind)

    def test_agrees_with_the_workbench_provenance_vocabulary(self):
        root = Path(__file__).resolve().parents[3]
        self.assertTrue((root / "fde_workbench").is_dir(), "after moving this folder, install the Workbench or drop this test")
        sys.path.insert(0, str(root))
        self.addCleanup(sys.path.remove, str(root))
        from fde_workbench.domain.provenance import ProvenanceType
        self.assertEqual({p.value for p in Provenance}, {p.value for p in ProvenanceType})


class Controls(WorkflowCase):
    def test_two_people_are_required(self):
        both = actor("demo-coordina")._replace(roles=frozenset({Role.COORDINATOR, Role.APPROVER}))
        request = self.verified_request()
        allocation = self.service.run(both, "allocation.propose", {
            "request_id": request, "line_id": "L1", "lot_id": self.lots["water"], "amount": 40, "unit": "bidon"})["id"]
        with self.assertRaises(DomainError) as caught:
            self.service.run(both, "allocation.authorize", {"allocation_id": allocation})
        self.assertEqual(caught.exception.code, "SAME_PERSON")
        relaxed = Service(self.db, Policy(require_two_people=False), self.clock)
        relaxed.run(both, "allocation.authorize", {"allocation_id": allocation})

    def test_simultaneous_approvals_cannot_promise_the_same_stock(self):
        # 10 boxes of 10 blankets each, four times over, against 300 in stock.
        proposals = []
        for number in range(4):
            request = self.new_request(item="FRAZADA", amount=100, unit="unidad", ref=f"LISTA-{number}")
            for _ in range(number):  # it looks like each earlier one, and a person decides on each
                self.run_as("verifica", "request.decide_duplicate", request_id=request, is_duplicate=False, reason="Otro grupo")
            self.verify(request, 100)
            proposals.append(self.propose(request, "blankets", 100, "unidad"))
        outcomes = []

        def approve(allocation: str) -> None:
            try:
                self.run_as("autoriza", "allocation.authorize", allocation_id=allocation)
                outcomes.append("OK")
            except DomainError as error:
                outcomes.append(error.code)
        threads = [threading.Thread(target=approve, args=(p,)) for p in proposals]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(outcomes), ["INSUFFICIENT_STOCK", "OK", "OK", "OK"])
        self.assertEqual(self.free("blankets"), 0)

    def test_audit_detects_changes_made_outside_the_application(self):
        request = self.new_request()
        for damage in (
                "UPDATE requests SET payload = REPLACE(payload, 'LISTA-01', 'LISTA-99')",
                "UPDATE audit_log SET actor = 'otro' WHERE seq = 5",
                "DELETE FROM audit_log WHERE seq = (SELECT MAX(seq) FROM audit_log)",
                "UPDATE stock_movements SET on_hand_delta = on_hand_delta + 1 WHERE seq = 1",
                "UPDATE requests SET state = 'VERIFIED'",
                "UPDATE users SET roles = 'APPROVER' WHERE username = 'demo-campo'",
                "UPDATE users SET active = 0 WHERE username = 'demo-campo'",
                f"DELETE FROM requests WHERE id = '{request}'"):
            with self.subTest(damage), self.assertRaises(ZeroDivisionError), self.db.transaction() as tx:
                tx.execute(damage)
                self.assertFalse(audit.verify(tx)["valid"])
                raise ZeroDivisionError  # undo the damage

    def test_stock_count_difference_is_recorded(self):
        self.run_as("deposito", "lot.adjust", lot_id=self.lots["hygiene"], counted_base=77, reason="Conteo semanal")
        self.assertEqual(self.free("hygiene"), 77)
        self.assertEqual(self.open_kinds(), ["STOCK_DISCREPANCY"])
        self.assertEqual(report.build(self.service, actor("demo-coordina"))["metrics"]["inventory_discrepancies"], 1)

    def test_field_operator_sees_only_their_own_work(self):
        dispatch = self.in_transit(self.allocated(self.verified_request()))
        mine, other = self.view("campo"), self.view("campo2")
        self.assertEqual([d["id"] for d in mine["dispatches"]], [dispatch])
        self.assertEqual((other["dispatches"], other["allocations"], other["requests"], other["routes"]), ([], [], [], []))
        for section in ("lots", "exceptions", "users"):
            self.assertNotIn(section, mine)
        self.refused("NOT_YOUR_DISPATCH", "campo2", "dispatch.fail", id=dispatch, reason="x")

    def test_nobody_verifies_a_request_they_registered(self):
        request = self.run_as("verifica", "request.create", self.request_payload())["id"]
        self.refused("SAME_PERSON", "verifica", "request.verify", request_id=request, source_checked=True, location_checked=True,
                     quantity_checked=True, urgency_checked=True, method="x", lines=[{"line_id": "L1", "verified_base": 800}])

    def test_route_closure_is_not_replaced_by_someone_using_the_same_source_name(self):
        for who, status in (("campo", "CLOSED"), ("campo2", "PASSABLE")):
            self.clock.advance(minutes=1)
            answer = self.run_as(who, "route.report", route="RUTA-DEMO-9", status=status, source="Policía ficticia")
        self.assertEqual(answer["assessment"], "CONFLICTING")

    def test_site_locations_only_reach_roles_that_need_them(self):
        for who, sees in (("carga", False), ("deposito", False), ("admin", False), ("campo", True), ("verifica", True), ("autoriza", True)):
            site = self.find("sites", "SITIO-A", who)
            self.assertEqual("Predio ficticio" in str(site), sees, who)
            self.assertEqual(site["current_check"]["status"], "OPEN")

    # Synthetic data only

    def test_every_way_in_refuses_records_that_are_not_marked_as_invented(self):
        site = {"shelter_id": "SITIO-A", "status": "OPEN", "source": "Visita"}
        for who, command, payload in (
                ("carga", "request.create", {**self.request_payload(), "provenance": "CUSTOMER_PROVIDED"}),
                ("admin", "organization.create", {"id": "ORG-2", "name": "Fundación Ejemplo"}),
                ("admin", "site.create", {"id": "SITIO-C", "name": "Polideportivo", "district": "Distrito Demo"}),
                ("admin", "site.create", {"id": "SITIO-C", "name": "Refugio Demo", "district": "Centro"}),
                ("campo", "site.check", {**site, "location": {"description": "Escuela del barrio"}}),
                ("campo", "site.check", {**site, "location": {"description": "Predio ficticio", "latitude": -25.1, "longitude": -57.1}}),
                ("campo", "route.report", {"route": "RUTA-9", "status": "CLOSED", "source": "Visita"}),
                ("campo", "route.report", {"route": "DEMOCRACIA", "status": "CLOSED", "source": "Visita"}),
                ("deposito", "lot.receive", {"item_id": "ARROZ", "warehouse": "GALPON-3", "supplied_by_org_id": "ORG-DEMO", "amount": 1,
                                             "unit": "kg", "source_document": "REM-9"})):
            with self.subTest(command=command, payload=payload):
                self.refused("SYNTHETIC_ONLY", who, command, **payload)
                if command in OFFLINE:
                    self.assertEqual(self.sync(who, self.operation(command, payload, who=who))[0]["code"], "SYNTHETIC_ONLY")
        planned = {"shelter_id": "SITIO-A", "allocation_ids": [self.allocated(self.verified_request())], "vehicle_id": "CAMION-1", "operator": "demo-campo"}
        self.refused("SYNTHETIC_ONLY", "coordina", "dispatch.plan", route="RUTA-9", **planned)
        rows = ",".join(csv_io.COLUMNS["lots"]) + "\nARROZ,GALPON-3,ORG-DEMO,1,kg,,REM-9\n"
        answer = csv_io.import_csv(self.service, actor("demo-deposito"), "lots", rows, commit=True)
        self.assertEqual((answer["imported"], len(answer["errors"])), (0, 1))
        with self.assertRaises(DomainError):
            save_user(self.db, self.clock(), "test", "ana-perez", [Role.FIELD], PASSWORD)

    def test_no_setting_opens_the_door_to_real_data(self):
        with self.assertRaises(ValidationError):
            Policy(synthetic_only=False)
        with mock.patch.dict(os.environ, {"FLOOD_REAL_DATA_LEGALLY_REVIEWED": "yes"}), self.assertRaises(DomainError) as caught:
            from_environment()
        self.assertEqual(caught.exception.code, "SYNTHETIC_ONLY")

    def test_a_database_with_other_data_is_not_served(self):
        synthetic_gate.check_database(self.db)
        with self.db.transaction() as tx:
            repo = Repository(tx, self.clock(), "demo-admin")
            repo.add(ResourceItem(id="OTRO", name="Arroz", category="FOOD", base_unit="kg", provenance="CUSTOMER_PROVIDED"))
        with self.assertRaises(DomainError) as caught:
            synthetic_gate.check_database(self.db)
        self.assertEqual(caught.exception.code, "SYNTHETIC_ONLY")

    def test_route_reports_say_that_nobody_verified_them(self):
        self.run_as("campo", "route.report", route="RUTA-DEMO-1", status="PASSABLE", source="Ministerio (ficticio), informe oficial")
        route = next(r for r in self.view("autoriza")["routes"] if r["route"] == "RUTA-DEMO-1")
        self.assertEqual((route["verification"], route["reporters"]), ("UNVERIFIED", 2))

    # HTTP

    def client(self) -> TestClient:
        client = TestClient(create_app(self.service, secure_cookie=False), headers=HEADERS)
        self.addCleanup(client.close)
        return client

    def test_nothing_is_readable_without_logging_in(self):
        client = self.client()
        for path in ("/api/snapshot", "/api/report", "/api/report.zip", "/api/history/x", "/api/template/lots.csv"):
            self.assertEqual(client.get(path).status_code, 401, path)
        for path, body in (("/api/sync", {"operations": []}), ("/api/commands", {"op_id": "a" * 16, "command": "x", "payload": {}})):
            self.assertEqual(client.post(path, json=body).status_code, 401, path)
        self.assertEqual(client.get("/..%2fapi%2fapp.py").status_code, 404)

    def test_login_session_and_lockout(self):
        client = self.client()
        self.assertEqual(client.post("/api/login", json={"username": "demo-carga", "password": PASSWORD}).json()["roles"], ["INTAKE"])
        cookie = client.cookies["flood_session"]
        with self.db.reading() as tx:
            self.assertNotIn(cookie, str(tx.all("SELECT token_hash FROM sessions")))
        self.assertEqual(client.get("/api/report").status_code, 403)
        self.assertEqual(client.post("/api/logout", headers={"x-flood-client": "0"}).status_code, 403, "another site cannot post")
        self.clock.advance(hours=13)
        self.assertEqual(client.get("/api/snapshot").status_code, 401)
        for _ in range(5):
            self.assertEqual(client.post("/api/login", json={"username": "demo-carga", "password": "mala"}).status_code, 401)
        self.assertEqual(client.post("/api/login", json={"username": "demo-carga", "password": PASSWORD}).status_code, 401)
        self.clock.advance(minutes=16)
        self.assertEqual(client.post("/api/login", json={"username": "demo-carga", "password": PASSWORD}).status_code, 200)

    # CSV

    def test_csv_import_is_all_or_nothing_and_not_repeatable(self):
        header = ",".join(csv_io.COLUMNS["lots"]) + "\n"
        good = header + "FRAZADA,DEP-DEMO-1,ORG-DEMO,12,caja,,REM-100\nARROZ,DEP-DEMO-1,ORG-DEMO,\"12,5\",kg,31/12/2027,REM-101\n"
        bad = good + "ARROZ,DEP-DEMO-1,ORG-DEMO,1.500,kg,,REM-102\nARROZ,DEP-DEMO-1,ORG-DEMO,5,kit,,REM-103\n"
        who = actor("demo-deposito")
        before = len(self.view()["lots"])
        result = csv_io.import_csv(self.service, who, "lots", bad, commit=True)
        self.assertEqual([e["row"] for e in result["errors"]], [4, 5])
        self.assertEqual(csv_io.import_csv(self.service, who, "lots", good, commit=False)["ready"], True)
        self.assertEqual(len(self.view()["lots"]), before)
        self.assertEqual(csv_io.import_csv(self.service, who, "lots", good, commit=True)["imported"], 2)
        self.assertEqual(len(self.view()["lots"]), before + 2)
        with self.assertRaises(DomainError):
            csv_io.import_csv(self.service, who, "lots", good, commit=True)
        again = csv_io.import_csv(self.service, who, "lots", good + "ARROZ,DEP-DEMO-1,ORG-DEMO,1,kg,,REM-104\n", commit=True)
        self.assertEqual([e["row"] for e in again["errors"]], [2, 3], "the same receipt in another file is caught too")

    def test_csv_requests_and_formula_cells(self):
        text = ";".join(csv_io.COLUMNS["requests"]) + "\nSITIO-A;AGUA-BIDON;5;bidon;HIGH;LIST;LISTA-9;;=1+1\n"
        self.assertEqual(csv_io.import_csv(self.service, actor("demo-carga"), "requests", text, commit=True)["imported"], 1)
        self.assertIn("'=1+1", csv_io.write_csv(["a"], [["=1+1"]]))
        with self.assertRaises(DomainError):
            csv_io.import_csv(self.service, actor("demo-campo"), "requests", text, commit=True)

    # Backup

    @unittest.skipIf(POSTGRES, "PostgreSQL uses pg_dump")
    def test_backup_and_restore(self):
        kept = self.new_request()
        users.log_in(self.db, self.clock(), "demo-carga", PASSWORD)
        manifest = backup.back_up(self.db, self.folder.name + "/copias", self.clock())
        lost = self.new_request(ref="LISTA-02")
        file = f"{self.folder.name}/copias/{manifest['file']}"
        self.assertEqual({Path(p).stat().st_mode & 0o077 for p in (file, self.db.url)}, {0}, "only this account can read them")
        result = backup.restore(file, self.db.url, self.clock())
        self.assertEqual(result["audit"]["head_hash"], manifest["audit"]["head_hash"])
        self.assertEqual([r["id"] for r in self.view()["requests"]], [kept])
        with self.db.reading() as tx:
            self.assertEqual(tx.one("SELECT COUNT(*) FROM sessions")[0], 0, "a restore brings back no open session")
        with self.assertRaises(DomainError):
            Database(self.folder.name + "/mal-escrito.sqlite3", must_exist=True)
        aside = Service(Database(result["previous_database"]), Policy(), self.clock)
        with aside.db.reading() as tx:
            self.assertTrue(tx.one("SELECT 1 FROM requests WHERE id = ?", (lost,)), "the replaced database is kept")
        with open(file, "r+b") as handle:
            handle.seek(5000)
            handle.write(b"damage")
        with self.assertRaises(DomainError):
            backup.restore(file, self.db.url, self.clock())


if __name__ == "__main__":
    unittest.main()

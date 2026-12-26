"""Attempts to break the server. A failing test here is an open defect, not a broken test."""

import io
import json
import random
import re
import threading
import time
import unittest
import uuid
import zipfile
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Dict, List

import httpx
from fastapi.testclient import TestClient

from flood_logistics.api.app import create_app
from flood_logistics.application import csv_io, report
from flood_logistics.application.commands import PAYLOADS
from flood_logistics.application.service import Actor
from flood_logistics.domain.errors import DomainError
from flood_logistics.domain.privacy import check_text
from flood_logistics.domain.roles import Role
from flood_logistics.infrastructure import audit, backup
from flood_logistics.infrastructure.database import Database
from flood_logistics.synthetic import USERS, actor
from tests.browser_support import ServerProcess
from tests.support import PASSWORD, POSTGRES, WorkflowCase

HEADERS = {"x-flood-client": "1"}
BY_ROLE = {roles[0].value: name for name, roles in reversed(list(USERS.items()))}
TABLES = ("organizations", "items", "lots", "shelters", "requests", "allocations", "vehicles", "route_conditions", "dispatches",
          "evidence", "confirmations", "exceptions", "sync_conflicts", "stock_movements", "audit_log", "processed_operations")


def together(*jobs: Callable[[], Any]) -> List[Any]:
    """Run at the same moment. Returns each result, or the refusal code, or the unexpected exception."""
    barrier, results = threading.Barrier(len(jobs)), [None] * len(jobs)

    def work(index: int, job: Callable[[], Any]) -> None:
        barrier.wait()
        try:
            results[index] = job()
        except DomainError as error:
            results[index] = error.code
        except Exception as error:  # noqa: BLE001
            results[index] = error
    threads = [threading.Thread(target=work, args=pair) for pair in enumerate(jobs)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return results


class Case(WorkflowCase):
    def client(self, who: str = "") -> TestClient:
        client = TestClient(create_app(self.service, secure_cookie=False), headers=HEADERS, raise_server_exceptions=False)
        self.addCleanup(client.close)
        if who:
            self.assertEqual(client.post("/api/login", json={"username": f"demo-{who}", "password": PASSWORD}).status_code, 200)
        return client

    def post_raw(self, client: TestClient, path: str, body: str) -> Any:
        return client.post(path, content=body.encode(), headers={"content-type": "application/json"})

    def everything_stored(self) -> str:
        with self.db.reading() as tx:
            return "\n".join(str(row) for table in TABLES for row in tx.all(f"SELECT * FROM {table}"))

    def stock(self, lot_id: str) -> tuple:
        lot = self.find("lots", lot_id)
        return Decimal(lot["on_hand"]), Decimal(lot["reserved"])

    def account(self, dispatch: str, allocation: str, **amounts: Any) -> None:
        self.run_as("deposito", "goods.account", dispatch_id=dispatch, reason="Conteo al volver",
                    lines=[{"allocation_id": allocation, **amounts}])


# Stock ledger

class Model:
    """The rules of the ledger written a second time, without looking at the application."""

    def __init__(self) -> None:
        self.lots: Dict[str, List[Decimal]] = {}  # on hand, reserved
        self.need: Dict[str, tuple] = {}          # request -> (item, need)
        self.allocations: Dict[str, dict] = {}
        self.dispatches: Dict[str, dict] = {}
        self.busy: Dict[str, str] = {}
        self.outside = Decimal(0)

    def uncovered(self, request: str) -> Decimal:
        total = Decimal(0)
        for a in self.allocations.values():
            if a["request"] == request:
                moving = a["state"] == "DISPATCHED" and self.dispatches[a["dispatch"]]["state"] in ("IN_TRANSIT", "DELIVERY_REPORTED")
                total += a["amount"] if a["state"] in ("PROPOSED", "AUTHORIZED") or moving else a["delivered"]
        return self.need[request][1] - total


class LedgerInvariants(Case):
    STEPS = 130

    def test_random_command_sequences_match_an_independent_model(self):
        for seed in (1, 20, 300):
            with self.subTest(seed=seed):
                if seed != 1:
                    self.folder.cleanup()
                    self.doCleanups()
                    self.setUp()
                self.play(random.Random(seed))

    def play(self, rng: random.Random) -> None:
        model = Model()
        items = {"blankets": ("FRAZADA", "unidad", 300), "water": ("AGUA-BIDON", "l", 2000)}
        for name, (_, _, amount) in items.items():
            model.lots[name] = [Decimal(amount), Decimal(0)]
        for number, name in enumerate(["blankets", "blankets", "water", "water"]):
            item, unit, amount = items[name]
            request = self.new_request(item=item, amount=amount, unit=unit, ref=f"LISTA-{number}")
            if self.find("requests", request)["possible_duplicate_of"]:
                self.run_as("verifica", "request.decide_duplicate", request_id=request, is_duplicate=False, reason="Otro grupo")
            self.verify(request, amount)
            model.need[request] = (name, Decimal(amount))
        applied = 0
        for step in range(self.STEPS):
            action = rng.choice(["propose"] * 3 + ["authorize"] * 3 + ["plan", "plan", "depart", "depart", "deliver", "deliver", "account",
                                                                      "account", "reject", "release", "cancel", "fail", "adjust"])
            expected, attempt, apply = getattr(self, f"step_{action}")(rng, model, items)
            if attempt is None:
                continue
            try:
                result, outcome = attempt(), True
            except DomainError as error:
                result, outcome = error, False
            self.assertEqual(outcome, expected, f"step {step} {action}: {getattr(result, 'message', result)}")
            if outcome:
                apply(result)
                applied += 1
            for name, (on_hand, reserved) in model.lots.items():
                self.assertEqual(self.stock(self.lots[name]), (on_hand, reserved), f"step {step} {action} {name}")
                self.assertTrue(0 <= reserved <= on_hand)
            for request in model.need:
                shown = Decimal(self.find("requests", request)["progress"]["L1"]["uncovered"])
                self.assertEqual(shown, model.uncovered(request), f"step {step} {action}")
        self.assertGreater(applied, self.STEPS / 6, "the sequence must do real work")
        away = sum((a["amount"] - a["returned"] for a in model.allocations.values() if a["state"] in ("DISPATCHED", "SETTLED")), Decimal(0))
        self.assertEqual(sum(x[0] for x in model.lots.values()) + away, 2300 + model.outside, "nothing appears or vanishes")

    def pick(self, rng: random.Random, options: Any) -> Any:
        options = sorted(options)
        return rng.choice(options) if options else None

    def step_propose(self, rng, model, items):
        request = self.pick(rng, model.need)
        name = rng.choice([model.need[request][0]] * 5 + ["blankets", "water"])
        amount = Decimal(rng.choice([1, 40, 90, 120, 300]))
        on_hand, reserved = model.lots[name]
        ok = name == model.need[request][0] and amount <= model.uncovered(request) and amount <= on_hand - reserved
        # Units differ per item, so a wrong lot is refused for its item before units matter.
        run = lambda: self.propose(request, name, amount, items[name][1])  # noqa: E731
        return ok, run, lambda new: model.allocations.update({new: dict(
            request=request, lot=name, amount=amount, state="PROPOSED", dispatch=None, delivered=Decimal(0), returned=Decimal(0), lost=Decimal(0))})

    def on_allocation(self, rng, model, who, command, wanted, target, change, extra=lambda a: True):
        name = self.pick(rng, [k for k, a in model.allocations.items() if a["state"] == wanted]) if rng.random() < .8 else self.pick(rng, model.allocations)
        if name is None:
            return False, None, None
        a = model.allocations[name]
        field = {"allocation_id": name} if command.endswith("authorize") else {"id": name, "reason": "Prueba"}

        def apply(_: Any) -> None:
            a["state"] = target
            model.lots[a["lot"]][1] += change * a["amount"]
        return a["state"] == wanted and extra(a), lambda: self.run_as(who, command, field), apply

    def step_authorize(self, rng, model, items):
        return self.on_allocation(rng, model, "autoriza", "allocation.authorize", "PROPOSED", "AUTHORIZED", 1,
                                  lambda a: model.lots[a["lot"]][0] - model.lots[a["lot"]][1] >= a["amount"])

    def step_reject(self, rng, model, items):
        return self.on_allocation(rng, model, "autoriza", "allocation.reject", "PROPOSED", "REJECTED", 0)

    def step_release(self, rng, model, items):
        return self.on_allocation(rng, model, "coordina", "allocation.release", "AUTHORIZED", "RELEASED", -1, lambda a: not a["dispatch"])

    def step_plan(self, rng, model, items):
        ready = [k for k, a in model.allocations.items() if a["state"] == "AUTHORIZED" and not a["dispatch"]]
        chosen = rng.sample(sorted(ready), min(len(ready), rng.choice([1, 2])))
        if not chosen:
            return False, None, None
        vehicle = rng.choice(["CAMION-1", "LANCHA-1"])

        def run() -> str:
            dispatch = self.run_as("coordina", "dispatch.plan", shelter_id="SITIO-A", allocation_ids=chosen, vehicle_id=vehicle,
                                   operator="demo-campo", route="RUTA-DEMO-1")["id"]
            self.run_as("autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="Informe")
            return dispatch

        def apply(new: str) -> None:
            model.dispatches[new] = {"state": "AUTHORIZED", "allocations": chosen, "vehicle": vehicle}
            model.busy[vehicle] = new
            for a in chosen:
                model.allocations[a]["dispatch"] = new
        return vehicle not in model.busy, run, apply

    def on_dispatch(self, rng, model, who, command, wanted, target, after):
        name = self.pick(rng, [k for k, d in model.dispatches.items() if d["state"] == wanted]) if rng.random() < .8 else self.pick(rng, model.dispatches)
        if name is None:
            return False, None, None
        d = model.dispatches[name]
        field = {"dispatch_id": name} if command == "dispatch.depart" else {"id": name, "reason": "Prueba"}

        def apply(_: Any) -> None:
            d["state"] = target
            if target != "IN_TRANSIT":
                model.busy.pop(d["vehicle"])
            for a in d["allocations"]:
                after(model.allocations[a])
        return d["state"] == wanted, lambda: self.run_as(who, command, field), apply

    def step_depart(self, rng, model, items):
        def issue(a: dict) -> None:
            a["state"] = "DISPATCHED"
            model.lots[a["lot"]][0] -= a["amount"]
            model.lots[a["lot"]][1] -= a["amount"]
        return self.on_dispatch(rng, model, "campo", "dispatch.depart", "AUTHORIZED", "IN_TRANSIT", issue)

    def step_cancel(self, rng, model, items):
        return self.on_dispatch(rng, model, "coordina", "dispatch.cancel", "AUTHORIZED", "CANCELLED", lambda a: a.update(dispatch=None))

    def step_fail(self, rng, model, items):
        return self.on_dispatch(rng, model, "campo", "dispatch.fail", "IN_TRANSIT", "FAILED", lambda a: None)

    def step_deliver(self, rng, model, items):
        name = self.pick(rng, [k for k, d in model.dispatches.items() if d["state"] == "IN_TRANSIT"])
        if name is None:
            return False, None, None
        d = model.dispatches[name]
        got = {a: model.allocations[a]["amount"] - (rng.choice([0, 0, 1]) if model.allocations[a]["amount"] else 0) for a in d["allocations"]}
        lines = [{"allocation_id": a, "received": str(v)} for a, v in got.items()]

        def run() -> None:
            op = self.operation("delivery.report", {**self.delivery(name, "", 0), "lines": lines})
            for _ in range(rng.choice([1, 3])):  # the device may send it again
                answer = self.sync("campo", op)[0]
                self.assertEqual(answer["outcome"], "APPLIED")
            self.run_as("verifica", "delivery.verify", confirmation_id=answer["id"], lines=lines)

        def apply(_: Any) -> None:
            model.busy.pop(d["vehicle"])
            d["state"] = "CLOSED"
            for a, v in got.items():
                record = model.allocations[a]
                record["delivered"] = v
                if v == record["amount"]:
                    record["state"] = "SETTLED"
        return True, run, apply

    def step_account(self, rng, model, items):
        name = self.pick(rng, [k for k, a in model.allocations.items() if a["state"] == "DISPATCHED"])
        if name is None:
            return False, None, None
        a = model.allocations[name]
        missing = a["amount"] - a["delivered"] - a["returned"] - a["lost"]
        returned, lost = Decimal(rng.choice([0, 1, int(missing)])), Decimal(rng.choice([0, 0, 1]))
        closed = model.dispatches[a["dispatch"]]["state"] in ("FAILED", "CLOSED")

        def apply(_: Any) -> None:
            a["returned"] += returned
            a["lost"] += lost
            model.lots[a["lot"]][0] += returned
            if returned + lost and returned + lost == missing:
                a["state"] = "SETTLED"
        return closed and returned + lost <= missing, lambda: self.account(a["dispatch"], name, returned=str(returned), lost=str(lost)), apply

    def step_adjust(self, rng, model, items):
        name = self.pick(rng, model.lots)
        on_hand, reserved = model.lots[name]
        counted = on_hand + rng.choice([-30, -1, 0, 1, 5])
        if counted < 0:
            return False, None, None

        def apply(_: Any) -> None:
            model.outside += counted - on_hand
            model.lots[name][0] = counted
        return counted >= reserved, lambda: self.run_as("deposito", "lot.adjust", lot_id=self.lots[name], counted_base=str(counted), reason="Conteo"), apply


# Concurrency and replays

class Concurrency(Case):
    def test_same_operation_from_many_threads_applies_once(self):
        op = self.operation("request.create", self.request_payload(), who="carga")
        answers = together(*[lambda: self.sync("carga", op)[0]] * 6)
        self.assertEqual([a["outcome"] for a in answers], ["APPLIED"] * 6)
        self.assertEqual(sum(not a.get("repeated") for a in answers), 1)
        self.assertEqual(len(self.view()["requests"]), 1)

    def test_simultaneous_proposals_never_exceed_the_need(self):
        request = self.verified_request(100, item="FRAZADA", amount=100, unit="unidad")
        answers = together(*[lambda: self.propose(request, "blankets", 60, "unidad")] * 4)
        self.assertEqual(answers.count("DUPLICATE_ALLOCATION"), 3, answers)

    def test_one_vehicle_gets_one_dispatch(self):
        request = self.verified_request()
        allocations = [self.allocated(request, amount=10) for _ in range(3)]
        answers = together(*[lambda a=a: self.planned(a) for a in allocations])
        self.assertEqual(answers.count("VEHICLE_UNAVAILABLE"), 2, answers)

    def test_one_allocation_goes_into_one_dispatch(self):
        allocation = self.allocated(self.verified_request())

        def plan(vehicle: str) -> Any:
            return self.run_as("coordina", "dispatch.plan", shelter_id="SITIO-A", allocation_ids=[allocation], vehicle_id=vehicle,
                               operator="demo-campo", route="RUTA-DEMO-1")
        self.assertEqual(together(lambda: plan("CAMION-1"), lambda: plan("LANCHA-1")).count("ALLOCATION_NOT_READY"), 1)

    def test_simultaneous_edits_keep_every_version(self):
        request = self.new_request()

        def edit(amount: int) -> Any:
            return self.sync("carga", self.operation("request.update", {
                "request_id": request, "lines": [{"item_id": "AGUA-BIDON", "amount": amount, "unit": "bidon"}], "urgency": "HIGH"},
                who="carga", device=f"tel-{amount}", base_version=1))[0]["outcome"]
        answers = together(*[lambda n=n: edit(n) for n in (51, 52, 53, 54)])
        self.assertEqual(sorted(answers), ["APPLIED", "CONFLICT", "CONFLICT", "CONFLICT"])
        kept = {c["device_copy"]["lines"][0]["amount"] for c in self.view()["conflicts"]} | {self.find("requests", request)["lines"][0]["amount"]}
        self.assertEqual({int(Decimal(str(x))) for x in kept}, {51, 52, 53, 54})

    def test_queue_in_any_order_reaches_one_result(self):
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        create = self.operation("request.create", self.request_payload(item="ARROZ", unit="bolsa", ref="LISTA-9"))
        request = "PED-" + create["op_id"].replace("-", "")[:12].upper()
        edit = self.operation("request.update", {"request_id": request, "lines": [{"item_id": "ARROZ", "amount": 7, "unit": "bolsa"}],
                                                 "urgency": "HIGH"}, base_version=1)
        deliver = self.operation("delivery.report", self.delivery(dispatch, allocation, 800))
        first = self.sync("campo", edit, deliver, create)
        self.assertEqual([r.get("code", r["outcome"]) for r in first], ["NOT_FOUND", "APPLIED", "APPLIED"])
        rng, queue = random.Random(7), [create, edit, deliver]
        for _ in range(6):
            rng.shuffle(queue)
            self.assertEqual({r["outcome"] for r in self.sync("campo", *queue, *queue)}, {"APPLIED"})
        view = self.view()
        self.assertEqual((len(view["confirmations"]), len(view["evidence"]), len(view["requests"])), (1, 1, 2))
        self.assertEqual(self.find("requests", request)["lines"][0]["amount"], "7")

    def test_operation_id_of_another_person_gives_nothing_away(self):
        op = self.operation("request.create", self.request_payload(), who="carga")
        self.sync("carga", op)
        self.assertEqual(self.sync("campo", {**op, "captured_by": "demo-campo"})[0], {
            "op_id": op["op_id"], "outcome": "REJECTED", "code": "OPERATION_REUSED", "message": "Ese identificador ya se usó para otra operación."})

    def test_queue_entry_without_its_author_or_time_is_refused(self):
        """Without them the server credits whoever is logged in, and takes an old observation as made now."""
        for field in ("captured_by", "captured_at"):
            op = self.operation("site.check", {"shelter_id": "SITIO-A", "location": {"description": "Predio ficticio"}, "status": "OPEN", "source": "Visita"})
            del op[field]
            with self.subTest(field):
                self.assertEqual(self.sync("campo", op)[0]["outcome"], "REJECTED")

    def test_matching_second_report_changes_nothing(self):
        """STATE_MACHINES.md: a corroborating report is kept and changes nothing."""
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        first = self.run_as("campo", "delivery.report", self.delivery(dispatch, allocation, 800))["id"]
        self.run_as("campo", "delivery.report", self.delivery(dispatch, allocation, 800, evidence=False))
        self.verify_delivery(first, allocation, 800)
        self.assertEqual(self.open_kinds(), [], "a finished delivery still asks for evidence")


# Who may do what

class Authorization(Case):
    def test_every_role_against_every_command(self):
        table = (Path(__file__).resolve().parents[1] / "docs/architecture/API_CONTRACTS.md").read_text(encoding="utf-8")
        documented = {c: set(r.split(", ")) for c, r in re.findall(r"^\| `([a-z_.]+)` \| ([A-Z, ]+) \|", table, re.M)}
        self.assertEqual(set(documented), set(PAYLOADS))
        before = self.everything_stored().count("'REFUSED'")
        for role, user in BY_ROLE.items():
            for command in PAYLOADS:
                with self.assertRaises(DomainError) as caught:
                    self.service.run(actor(user), command, {})
                self.assertEqual(caught.exception.code, "INVALID_DATA" if role in documented[command] else "NOT_AUTHORIZED", (role, command))
        self.assertEqual(self.everything_stored().count("'REFUSED'") - before, len(BY_ROLE) * len(PAYLOADS), "each refusal is logged")

    def test_every_role_reads_only_its_sections(self):
        allocation = self.allocated(self.verified_request())
        self.in_transit(allocation)
        optional = {"lots": "WAREHOUSE COORDINATOR APPROVER AUDITOR", "routes": "FIELD VERIFIER COORDINATOR APPROVER",
                    "exceptions": "VERIFIER WAREHOUSE COORDINATOR APPROVER AUDITOR", "conflicts": "VERIFIER WAREHOUSE COORDINATOR APPROVER AUDITOR",
                    "users": "COORDINATOR"}
        paths = {"/api/report": "COORDINATOR AUDITOR", "/api/report.zip": "AUDITOR", f"/api/history/{allocation}": "COORDINATOR AUDITOR"}
        for role, user in BY_ROLE.items():
            client = self.client(user.removeprefix("demo-"))
            shown = client.get("/api/snapshot").json()
            for section, roles in optional.items():
                self.assertEqual(section in shown, role in roles.split(), (role, section))
            for path, roles in paths.items():
                self.assertEqual(client.get(path).status_code, 200 if role in roles.split() else 403, (role, path))
            if role in ("INTAKE", "ADMIN"):
                self.assertEqual((shown["dispatches"], shown["allocations"], shown["confirmations"], shown["evidence"], shown["vehicles"]),
                                 ([], [], [], [], []), role)

    def test_field_operator_cannot_touch_the_work_of_another(self):
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        request = self.new_request(item="ARROZ", unit="bolsa", ref="LISTA-5")
        report_payload = self.delivery(dispatch, allocation, 800)
        edit = {"request_id": request, "lines": [{"item_id": "ARROZ", "amount": 1, "unit": "bolsa"}], "urgency": "HIGH"}
        self.assertEqual([r["code"] for r in self.sync(
            "campo2", self.operation("delivery.report", report_payload, who="campo2"),
            self.operation("request.update", edit, who="campo2", base_version=1))], ["NOT_YOUR_DISPATCH", "NOT_YOUR_REQUEST"])
        self.refused("NOT_YOUR_DISPATCH", "campo2", "dispatch.fail", id=dispatch, reason="x")
        self.assertEqual(self.client("campo2").get(f"/api/history/{dispatch}").status_code, 403)

    def test_field_operator_cannot_add_evidence_to_another_persons_delivery(self):
        """Otherwise one operator can supply the proof that unlocks verification of another's report."""
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        confirmation = self.run_as("campo", "delivery.report", self.delivery(dispatch, allocation, 800, evidence=False))["id"]
        self.refused("NOT_YOUR_DISPATCH", "campo2", "delivery.add_evidence", confirmation_id=confirmation, kind="SIGNED_RECEIPT", reference="REC-9")

    def test_second_role_does_not_open_the_dispatches_of_others(self):
        """Someone with FIELD and INTAKE still may not see this dispatch, so may not report it either."""
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        both = Actor("demo-campo2", frozenset({Role.FIELD, Role.INTAKE}))
        with self.assertRaises(DomainError) as caught:
            self.service.run(both, "delivery.report", self.delivery(dispatch, allocation, 800), base_version=1)
        self.assertEqual(caught.exception.code, "NOT_YOUR_DISPATCH")

    def test_two_people_for_dispatch_and_delivery(self):
        allocation = self.allocated(self.verified_request())
        planner = Actor("demo-coordina", frozenset({Role.COORDINATOR, Role.APPROVER}))
        dispatch = self.planned(allocation)
        with self.assertRaises(DomainError) as caught:
            self.service.run(planner, "dispatch.authorize", {"dispatch_id": dispatch, "route_basis": "x"})
        self.assertEqual(caught.exception.code, "SAME_PERSON")
        self.run_as("autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="x")
        self.run_as("campo", "dispatch.depart", dispatch_id=dispatch)
        reporter = Actor("demo-campo", frozenset({Role.FIELD, Role.VERIFIER}))
        confirmation = self.service.run(reporter, "delivery.report", self.delivery(dispatch, allocation, 800), base_version=3)["id"]
        with self.assertRaises(DomainError) as caught:
            self.service.run(reporter, "delivery.verify", {"confirmation_id": confirmation, "lines": [{"allocation_id": allocation, "received": 800}]})
        self.assertEqual(caught.exception.code, "SAME_PERSON")


# States

class StateMachines(Case):
    def test_shortcuts_are_refused(self):
        request = self.new_request()
        self.refused("REQUEST_NOT_VERIFIED", "coordina", "allocation.propose", request_id=request, line_id="L1", lot_id=self.lots["water"], amount=1, unit="l")
        self.refused("INVALID_TRANSITION", "coordina", "request.close_unmet", id=request, reason="x")
        self.verify(request)
        for command, extra in (("request.reject", {"id": request, "reason": "x"}),):
            self.refused("INVALID_TRANSITION", "verifica", command, **extra)
        proposed = self.propose(request)
        self.refused("ALLOCATION_NOT_READY", "coordina", "dispatch.plan", shelter_id="SITIO-A", allocation_ids=[proposed],
                     vehicle_id="CAMION-1", operator="demo-campo", route="DEMO-R1")
        self.refused("INVALID_TRANSITION", "coordina", "allocation.release", id=proposed, reason="x")
        self.refused("STILL_ACTIVE", "coordina", "request.close_unmet", id=request, reason="x")
        self.run_as("autoriza", "allocation.authorize", allocation_id=proposed)
        self.refused("INVALID_TRANSITION", "autoriza", "allocation.authorize", allocation_id=proposed)
        dispatch = self.planned(proposed)
        self.refused("ALREADY_PLANNED", "coordina", "allocation.release", id=proposed, reason="x")
        self.refused("DISPATCH_NOT_AUTHORIZED", "campo", "dispatch.depart", dispatch_id=dispatch)
        self.refused("NOT_DEPARTED", "campo", "delivery.report", **self.delivery(dispatch, proposed, 800))
        self.refused("INVALID_TRANSITION", "campo", "dispatch.fail", id=dispatch, reason="x")
        self.run_as("autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="x")
        self.run_as("campo", "dispatch.depart", dispatch_id=dispatch)
        self.refused("INVALID_TRANSITION", "coordina", "dispatch.cancel", id=dispatch, reason="x")
        self.refused("NOTHING_TO_ACCOUNT", "deposito", "goods.account", dispatch_id=dispatch, reason="x", lines=[{"allocation_id": proposed, "lost": 1}])
        self.refused("INVALID_TRANSITION", "coordina", "vehicle.set_status", id="CAMION-1", state="AVAILABLE", reason="x")
        for state in ("ASSIGNED", "available", "", "DELIVERED"):
            self.refused("INVALID_TRANSITION", "coordina", "vehicle.set_status", id="LANCHA-1", state=state, reason="x")
            self.refused("INVALID_TRANSITION", "deposito", "lot.set_status", id=self.lots["rice"], state=state, reason="x")

    def test_vehicle_repaired_during_its_trip_is_not_given_to_a_second_dispatch(self):
        request = self.verified_request()
        first, second = self.allocated(request, amount=10), self.allocated(request, amount=10)
        dispatch = self.in_transit(first)
        self.run_as("deposito", "vehicle.set_status", id="CAMION-1", state="OUT_OF_SERVICE", reason="Avería")
        try:
            self.run_as("deposito", "vehicle.set_status", id="CAMION-1", state="AVAILABLE", reason="Reparado")
            other = self.planned(second)
        except DomainError:
            return  # refusing either step is a correct answer
        active = [d["id"] for d in self.view()["dispatches"] if d["vehicle_id"] == "CAMION-1" and d["state"] in ("PLANNED", "AUTHORIZED", "IN_TRANSIT")]
        self.assertNotEqual(sorted(active), sorted([dispatch, other]), "one truck is on two active dispatches")

    def test_failed_goods_cannot_come_back_twice(self):
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        self.run_as("campo", "dispatch.fail", id=dispatch, reason="Puente cortado")
        self.refused("MORE_THAN_MISSING", "deposito", "goods.account", dispatch_id=dispatch, reason="x", lines=[
            {"allocation_id": allocation, "returned": 500}, {"allocation_id": allocation, "returned": 500}])
        self.account(dispatch, allocation, returned=500)
        self.refused("MORE_THAN_MISSING", "deposito", "goods.account", dispatch_id=dispatch, reason="x", lines=[{"allocation_id": allocation, "returned": 301}])
        self.account(dispatch, allocation, returned=299, lost=1)
        self.assertEqual(self.stock(self.lots["water"]), (1999, 0))

    def test_an_edit_that_creates_a_new_duplicate_is_flagged(self):
        """The earlier decision was about water. Adding blankets matches a different request."""
        self.new_request()
        edited = self.new_request(ref="LISTA-02")
        self.run_as("verifica", "request.decide_duplicate", request_id=edited, is_duplicate=False, reason="Otro grupo")
        blankets = self.new_request(item="FRAZADA", unit="unidad", ref="LISTA-03")
        self.service.run(actor("demo-carga"), "request.update", {"request_id": edited, "urgency": "HIGH", "lines": [
            {"item_id": "AGUA-BIDON", "amount": 40, "unit": "bidon"}, {"item_id": "FRAZADA", "amount": 40, "unit": "unidad"}]}, base_version=2)
        self.assertEqual(self.find("requests", edited)["possible_duplicate_of"], blankets)

    def test_verifier_cannot_confirm_a_version_they_did_not_see(self):
        """The screen showed 40 containers of water. Someone changed the line to rice meanwhile."""
        request = self.new_request()
        self.service.run(actor("demo-carga"), "request.update", {
            "request_id": request, "urgency": "HIGH", "lines": [{"item_id": "ARROZ", "amount": 5, "unit": "bolsa"}]}, base_version=1)
        with self.assertRaises(DomainError):
            self.service.run(actor("demo-verifica"), "request.verify", {
                "request_id": request, "source_checked": True, "location_checked": True, "quantity_checked": True, "urgency_checked": True,
                "method": "Llamada", "lines": [{"line_id": "L1", "verified_base": 800}]}, base_version=1)

    def test_a_blank_reason_is_not_a_reason(self):
        request = self.new_request()
        self.refused("INVALID_DATA", "verifica", "request.reject", id=request, reason="   ")


# Quantities

class Quantities(Case):
    def create(self, amount: Any, item: str = "ARROZ", unit: str = "kg") -> Any:
        """The stored base amount, or None if refused. Through JSON, as a device sends it."""
        payload = json.loads(json.dumps(self.request_payload(item=item, unit=unit, amount="@")).replace('"@"', amount))
        answer = self.sync("carga", self.operation("request.create", payload, who="carga"))[0]
        self.assertNotEqual(answer["outcome"], "RETRY", amount)
        return Decimal(self.find("requests", answer["id"])["lines"][0]["base_amount"]) if answer["outcome"] == "APPLIED" else None

    def test_extremes(self):
        for amount in ("0", "-1", "NaN", "Infinity", "-Infinity", '"NaN"', '"sNaN"', '"Infinity"', "0.0001", '"0.0005"', "1e-7", "1e999", '"1e999999"',
                       "1000000001", '"1,5"', '"1.500,0"', '""', '" "', "null", "true", "[1]", "{}", '"12 kg"', '"0x10"', "1" + "0" * 400):
            with self.subTest(amount):
                self.assertIsNone(self.create(amount))
        for amount, stored in (("0.001", "0.001"), ('"0.001"', "0.001"), ("0.1", "0.1"), ("1000000000", "1000000000"), ('"1e3"', "1000"),
                               ('"1.500"', "1.5"), ('"007"', "7"), ("123456789.123", "123456789.123")):
            with self.subTest(amount):
                self.assertEqual(self.create(amount), Decimal(stored))

    def test_more_than_three_decimals_is_refused_however_many_there_are(self):
        for amount in ('"1.00000000000000000000000000000000001"', '"999999999.99999999999999999999999999"', '"1e-1999999"'):
            with self.subTest(amount):
                self.assertIsNone(self.create(amount), "a rounded quantity was stored")

    def test_units_and_counts(self):
        self.assertEqual(self.create("1", unit="g"), Decimal("0.001"))
        self.assertIsNone(self.create("0.5", unit="g"))
        self.assertIsNone(self.create("1.5", item="FRAZADA", unit="unidad"))
        self.assertEqual(self.create("1.5", item="FRAZADA", unit="caja"), 15)
        self.assertIsNone(self.create("1.05", item="FRAZADA", unit="caja"))
        self.assertIsNone(self.create("1", item="FRAZADA", unit="kg"))
        self.assertIsNone(self.create("1000000000", item="AGUA-BIDON", unit="bidon"))

    def test_a_line_verified_twice_is_refused(self):
        request = self.new_request()
        self.refused("INCOMPLETE_VERIFICATION", "verifica", "request.verify", request_id=request, source_checked=True, location_checked=True,
                     quantity_checked=True, urgency_checked=True, method="x",
                     lines=[{"line_id": "L1", "verified_base": 800}, {"line_id": "L1", "verified_base": 5}])


# Time

class Time(Case):
    def test_expiry_day_in_paraguay(self):
        self.verified = self.verified_request(500, item="ARROZ", amount=100, unit="bolsa")
        self.clock.now = self.clock.now.replace(year=2027, month=7, day=1, hour=2, minute=59)  # 30 June, 23:59 in Paraguay
        self.propose(self.verified, "rice", 1, "bolsa")
        self.clock.advance(minutes=1)
        self.refused("LOT_UNUSABLE", "coordina", "allocation.propose", request_id=self.verified, line_id="L1", lot_id=self.lots["rice"], amount=1, unit="bolsa")
        self.assertEqual(self.find("lots", self.lots["rice"])["free"], "0")

    def test_freshness_limits_to_the_microsecond(self):
        dispatch = self.planned(self.allocated(self.verified_request()))
        self.clock.advance(hours=6)  # the route report is exactly at its limit
        self.run_as("autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="x")
        self.clock.advance(microseconds=1)
        self.refused("ROUTE_UNCERTAIN", "autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="x")
        self.refused("ROUTE_CHANGED", "campo", "dispatch.depart", dispatch_id=dispatch)
        self.clock.advance(hours=6, microseconds=-1)  # so is the site check
        self.run_as("autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="x", accept_uncertain_route=True)
        self.clock.advance(microseconds=1)
        self.refused("SITE_CHECK_STALE", "campo", "dispatch.depart", dispatch_id=dispatch)

    def test_captured_at_from_wrong_clocks(self):
        def capture(value: Any) -> Dict[str, Any]:
            return self.sync("carga", {**self.operation("request.create", self.request_payload(), who="carga"), "captured_at": value})[0]
        self.assertEqual(capture("2026-12-25T08:30:00")["code"], "INVALID_DATA", "no time zone")
        self.assertEqual(self.find("requests", capture("2026-12-25T08:30:00-03:00")["id"])["captured_at"][:16], "2026-12-25T11:30")
        self.assertEqual(self.find("requests", capture("2031-01-01T00:00:00Z")["id"])["captured_at"][:10], "2026-12-25")
        self.assertEqual(self.find("requests", capture("1970-01-01T00:00:00Z")["id"])["captured_at"][:10], "1970-01-01")
        self.assertEqual(capture("ayer")["code"], "INVALID_DATA")
        self.assertEqual(self.client("coordina").get("/api/report").status_code, 200)

    def test_captured_at_at_the_edge_of_the_calendar(self):
        """A server error means RETRY, and the device would send this entry for ever."""
        for value in ("9999-12-31T23:59:59-03:00", "0001-01-01T00:00:00+05:00"):
            answer = self.sync("carga", {**self.operation("request.create", self.request_payload(), who="carga"), "captured_at": value})[0]
            with self.subTest(value):
                self.assertIn(answer["outcome"], ("APPLIED", "REJECTED"))

    def test_old_observation_does_not_make_a_site_fresh(self):
        dispatch = self.planned(self.allocated(self.verified_request()))
        self.clock.advance(hours=13)
        late = self.operation("site.check", {"shelter_id": "SITIO-A", "location": {"description": "Predio ficticio"}, "status": "OPEN", "source": "Visita"})
        late["captured_at"] = (self.clock.now - timedelta(hours=12, seconds=1)).isoformat()
        self.sync("campo", late)
        self.refused("SITE_CHECK_STALE", "autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="x", accept_uncertain_route=True)


# HTTP input

class HostileInput(Case):
    def op_text(self, payload: str, **fields: str) -> str:
        parts = {"op_id": json.dumps(str(uuid.uuid4())), "command": '"request.create"', "payload": payload, **fields}
        return "{" + ",".join(f'"{k}":{v}' for k, v in parts.items()) + "}"

    def assert_4xx(self, response: Any, label: Any) -> None:
        self.assertTrue(400 <= response.status_code < 500, (label, response.status_code, response.text[:200]))

    def test_malformed_shapes(self):
        client = self.client("carga")
        for body in ("", "null", "[]", "3", '"x"', "{", "{}", '{"op_id":1}', self.op_text("[]"), self.op_text("null"), self.op_text('"x"'),
                     self.op_text("{}"), self.op_text('{"lines":{}}'), self.op_text('{"lines":[[]]}'), self.op_text('{"lines":[null]}'),
                     self.op_text("{}", op_id='"short"'), self.op_text("{}", op_id='"' + "a" * 65 + '"'), self.op_text("{}", op_id='"aaaaaaaa/../aaaaaaaa"'),
                     self.op_text("{}", op_id="\"aaaaaaaaaaaaaaaa' OR 1=1\""), self.op_text("{}", command='"__class__"'), self.op_text("{}", command="[]"),
                     self.op_text("{}", base_version='"x"'), self.op_text("{}", extra="1"), self.op_text("{}", captured_at="1e300")):
            self.assert_4xx(self.post_raw(client, "/api/commands", body), body[:80])
        for body in ("", "[]", "{}", '{"operations":{}}', '{"operations":[1]}', '{"operations":[null]}', '{"operations":[' + ",".join(["{}"] * 201) + "]}"):
            self.assert_4xx(self.post_raw(client, "/api/sync", body), body[:80])
        for name in ("op_id", "command", "payload"):
            self.assertEqual(client.post("/api/sync", json={"operations": [{name: {"a": [1]}}]}).json()["results"][0]["outcome"], "REJECTED")
        self.assertEqual(client.post("/api/commands", content=b"x" * 2_000_001).status_code, 413)
        self.assertEqual(client.post("/api/commands", content=iter([b"{}"])).status_code, 413, "no declared length")

    def test_not_a_number_outside_the_payload(self):
        client = self.client("carga")
        for path, body in (("/api/commands", self.op_text("{}", op_id="NaN")), ("/api/commands", self.op_text("{}", base_version="Infinity")),
                           ("/api/sync", '{"operations":NaN}'), ("/api/login", '{"username":NaN,"password":"x"}')):
            with self.subTest(body):
                self.assert_4xx(self.post_raw(client, path, body), body)

    def test_half_a_character(self):
        """A length limit in a browser can cut an emoji in two. JSON carries the half as \\ud83d."""
        client = self.client("carga")
        payload = json.dumps({**self.request_payload(), "notes": "@"}).replace("@", "Urgente \\ud83d")
        self.assert_4xx(self.post_raw(client, "/api/commands", self.op_text(payload)), "command")
        self.assert_4xx(self.post_raw(client, "/api/login", '{"username":"\\ud83d","password":"x"}'), "login")

    def test_half_a_character_does_not_stay_in_the_queue_for_ever(self):
        bad = self.operation("request.create", {**self.request_payload(), "notes": "Urgente \ud83d"}, who="carga")
        good = self.operation("request.create", self.request_payload(ref="LISTA-2"), who="carga")
        self.assertEqual([r["outcome"] for r in self.sync("carga", bad, good)], ["REJECTED", "APPLIED"])

    def test_one_unprintable_operation_id_does_not_lose_the_answers_of_the_batch(self):
        good = json.dumps(self.operation("request.create", self.request_payload(), who="carga"))
        response = self.post_raw(self.client("carga"), "/api/sync", '{"operations":[{"op_id":"\\ud83d"},' + good + "]}")
        self.assertEqual(response.status_code, 200)

    def test_deep_nesting(self):
        client = self.client("carga")
        for depth in (50, 500, 900, 5000, 100000):
            with self.subTest(depth):
                body = self.op_text('{"lines":' + "[" * depth + "]" * depth + "}")
                self.assert_4xx(self.post_raw(client, "/api/commands", body), depth)
                answer = self.post_raw(client, "/api/sync", '{"operations":[' + body + "]}")
                self.assertLess(answer.status_code, 500)
                self.assertNotIn("RETRY", answer.text)

    def test_null_characters(self):
        """PostgreSQL text cannot hold a null character. Run with FLOOD_TEST_POSTGRES to cover it."""
        client = self.client("audita")
        self.assert_4xx(client.get("/api/history/%00"), "history")
        self.assert_4xx(client.post("/api/login", json={"username": "a\0", "password": "x"}), "login")
        self.assert_4xx(client.post("/api/commands", json={"op_id": "a" * 16, "command": "x\0", "payload": {}}), "command")
        self.run_as("carga", "request.create", {**self.request_payload(), "notes": "a\0b"})

    def test_odd_text_is_kept_or_refused_whole(self):
        for text in ("Ñemby ã ẽ ĩ õ ũ ỹ g̃", "\u202eatad", "👨‍👩‍👧‍👦", "<script>alert(1)</script>", "'; DROP TABLE requests; --", "%s ? {x}", "a\nb"):
            created = self.run_as("carga", "request.create", {**self.request_payload(), "notes": text})
            self.assertEqual(self.find("requests", created["id"])["notes"], text)
        for bad in ("LISTA 7", "LISTA-７", "a/../b?", "x\n", "x\0", "<b>"):
            self.refused("INVALID_DATA", "carga", "request.create", **self.request_payload(ref=bad))

    def test_errors_have_the_documented_shape(self):
        client = self.client("carga")
        for label, response in (("bad operation", self.post_raw(client, "/api/commands", "{}")), ("not JSON", self.post_raw(client, "/api/sync", "{")),
                                ("bad login", client.post("/api/login", json={"username": "x"})), ("bad query", client.post("/api/import/lots?commit=quizas", content="x"))):
            with self.subTest(label):
                self.assert_4xx(response, label)
                self.assertEqual(set(response.json()), {"code", "message"}, response.text[:200])


# CSV

class Csv(Case):
    LOTS = ",".join(csv_io.COLUMNS["lots"])
    REQUESTS = ",".join(csv_io.COLUMNS["requests"])

    def send(self, kind: str, text: str, commit: bool = True) -> Any:
        client = self.client("deposito" if kind == "lots" else "carga")
        return client.post(f"/api/import/{kind}", params={"commit": commit}, content=text.encode())

    def test_quotes_marks_and_columns(self):
        row = 'ARROZ,DEP-DEMO-1,ORG-DEMO,"12,5",kg,,REM-200'
        self.assertEqual(self.send("lots", f"\ufeff{self.LOTS}\r\n{row}\r\n").json()["imported"], 1)
        for text in (self.LOTS, "", "\ufeff", f"{self.LOTS},extra\n{row},1", self.LOTS.replace(",unit", "") + "\nx", "item_id\nx"):
            self.assertEqual(self.send("lots", text).status_code, 409, text[:40])
        many = self.LOTS + "\n" + "\n".join(f"ARROZ,DEP-DEMO-1,ORG-DEMO,1,kg,,REM-X{n}" for n in range(2001))
        self.assertEqual(self.send("lots", many).json()["code"], "WRONG_SIZE")
        for bad in (row + ",mas", "ARROZ,DEP-DEMO-1", 'ARROZ,"DEP-DEMO-1,ORG-DEMO,1,kg,,REM-1', "ARROZ,DEP-DEMO-1,ORG-DEMO,=1+1,kg,,REM-1",
                    "ARROZ,DEP-DEMO-1,ORG-DEMO,1e3,kg,,REM-1", "ARROZ,DEP-DEMO-1,ORG-DEMO,1,kg,30/02/2027,REM-1", "=cmd,DEP-DEMO-1,ORG-DEMO,1,kg,,REM-1"):
            answer = self.send("lots", f"{self.LOTS}\n{bad}\n")
            self.assertEqual((answer.status_code, answer.json()["ready"], answer.json()["imported"]), (200, False, 0), bad)

    def test_unreadable_files_are_refused(self):
        row = "ARROZ,DEP-DEMO-1,ORG-DEMO,1,kg,,REM-1"
        for label, text in (("old Mac line ends", f"{self.LOTS}\r{row}\r"), ("a huge cell", f"{self.LOTS}\nARROZ,{'x' * 140_000},ORG-DEMO,1,kg,,R"),
                            ("stray return", f"{self.LOTS}\nARR\rOZ,DEP-DEMO-1,ORG-DEMO,1,kg,,REM-1\n")):
            with self.subTest(label):
                self.assertLess(self.send("lots", text).status_code, 500)

    def test_one_bad_row_imports_nothing(self):
        before = self.everything_stored()
        good = "SITIO-A,ARROZ,5,bolsa,HIGH,LIST,LISTA-7,,"
        answer = self.send("requests", f"{self.REQUESTS}\n{good}\n{good.replace('ARROZ', 'NADA')}\n").json()
        self.assertEqual((answer["imported"], [e["row"] for e in answer["errors"]]), (0, [3]))
        self.assertEqual(self.view()["requests"], [])
        self.assertEqual(self.everything_stored().count("request.create"), before.count("request.create"))

    def test_row_numbers_match_the_file(self):
        answer = self.send("lots", f"{self.LOTS}\nARROZ,DEP-DEMO-1,ORG-DEMO,1,kg,,REM-1\n\n\nARROZ,DEP-DEMO-1,ORG-DEMO,mal,kg,,REM-2\n").json()
        self.assertEqual([e["row"] for e in answer["errors"]], [5], "the person looks for this row in the spreadsheet")

    def test_export_cells_cannot_be_formulas(self):
        self.run_as("carga", "request.create", self.request_payload())
        request = self.view()["requests"][0]["id"]
        self.run_as("verifica", "request.reject", id=request, reason="=HYPERLINK(1)")
        with zipfile.ZipFile(io.BytesIO(report.export_zip(self.service, actor("demo-audita")))) as archive:
            self.assertIn("'=HYPERLINK(1)", archive.read("requests.csv").decode())


# Personal data

class PersonalData(Case):
    MARK = "4.123.456"

    def test_no_route_stores_or_repeats_it(self):
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        confirmation = self.run_as("campo", "delivery.report", self.delivery(dispatch, allocation, 800))["id"]
        request, mark = self.new_request(item="ARROZ", unit="bolsa", ref="LISTA-3"), self.MARK
        good = self.request_payload()
        attempts = [
            ("carga", "request.create", {**good, "notes": mark}), ("carga", "request.create", {**good, "source_reference": mark}),
            ("carga", "request.create", {**good, "nombre": mark}), ("carga", "request.create", {**good, "channel": mark}),
            ("carga", "request.create", {**good, "needed_by": mark}), ("verifica", "request.reject", {"id": request, "reason": mark}),
            ("verifica", "site.check", {"shelter_id": "SITIO-A", "location": {"description": mark}, "status": "OPEN", "source": "x"}),
            ("verifica", "site.check", {"shelter_id": "SITIO-A", "location": {"description": "x"}, "status": "OPEN", "source": mark}),
            ("verifica", "site.set_authorization", {"shelter_id": "SITIO-A", "status": "ENABLED", "source": mark}),
            ("verifica", "route.report", {"route": mark, "status": "PASSABLE", "source": "x"}),
            ("verifica", "route.report", {"route": "DEMO-R1", "status": "PASSABLE", "source": "x", "notes": mark}),
            ("deposito", "lot.adjust", {"lot_id": self.lots["rice"], "counted_base": 5, "reason": mark}),
            ("campo", "delivery.add_evidence", {"confirmation_id": confirmation, "kind": "DOCUMENT", "reference": "x", "description": mark}),
            ("campo", "delivery.report", {**self.delivery(dispatch, allocation, 1), "receiver_ref": mark}),
            ("verifica", "delivery.verify", {"confirmation_id": confirmation, "note": mark, "lines": [{"allocation_id": allocation, "received": 1}]}),
            ("coordina", "dispatch.record_cost", {"dispatch_id": dispatch, "amount_pyg": 5, "document": mark}),
            ("admin", "organization.create", {"id": "ORG-X", "name": mark}),
        ]
        clients: Dict[str, TestClient] = {}
        for who, command, payload in attempts:
            client = clients.setdefault(who, self.client(who))
            answer = client.post("/api/commands", json={"op_id": str(uuid.uuid4()), "command": command, "payload": payload})
            self.assertEqual(answer.status_code, 422, (command, answer.text))
            self.assertNotIn(mark, answer.text, command)
        row = f"SITIO-A,ARROZ,5,bolsa,HIGH,LIST,LISTA-7,,{mark}"
        self.assertNotIn(mark, clients["carga"].post("/api/import/requests?commit=true", content=f"{Csv.REQUESTS}\n{row}").text)
        self.assertFalse(mark in self.everything_stored(), "personal data reached the database")
        with zipfile.ZipFile(io.BytesIO(report.export_zip(self.service, actor("demo-audita")))) as archive:
            self.assertFalse([n for n in archive.namelist() if mark.encode() in archive.read(n)])

    def test_the_name_of_an_unknown_command_is_not_kept(self):
        """The audit log can never be cleaned, so nothing the caller invents may enter it."""
        self.client("carga").post("/api/commands", json={"op_id": "b" * 16, "command": f"cedula {self.MARK}", "payload": {}})
        self.assertFalse(self.MARK in self.everything_stored(), "text from the caller is in the audit log")

    def test_record_identifiers_are_checked_too(self):
        for command, payload in (("site.create", {"id": self.MARK, "name": "Refugio", "district": "Norte"}),
                                 ("vehicle.create", {"id": "0981123456", "label": "Camioneta", "mode": "PICKUP"})):
            with self.subTest(command):
                self.refused("INVALID_DATA", "coordina", command, **payload)

    def test_usual_ways_of_writing_a_phone_or_an_id(self):
        for text in ("0981123456", "0981 123 456", "+595 981 123456", "595981123456", "C.I. 4.123.456", "cédula 4123456", "ana@correo.com.py",
                     "Llamar al (0981) 123-456", "+595 (981) 123 456", "CI 4 123 456", "0981 12 34 56"):
            with self.subTest(text), self.assertRaises(DomainError):
                check_text(text)

    def test_normal_operational_text_is_accepted(self):
        for text in ("Remisión 001-001-0012345", "FACT-0001234", "Ruta PY02 km 45,5", "Faltan 1.500 litros y 12.000 frazadas", "Desde 25/12/2026 08:30 hasta 18:00",
                     "Coordenadas -25.263740, -57.575926", "20261225-0830", "120 familias, 540 personas", "Lote L2026-000123", "Resolución 1234/2026",
                     "Expediente 12345-2026", "Pallets de 1.200 kg"):
            with self.subTest(text):
                check_text(text)

    def test_amounts_in_guaranies_are_accepted(self):
        """Any freight cost is in the millions, so this is everyday text and not an ID number."""
        for text in ("Flete Gs. 1.500.000", "Flete de 2.350.000 guaraníes", "Pagado ₲ 1500000"):
            with self.subTest(text):
                check_text(text)

    def test_routes_do_not_travel_in_the_export(self):
        allocation = self.allocated(self.verified_request())
        self.in_transit(allocation)
        self.run_as("campo", "route.report", route="RUTA-DEMO-1", status="CLOSED", source="Policía caminera")
        with zipfile.ZipFile(io.BytesIO(report.export_zip(self.service, actor("demo-audita")))) as archive:
            self.assertFalse([n for n in archive.namelist() if b"RUTA-DEMO-1" in archive.read(n)])


# Report

class ReportFigures(Case):
    def test_metrics_against_figures_worked_out_by_hand(self):
        # A: 800 l, verified after 2 h, allocated 1 h later, delivered 700, 60 back and 40 lost.
        a = self.new_request()
        self.clock.advance(hours=2)
        self.verify(a, 800)
        self.clock.advance(hours=1)
        allocation = self.allocated(a)
        dispatch = self.in_transit(allocation)
        first = self.run_as("campo", "delivery.report", self.delivery(dispatch, allocation, 700))["id"]
        self.verify_delivery(first, allocation, 700)
        self.account(dispatch, allocation, returned=60, lost=40)
        self.run_as("coordina", "dispatch.record_cost", dispatch_id=dispatch, amount_pyg=300_000, document="FAC-1")
        # B: 100 blankets, verified after 4 h, allocated at once, delivered in full.
        b = self.new_request(item="FRAZADA", amount=100, unit="unidad", ref="LISTA-2")
        self.clock.advance(hours=4)
        self.verify(b, 100)
        self.run_as("verifica", "route.report", route="RUTA-DEMO-1", status="PASSABLE", source="Informe vial ficticio")
        blankets = self.allocated(b, lot="blankets", amount=100, unit="unidad")
        second = self.in_transit(blankets)
        done = self.run_as("campo", "delivery.report", self.delivery(second, blankets, 100))["id"]
        self.verify_delivery(done, blankets, 100)
        self.run_as("coordina", "dispatch.record_cost", dispatch_id=second, amount_pyg=100_001, document="FAC-2")
        # C: 5 kits, failed on the way, nothing accounted for. One proposal too many.
        c = self.verified_request(5, item="KIT-HIGIENE", amount=5, unit="unidad", ref="LISTA-3")
        kits = self.allocated(c, lot="hygiene", amount=5, unit="unidad")
        self.refused("DUPLICATE_ALLOCATION", "coordina", "allocation.propose", request_id=c, line_id="L1", lot_id=self.lots["hygiene"], amount=1, unit="unidad")
        third = self.in_transit(kits)
        self.run_as("campo", "dispatch.fail", id=third, reason="Puente cortado")
        # D: never verified. All four are HIGH, overdue after 24 h. A and C are still open, B is fulfilled.
        self.new_request(item="ARROZ", amount=1, unit="kg", ref="LISTA-4")
        self.clock.advance(hours=24)
        built = report.build(self.service, actor("demo-audita"))
        metrics = built["metrics"]
        self.assertEqual(metrics["request_to_verification"], {"median_hours": 2.0, "count": 3})  # 2, 4 and 0
        self.assertEqual(metrics["verification_to_allocation"], {"median_hours": 0.0, "count": 3})  # 1, 0 and 0
        self.assertEqual(metrics["fulfillment_rate"], {"rate": 0.3333, "part": 1, "whole": 3})
        self.assertEqual(metrics["delivery_confirmation_rate"], {"rate": 0.6667, "part": 2, "whole": 3})
        self.assertEqual(metrics["goods_lost_lines"], 1)
        self.assertEqual([(g["allocation_id"], g["amount"]) for g in metrics["goods_unaccounted"]], [(kits, "5")])
        self.assertEqual(metrics["duplicate_allocations"], {"stored": 0, "attempts_refused": 1, "proposals_accepted": 3})
        self.assertEqual(metrics["overdue_requests"], 1, "A and C and D: only A has passed 24 h")
        self.clock.advance(seconds=1)
        self.assertEqual(report.build(self.service, actor("demo-audita"))["metrics"]["overdue_requests"], 3)
        self.assertEqual(metrics["cost_per_verified_delivery"], {"average_pyg": 200_000, "deliveries_with_documented_cost": 2, "verified_deliveries": 2})
        self.assertEqual(built["open_exceptions"], {"DISPATCH_FAILED": 1, "DUPLICATE_ALLOCATION": 1})

    def test_pilot_figures_against_figures_worked_out_by_hand(self):
        request = self.new_request()  # online, so not a device entry
        change = {"request_id": request, "lines": [{"item_id": "AGUA-BIDON", "amount": 50, "unit": "bidon"}], "urgency": "HIGH"}
        first, second = self.operation("request.update", change, "carga"), self.operation("request.update", {**change, "urgency": "NORMAL"}, "verifica", "tel-2")
        create = self.operation("request.create", self.request_payload(ref="LISTA-2", item="ARROZ", unit="bolsa"), "carga")
        self.sync("carga", first, create)
        self.sync("carga", first, create)  # sent twice, counted once
        self.sync("verifica", second)
        self.sync("campo", {**self.operation("request.update", change, "campo", "tel-3"), "base_version": 1})
        pilot = report.build(self.service, actor("demo-audita"))["pilot"]
        self.assertEqual(pilot["device_entries"], {"received": 4, "applied": 2, "conflict": 1, "rejected": 1})
        self.assertEqual(pilot["conflicts_resolved"], {"rate": 0.0, "part": 0, "whole": 1})
        self.assertEqual((pilot["request_to_departure"]["count"], pilot["request_to_verified_delivery"]["count"]), (0, 0))
        conflict = self.view()["conflicts"][0]["id"]
        self.run_as("coordina", "conflict.resolve", conflict_id=conflict, choice="KEEP_SERVER", reason="Se contó de nuevo")
        self.clock.advance(hours=1)
        self.verify(request, 1000)
        proposal = self.propose(request)
        self.refused("NOT_AUTHORIZED", "coordina", "allocation.authorize", allocation_id=proposal)
        self.run_as("autoriza", "allocation.authorize", allocation_id=proposal)
        self.clock.advance(hours=1)
        dispatch = self.in_transit(proposal)
        self.clock.advance(hours=3)
        done = self.run_as("campo", "delivery.report", self.delivery(dispatch, proposal, 800, evidence=False))["id"]
        self.assertEqual(report.build(self.service, actor("demo-audita"))["pilot"]["delivery_reports_with_evidence"]["part"], 0)
        self.run_as("campo", "delivery.add_evidence", confirmation_id=done, kind="SIGNED_RECEIPT", reference="REC-1")
        self.verify_delivery(done, proposal, 800)
        pilot = report.build(self.service, actor("demo-audita"))["pilot"]
        self.assertEqual(pilot["request_to_departure"], {"median_hours": 2.0, "count": 1})
        self.assertEqual(pilot["request_to_verified_delivery"], {"median_hours": 5.0, "count": 1})
        self.assertEqual(pilot["conflicts_resolved"], {"rate": 1.0, "part": 1, "whole": 1})
        self.assertEqual(pilot["delivery_reports_with_evidence"], {"rate": 1.0, "part": 1, "whole": 1})
        self.assertEqual(pilot["refused_for_who_asked"], 2)


# Reliability

class Reliability(Case):
    def server(self) -> ServerProcess:
        server = ServerProcess(self.db.url)
        self.addCleanup(server.kill)
        return server.start()

    def login(self, server: ServerProcess, who: str) -> httpx.Client:
        client = httpx.Client(base_url=server.url, headers=HEADERS, timeout=60)
        self.addCleanup(client.close)
        self.assertEqual(client.post("/api/login", json={"username": f"demo-{who}", "password": PASSWORD}).status_code, 200)
        return client

    def test_killed_server_loses_nothing_it_confirmed(self):
        sent: List[Dict[str, Any]] = []
        confirmed: List[str] = []
        server = self.server()
        for round_number in range(3):
            clients = [self.login(server, "carga") for _ in range(3)]

            def write(client: httpx.Client, index: int) -> None:
                for number in range(10_000):
                    op = self.operation("request.create", self.request_payload(ref=f"L-{round_number}-{index}-{number}"), who="carga")
                    sent.append(op)
                    try:
                        answer = client.post("/api/sync", json={"operations": [op]}).json()["results"][0]
                    except (httpx.HTTPError, ValueError):
                        return
                    if answer["outcome"] == "APPLIED":
                        confirmed.append(answer["id"])
            threads = [threading.Thread(target=write, args=pair) for pair in ((c, i) for i, c in enumerate(clients))]
            [t.start() for t in threads]
            time.sleep(0.6 + round_number * 0.13)
            server.kill()
            [t.join() for t in threads]
            with self.db.reading() as tx:
                self.assertTrue(audit.verify(tx)["valid"])
            server.start()
        self.assertGreater(len(confirmed), 5)
        stored = {r["id"] for r in self.view()["requests"]}
        self.assertLessEqual(set(confirmed), stored)
        for start in range(0, len(sent), 100):
            answers = self.sync("carga", *sent[start:start + 100])
            self.assertEqual({a["outcome"] for a in answers}, {"APPLIED"})
        self.assertEqual(len(self.view()["requests"]), len(sent), "each entry is stored exactly once")

    @unittest.skipIf(POSTGRES, "PostgreSQL uses pg_dump")
    def test_backup_during_writes_is_complete_and_valid(self):
        stop, written = threading.Event(), [self.new_request()]

        def write() -> None:
            while not stop.is_set():
                written.append(self.new_request(ref=f"L-{len(written)}"))
        thread = threading.Thread(target=write)
        thread.start()
        try:
            for number in range(3):
                before = list(written)
                manifest = backup.back_up(self.db, f"{self.folder.name}/copias", self.clock() + timedelta(seconds=number))
                self.assertTrue(manifest["audit"]["valid"])
                with Database(f"{self.folder.name}/copias/{manifest['file']}").reading() as tx:
                    self.assertLessEqual(set(before), {row[0] for row in tx.all("SELECT id FROM requests")})
        finally:
            stop.set()
            thread.join()

    def test_a_large_import_does_not_stop_everyone_else(self):
        """600 rows, less than a third of the limit. The server must keep answering while it works."""
        server = self.server()
        client, other = self.login(server, "carga"), self.login(server, "campo")
        text = Csv.REQUESTS + "\n" + "\n".join(f"SITIO-A,ARROZ,{n + 1},kg,HIGH,LIST,L-{n},," for n in range(600))
        finished: List[Any] = []
        thread = threading.Thread(target=lambda: finished.append(client.post("/api/import/requests", content=text)))
        thread.start()
        time.sleep(0.3)
        slowest = 0.0
        while thread.is_alive():
            began = time.monotonic()
            self.assertEqual(other.get("/api/health").status_code, 200)
            slowest = max(slowest, time.monotonic() - began)
            time.sleep(0.05)
        self.assertEqual(finished[0].json()["errors"], [])
        self.assertLess(slowest, 2, "seconds without any answer")


if __name__ == "__main__":
    unittest.main()

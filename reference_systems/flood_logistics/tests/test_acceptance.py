"""The acceptance criterion in the brief, then the twelve synthetic scenarios."""

import io
import json
import unittest
import zipfile
from decimal import Decimal

from flood_logistics.application import report
from flood_logistics.synthetic import actor
from tests.support import WorkflowCase


class CompleteWorkflow(WorkflowCase):
    def test_operator_completes_request_to_report(self):
        request = self.new_request()                                             # 1. register and verify
        self.clock.advance(hours=1)
        self.verify(request)
        self.assertEqual(self.free("water"), 2000)                               # 2. check stock
        self.clock.advance(hours=1)
        allocation = self.allocated(request)                                     # 3. allocate with authorization
        self.assertEqual(self.free("water"), 1200)
        dispatch = self.in_transit(allocation)                                   # 4. vehicle and dispatch
        confirmation = self.run_as("campo", "delivery.report", self.delivery(dispatch, allocation, 780))["id"]  # 5.
        self.assertEqual(self.find("requests", request)["progress"]["L1"]["delivered"], "0", "reported is not verified")
        self.verify_delivery(confirmation, allocation, 780)
        self.assertEqual(self.find("requests", request)["progress"]["L1"]["undelivered"], "20")  # 6. shortage
        self.assertEqual(self.open_kinds(), ["PARTIAL_DELIVERY"])

        result = report.build(self.service, actor("demo-coordina"))              # 7. auditable report
        self.assertTrue(result["audit"]["valid"])
        self.assertTrue(result["synthetic_only"])
        metrics = result["metrics"]
        self.assertEqual(metrics["request_to_verification"], {"median_hours": 1.0, "count": 1})
        self.assertEqual(metrics["verification_to_allocation"], {"median_hours": 1.0, "count": 1})
        self.assertEqual(metrics["delivery_confirmation_rate"], {"rate": 1.0, "part": 1, "whole": 1})
        self.assertEqual(metrics["fulfillment_rate"], {"rate": 0.0, "part": 0, "whole": 1})
        self.assertEqual(metrics["goods_unaccounted"][0]["amount"], "20")
        self.assertIsNone(metrics["cost_per_verified_delivery"]["average_pyg"], "no cost is invented")

        with zipfile.ZipFile(io.BytesIO(report.export_zip(self.service, actor("demo-audita")))) as archive:
            entries = [json.loads(x) for x in archive.read("audit_log.jsonl").decode().splitlines()]
            self.assertIn(request, archive.read("requests.csv").decode())
            self.assertNotIn("RUTA-DEMO-1", archive.read("dispatches.csv").decode(), "routes stay out of the export")
        changes = [e for e in entries if e["command"] in ("allocation.authorize", "dispatch.authorize")]
        self.assertTrue(changes and all(e["actor"] == "demo-autoriza" for e in changes))

    def test_full_delivery_closes_the_request(self):
        request = self.verified_request()
        allocation = self.allocated(request)
        dispatch = self.in_transit(allocation)
        confirmation = self.run_as("campo", "delivery.report", self.delivery(dispatch, allocation, 800))["id"]
        self.verify_delivery(confirmation, allocation, 800)
        self.assertEqual(self.find("requests", request)["state"], "FULFILLED")
        self.assertEqual(self.find("dispatches", dispatch)["state"], "DELIVERED")
        self.assertEqual(self.find("vehicles", "CAMION-1")["state"], "AVAILABLE")
        self.assertEqual(self.open_kinds(), [])


class Scenarios(WorkflowCase):
    def test_01_duplicate_request(self):
        first = self.new_request()
        second = self.new_request(ref="LISTA-02")
        self.assertEqual(self.open_kinds(), ["POSSIBLE_DUPLICATE"])
        self.refused("DUPLICATE_UNDECIDED", "verifica", "request.verify", request_id=second, source_checked=True, location_checked=True,
                     quantity_checked=True, urgency_checked=True, method="x", lines=[{"line_id": "L1", "verified_base": 800}])
        self.run_as("verifica", "request.decide_duplicate", request_id=second, is_duplicate=True, reason="Mismo pedido, otra lista")
        self.assertEqual(self.find("requests", second)["duplicate_of"], first)
        self.assertEqual(self.open_kinds(), [])

    def test_02_conflicting_quantities(self):
        self.new_request(amount=40)
        second = self.new_request(amount=60, ref="LISTA-02")
        self.assertEqual(self.open_kinds(), ["CONFLICTING_QUANTITY"])
        self.run_as("verifica", "request.decide_duplicate", request_id=second, is_duplicate=False, reason="Llegaron más familias")
        self.verify(second, 1000)
        line = self.find("requests", second)["lines"][0]
        self.assertEqual((line["base_amount"], line["verified_base"]), ("1200", "1000"), "both figures are kept")

    def test_03_insufficient_stock(self):
        request = self.verified_request(base=4000, amount=200)
        self.refused("INSUFFICIENT_STOCK", "coordina", "allocation.propose", request_id=request, line_id="L1",
                     lot_id=self.lots["water"], amount=150, unit="bidon")
        self.assertEqual(self.open_kinds(), ["INSUFFICIENT_STOCK"])
        self.allocated(request, amount=100)
        self.assertEqual(self.find("requests", request)["progress"]["L1"]["uncovered"], "2000")

    def test_04_expired_or_unavailable_stock(self):
        request = self.verified_request(base=50, item="ARROZ", amount=10, unit="bolsa")
        self.refused("LOT_UNUSABLE", "coordina", "allocation.propose", request_id=request, line_id="L1",
                     lot_id=self.lots["rice_expired"], amount=10, unit="bolsa")
        allocation = self.propose(request, "rice", 10, "bolsa")
        self.run_as("deposito", "lot.set_status", id=self.lots["rice"], state="QUARANTINED", reason="Bolsas mojadas")
        self.refused("LOT_UNUSABLE", "autoriza", "allocation.authorize", allocation_id=allocation)
        self.assertEqual(self.free("rice"), 0)

    def test_05_duplicate_allocation(self):
        request = self.verified_request()
        self.allocated(request)
        self.refused("DUPLICATE_ALLOCATION", "coordina", "allocation.propose", request_id=request, line_id="L1",
                     lot_id=self.lots["water"], amount=1, unit="bidon")
        metric = report.build(self.service, actor("demo-coordina"))["metrics"]["duplicate_allocations"]
        self.assertEqual(metric, {"stored": 0, "attempts_refused": 1, "proposals_accepted": 1})

    def test_06_vehicle_unavailable(self):
        first = self.allocated(self.verified_request())
        second = self.allocated(self.verified_request(base=10, item="FRAZADA", amount=1, unit="caja"), lot="blankets", amount=1, unit="caja")
        dispatch = self.planned(first)
        self.refused("VEHICLE_UNAVAILABLE", "coordina", "dispatch.plan", shelter_id="SITIO-A", allocation_ids=[second],
                     vehicle_id="CAMION-1", operator="demo-campo", route="RUTA-DEMO-1")
        self.run_as("deposito", "vehicle.set_status", id="CAMION-1", state="OUT_OF_SERVICE", reason="Motor")
        self.refused("VEHICLE_UNAVAILABLE", "autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="Informe")
        self.run_as("coordina", "dispatch.cancel", id=dispatch, reason="Sin camión")
        self.run_as("coordina", "dispatch.plan", shelter_id="SITIO-A", allocation_ids=[first, second], vehicle_id="LANCHA-1",
                    operator="demo-campo", route="RUTA-DEMO-1")

    def test_07_failed_dispatch(self):
        request = self.verified_request()
        allocation = self.allocated(request)
        dispatch = self.in_transit(allocation)
        self.run_as("campo", "dispatch.fail", id=dispatch, reason="Camino cortado")
        self.assertEqual(self.free("water"), 1200, "goods are not back until someone counts them")
        self.assertEqual(self.find("requests", request)["progress"]["L1"]["uncovered"], "800", "the need is open again")
        self.refused("MORE_THAN_MISSING", "deposito", "goods.account", dispatch_id=dispatch, reason="Conteo",
                     lines=[{"allocation_id": allocation, "returned": 801}])
        self.run_as("deposito", "goods.account", dispatch_id=dispatch, reason="Conteo al volver",
                    lines=[{"allocation_id": allocation, "returned": 780, "lost": 20}])
        self.assertEqual(self.free("water"), 1980)
        self.assertEqual(self.open_kinds(), [])

    def test_08_partial_delivery(self):
        request = self.verified_request()
        allocation = self.allocated(request)
        dispatch = self.in_transit(allocation)
        confirmation = self.run_as("campo", "delivery.report", self.delivery(dispatch, allocation, 600))["id"]
        self.verify_delivery(confirmation, allocation, 600)
        self.assertEqual(self.find("requests", request)["state"], "VERIFIED", "the request stays open")
        self.run_as("deposito", "goods.account", dispatch_id=dispatch, reason="Volvió en el camión",
                    lines=[{"allocation_id": allocation, "returned": 200}])
        self.run_as("coordina", "request.close_unmet", id=request, reason="Cubierto por otra organización")
        self.assertEqual(self.open_kinds(), ["UNMET_NEED"])

    def test_09_missing_delivery_evidence(self):
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        confirmation = self.run_as("campo", "delivery.report", self.delivery(dispatch, allocation, 800, evidence=False))["id"]
        self.assertEqual(self.open_kinds(), ["MISSING_EVIDENCE"])
        self.refused("MISSING_EVIDENCE", "verifica", "delivery.verify", confirmation_id=confirmation,
                     lines=[{"allocation_id": allocation, "received": 800}])
        exception = next(e for e in self.view()["exceptions"] if e["state"] == "OPEN")
        self.refused("RESOLVE_AT_SOURCE", "coordina", "exception.resolve", id=exception["id"], reason="Listo")
        self.run_as("campo", "delivery.add_evidence", confirmation_id=confirmation, kind="SIGNED_RECEIPT", reference="REC-9")
        self.verify_delivery(confirmation, allocation, 800)

    def test_10_conflicting_route_reports(self):
        allocation = self.allocated(self.verified_request())
        dispatch = self.planned(allocation)
        self.run_as("campo", "route.report", route="RUTA-DEMO-1", status="CLOSED", source="Chofer ficticio")
        self.assertEqual(self.open_kinds(), ["CONFLICTING_ROUTE"])
        self.refused("ROUTE_UNCERTAIN", "autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="Parece bien")
        self.run_as("autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="Confirmado por radio", accept_uncertain_route=True)
        decision = self.find("dispatches", dispatch)["route_decision"]
        self.assertEqual((decision["assessment"], decision["decided_by"]), ("CONFLICTING", "demo-autoriza"))
        self.clock.advance(minutes=5)
        self.run_as("verifica", "route.report", route="RUTA-DEMO-1", status="CLOSED", source="Informe vial ficticio")
        self.refused("ROUTE_CHANGED", "campo", "dispatch.depart", dispatch_id=dispatch)
        self.refused("ROUTE_CLOSED", "autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="x", accept_uncertain_route=True)

    def test_11_unauthorized_allocation(self):
        allocation = self.propose(self.verified_request())
        for who in ("coordina", "deposito", "campo", "carga", "verifica", "audita", "admin"):
            self.refused("NOT_AUTHORIZED", who, "allocation.authorize", allocation_id=allocation)
        self.assertEqual(self.free("water"), 2000)
        with self.db.reading() as tx:
            logged = tx.one("SELECT COUNT(*) FROM audit_log WHERE command = 'allocation.authorize' AND outcome = 'REFUSED'")[0]
        self.assertEqual(logged, 7)

    def test_12_network_failure_and_recovery(self):
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        operation = self.operation("delivery.report", self.delivery(dispatch, allocation, 800), base_version=3)
        self.clock.advance(hours=60)                         # no signal for sixty hours
        self.assertEqual(self.sync("campo", operation)[0]["outcome"], "APPLIED")
        again = self.sync("campo", operation)[0]              # the reply was lost, so the device sends it again
        self.assertTrue(again["repeated"])
        confirmations = self.view()["confirmations"]
        self.assertEqual(len(confirmations), 1)
        self.assertEqual(confirmations[0]["captured_at"][:10], "2026-12-25", "keeps when it happened, not when it arrived")


class ApprovedFieldFindings(WorkflowCase):
    def test_sen_rule_covers_only_sen_shelter_materials(self):
        sheets = self.verified_request(base=20, item="CHAPA", amount=20, unit="unidad", site="SITIO-B")
        self.refused("SITE_NOT_ENABLED", "coordina", "allocation.propose", request_id=sheets, line_id="L1",
                     lot_id=self.lots["sheets_sen"], amount=20, unit="unidad")
        self.assertEqual(self.open_kinds(), ["SITE_NOT_ENABLED"])
        self.propose(sheets, "sheets", 20, "unidad")          # same item from another supplier
        water = self.verified_request(site="SITIO-B")
        self.propose(water)                                   # other aid to the same site
        self.run_as("verifica", "site.set_authorization", shelter_id="SITIO-B", status="ENABLED", source="Resolución 03")
        self.assertEqual(self.open_kinds(), [])
        site = self.find("sites", "SITIO-B")
        self.assertEqual([a["status"] for a in site["authorizations"]], ["NOT_ENABLED", "ENABLED"])
        self.assertTrue(all(a["source"] and a["verified_at"] and a["verified_by"] for a in site["authorizations"]))

    def test_relocated_site_needs_a_fresh_check_and_new_authorization(self):
        dispatch = self.planned(self.allocated(self.verified_request()))
        self.clock.advance(hours=13)
        self.run_as("verifica", "route.report", route="RUTA-DEMO-1", status="PASSABLE", source="Informe vial ficticio")
        self.refused("SITE_CHECK_STALE", "autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="Informe")

        def check(place: str, status: str = "OPEN") -> None:
            self.run_as("campo", "site.check", shelter_id="SITIO-A", location={"description": place}, status=status, source="Visita")
        check("Predio ficticio uno")
        self.run_as("autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="Informe")
        self.clock.advance(minutes=30)
        check("Predio ficticio dos, en terreno alto")
        self.refused("SITE_MOVED", "campo", "dispatch.depart", dispatch_id=dispatch)
        check("Predio ficticio dos, en terreno alto", "EVACUATED")
        self.refused("SITE_NOT_OPERATING", "campo", "dispatch.depart", dispatch_id=dispatch)
        self.clock.advance(minutes=1)
        check("Predio ficticio dos, en terreno alto")
        self.run_as("autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="Informe")
        self.run_as("campo", "dispatch.depart", dispatch_id=dispatch)
        self.assertEqual(len(self.find("sites", "SITIO-A")["checks"]), 5, "every earlier location is kept")

    def test_quantities_are_explicit(self):
        base = self.request_payload()
        for unit, code in (("kit", "INVALID_DATA"), ("caja", "UNDEFINED_PACK"), ("kg", "INCOMPATIBLE_UNIT")):
            self.refused(code, "carga", "request.create", **{**base, "lines": [{"item_id": "AGUA-BIDON", "amount": 1, "unit": unit}]})
        for missing in ("item_id", "amount", "unit"):
            line = {k: v for k, v in base["lines"][0].items() if k != missing}
            self.refused("INVALID_DATA", "carga", "request.create", **{**base, "lines": [line]})
        self.refused("INVALID_QUANTITY", "carga", "request.create", **self.request_payload("FRAZADA", 1.5, "unidad"))
        self.refused("INVALID_DATA", "admin", "item.create", id="KIT-X", name="Kit familiar", category="FOOD", base_unit="unidad")
        request = self.run_as("carga", "request.create", self.request_payload(amount="1500", unit="ml"))["id"]
        self.assertEqual(self.find("requests", request)["lines"][0]["base_amount"], "1.5")

    def test_personal_data_is_refused_and_not_logged(self):
        for text in ("Llamar al 0981 123 456", "CI 1234567", "C.I. 4.567.890", "ana@example.org", "+595 981 123456"):
            self.refused("INVALID_DATA", "carga", "request.create", **{**self.request_payload(), "notes": text})
        self.refused("INVALID_DATA", "carga", "request.create", **{**self.request_payload(), "recipient_name": "x"})
        with self.db.reading() as tx:
            log = " ".join(row[0] for row in tx.all("SELECT details FROM audit_log"))
        for secret in ("123 456", "1234567", "4.567.890", "example.org"):
            self.assertNotIn(secret, log)
        self.run_as("carga", "request.create", {**self.request_payload(), "notes": "Remito 001-001-0001234, 250 familias"})


if __name__ == "__main__":
    unittest.main()

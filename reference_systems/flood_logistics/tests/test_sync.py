"""Server side of offline work. The browser tests in test_offline_browser.py cover the device side."""

import json
import unittest

from flood_logistics.application import queries
from flood_logistics.domain.errors import DomainError
from flood_logistics.synthetic import actor
from tests.support import WorkflowCase


class Sync(WorkflowCase):
    def edit(self, request: str, version: int, amount: int, device: str, who: str = "carga") -> dict:
        return self.operation("request.update", {
            "request_id": request, "lines": [{"item_id": "AGUA-BIDON", "amount": amount, "unit": "bidon"}],
            "urgency": "HIGH", "notes": ""}, who=who, device=device, base_version=version)

    def test_two_devices_edit_one_request(self):
        request = self.new_request()
        first, second = self.edit(request, 1, 50, "tel-1"), self.edit(request, 1, 70, "tel-2", who="verifica")
        self.assertEqual(self.sync("carga", first)[0]["outcome"], "APPLIED")
        answer = self.sync("verifica", second)[0]
        self.assertEqual(answer["outcome"], "CONFLICT")
        self.assertEqual(self.find("requests", request)["lines"][0]["amount"], "50", "nothing is overwritten")
        conflict = self.view()["conflicts"][0]
        self.assertEqual((conflict["server_copy"]["lines"][0]["amount"], conflict["device_copy"]["lines"][0]["amount"]), ("50", "70"))
        self.assertEqual(self.sync("verifica", second)[0]["conflict_id"], answer["conflict_id"], "resending opens no second conflict")
        self.refused("OPEN_CONFLICT", "verifica", "request.verify", request_id=request, source_checked=True, location_checked=True,
                     quantity_checked=True, urgency_checked=True, method="x", lines=[{"line_id": "L1", "verified_base": 1}])
        self.run_as("coordina", "conflict.resolve", conflict_id=conflict["id"], choice="APPLY_DEVICE", reason="Conteo más reciente")
        self.assertEqual(self.find("requests", request)["lines"][0]["amount"], "70")
        self.assertEqual(self.open_kinds(), [])

    def test_same_edit_on_two_devices_is_not_a_conflict(self):
        request = self.new_request()
        self.sync("carga", self.edit(request, 1, 50, "tel-1"))
        self.assertEqual(self.sync("carga", self.edit(request, 1, 50, "tel-2"))[0]["outcome"], "APPLIED")
        self.assertEqual(self.view()["conflicts"], [])

    def test_edit_that_arrives_after_verification_is_a_conflict(self):
        request = self.verified_request()
        self.assertEqual(self.sync("carga", self.edit(request, 1, 90, "tel-1"))[0]["outcome"], "CONFLICT")
        conflict = self.view()["conflicts"][0]["id"]
        self.refused("ALREADY_VERIFIED", "coordina", "conflict.resolve", conflict_id=conflict, choice="APPLY_DEVICE", reason="x")
        self.run_as("coordina", "conflict.resolve", conflict_id=conflict, choice="KEEP_SERVER", reason="Ya verificado")

    def test_two_different_delivery_reports(self):
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        one = self.sync("campo", self.operation("delivery.report", self.delivery(dispatch, allocation, 800)))[0]
        two = self.sync("campo", self.operation("delivery.report", self.delivery(dispatch, allocation, 700), device="tel-2"))[0]
        self.assertEqual((one["outcome"], two["outcome"]), ("APPLIED", "CONFLICT"))
        self.assertEqual({c["state"] for c in self.view()["confirmations"]}, {"DISPUTED"})
        self.refused("INVALID_TRANSITION", "verifica", "delivery.verify", confirmation_id=one["id"],
                     lines=[{"allocation_id": allocation, "received": 800}])
        self.run_as("verifica", "delivery.choose", confirmation_id=two["id"], reason="Coincide con el recibo")
        self.verify_delivery(two["id"], allocation, 700)
        self.assertEqual({c["id"]: c["state"] for c in self.view()["confirmations"]}, {one["id"]: "SUPERSEDED", two["id"]: "VERIFIED"})

    def test_late_report_for_a_closed_dispatch_is_kept(self):
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        self.run_as("campo", "dispatch.fail", id=dispatch, reason="Sin contacto")
        self.assertEqual(self.sync("campo", self.operation("delivery.report", self.delivery(dispatch, allocation, 800)))[0]["outcome"], "CONFLICT")
        self.assertEqual(self.view()["conflicts"][0]["device_copy"]["lines"][0]["received"], "800")

    def test_older_site_check_does_not_replace_a_newer_one(self):
        version = self.find("sites", "SITIO-A")["version"]
        old = self.operation("site.check", {"shelter_id": "SITIO-A", "location": {"description": "Predio ficticio viejo"}, "status": "OPEN",
                                            "source": "Visita"}, base_version=version)
        self.clock.advance(hours=1)
        self.run_as("verifica", "site.check", shelter_id="SITIO-A", location={"description": "Predio ficticio nuevo"}, status="OPEN", source="Visita")
        self.assertEqual(self.sync("campo", old)[0]["outcome"], "CONFLICT")
        site = self.find("sites", "SITIO-A")
        self.assertEqual(site["current_check"]["location"]["description"], "Predio ficticio nuevo")
        self.assertEqual(len(site["checks"]), 3)
        dispatch = self.planned(self.allocated(self.verified_request()))
        self.refused("SITE_CHECK_CONFLICT", "autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="Informe")
        self.clock.advance(minutes=1)
        self.run_as("campo", "site.check", shelter_id="SITIO-A", location={"description": "Predio ficticio nuevo"}, status="OPEN", source="Visita")
        self.run_as("autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="Informe")

    def test_changes_to_a_shared_record_must_say_which_version_was_on_screen(self):
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        self.run_as("verifica", "site.check", shelter_id="SITIO-A", location={"description": "Predio ficticio nuevo"}, status="OPEN", source="Visita")
        checks = len(self.find("sites", "SITIO-A")["checks"])
        for command, payload, who in (
                ("site.check", {"shelter_id": "SITIO-A", "location": {"description": "Predio ficticio viejo"}, "status": "OPEN", "source": "Visita"}, "campo"),
                ("request.update", {"request_id": self.new_request(item="ARROZ", unit="kg", ref="LISTA-9"), "lines": [{"item_id": "ARROZ", "amount": 1, "unit": "kg"}],
                                    "urgency": "HIGH"}, "carga"),
                ("delivery.report", self.delivery(dispatch, allocation, 800), "campo")):
            with self.subTest(command=command):
                self.assertEqual(self.sync(who, self.operation(command, payload, who=who, base_version=None))[0]["code"], "BASE_VERSION_REQUIRED")
                with self.assertRaises(DomainError) as caught:  # the online door is no way around it
                    self.service.run(actor(f"demo-{who}"), command, payload)
                self.assertEqual(caught.exception.code, "BASE_VERSION_REQUIRED")
        self.assertEqual(len(self.find("sites", "SITIO-A")["checks"]), checks)
        self.assertEqual(self.view()["confirmations"], [])

    def test_delivery_report_from_an_outdated_screen_is_kept_and_its_version_recorded(self):
        """The dispatch may change for reasons that say nothing about the delivery. Only a competing report is a conflict."""
        allocation = self.allocated(self.verified_request())
        dispatch = self.in_transit(allocation)
        report = self.operation("delivery.report", self.delivery(dispatch, allocation, 800))
        self.run_as("coordina", "dispatch.record_cost", dispatch_id=dispatch, amount_pyg=150000, document="FACT-1")
        answer = self.sync("campo", report)[0]
        self.assertEqual(answer["outcome"], "APPLIED")
        entry = queries.history(self.service, actor("demo-audita"), answer["id"])[0]
        details = json.loads(entry["details"]) if isinstance(entry["details"], str) else entry["details"]
        self.assertEqual((details["base_version"], details["dispatch_version"]), (report["base_version"], report["base_version"] + 1))

    def test_one_bad_operation_does_not_block_the_queue(self):
        good = self.operation("request.create", self.request_payload(), who="carga")
        results = self.sync("carga", {"op_id": "x"}, self.operation("request.create", {"shelter_id": "NADA"}, who="carga"),
                            self.operation("allocation.propose", {}, who="carga"),
                            self.operation("request.create", self.request_payload(), who="campo"), good)
        self.assertEqual([r.get("code", r["outcome"]) for r in results],
                         ["INVALID_DATA", "INVALID_DATA", "ONLINE_ONLY", "WRONG_USER", "APPLIED"])

    def test_reused_operation_id_with_other_content_is_refused(self):
        first = self.operation("request.create", self.request_payload(), who="carga")
        self.sync("carga", first)
        self.assertEqual(self.sync("carga", {**first, "payload": self.request_payload(amount=99)})[0]["code"], "OPERATION_REUSED")

    def test_device_clock_ahead_cannot_make_a_check_look_fresh(self):
        ahead = self.operation("site.check", {"shelter_id": "SITIO-A", "location": {"description": "Predio ficticio"}, "status": "OPEN", "source": "Visita"})
        ahead["captured_at"] = "2027-06-01T00:00:00Z"
        self.sync("campo", ahead)
        self.assertEqual(self.find("sites", "SITIO-A")["current_check"]["observed_at"][:10], "2026-12-25")


if __name__ == "__main__":
    unittest.main()

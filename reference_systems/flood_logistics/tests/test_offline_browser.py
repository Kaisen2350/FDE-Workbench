"""Offline work in a real browser against a real server. Uses only the test hooks in OFFLINE_SYNC_CONTRACT.md."""

import os
import re
import tempfile
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

from flood_logistics.application import queries
from flood_logistics.application.service import Service
from flood_logistics.infrastructure import audit
from flood_logistics.infrastructure.database import Database
from flood_logistics.synthetic import actor, seed_reference
from tests.browser_support import APP, LossyLink, ServerProcess
from tests.support import PASSWORD, WorkflowCase

# FLOOD_TEST_BROWSER is the path of a Chrome or Edge program. Without it: Chrome on Linux, else the one Playwright installed.
BROWSER = os.environ.get("FLOOD_TEST_BROWSER") or ("/usr/bin/google-chrome" if Path("/usr/bin/google-chrome").exists() else None)
# FLOOD_TEST_ENGINE can be firefox or webkit (the engine of Safari), as installed by Playwright.
ENGINE = os.environ.get("FLOOD_TEST_ENGINE", "chromium")
OPTIONS: Dict[str, Any] = {"executable_path": BROWSER, "args": ["--no-sandbox"], "headless": True} if ENGINE == "chromium" else {"headless": True}
WAIT = 10_000  # milliseconds

try:
    from playwright.sync_api import TimeoutError as BrowserTimeout, expect, sync_playwright
    MISSING = ""
except ImportError:
    MISSING = "Playwright is not installed: pip install -r requirements-dev.txt"


class Device:
    """One browser profile, driven the way an operator would."""

    def __init__(self, context: Any, url: str):
        self.context, self.url = context, url
        self.page = context.pages[0] if context.pages else context.new_page()
        self.page.set_default_timeout(WAIT)
        self.page.on("dialog", lambda dialog: dialog.accept())

    def hook(self, name: str) -> Any:
        return self.page.locator(f'[data-testid="{name}"]')

    def open(self) -> "Device":
        self.page.goto(self.url)
        return self

    def log_in(self, who: str) -> "Device":
        self.hook("login-user").fill(f"demo-{who}")
        self.hook("login-password").fill(PASSWORD)
        self.hook("login-submit").click()
        expect(self.hook("login-submit")).to_be_hidden(timeout=WAIT)
        expect(self.hook("nav-queue")).to_be_visible(timeout=WAIT)
        return self

    def ready_for_offline(self) -> None:
        # Not wait_for_function: when it has to ask twice it uses eval, which the page's content policy refuses.
        for _ in range(100):
            if self.page.evaluate("() => Boolean(navigator.serviceWorker && navigator.serviceWorker.controller)"):
                return
            self.page.wait_for_timeout(100)
        raise AssertionError("the page never became ready to open without connection")

    def fill(self, form: str, **values: Any) -> None:
        for name, value in values.items():
            field = self.hook(form).locator(f'[name="{name}"]').first
            if field.evaluate("e => e.tagName") == "SELECT":
                field.select_option(str(value))
            else:
                field.fill(str(value))

    def new_request(self, amount: int, reference: str) -> None:
        self.hook("nav-new-request").click()
        self.fill("request-form", shelter_id="SITIO-A", item_id="AGUA-BIDON", unit="bidon", amount=amount, urgency="HIGH",
                  channel="LIST", source_reference=reference)
        self.hook("request-save").click()
        expect(self.hook("request-form")).to_be_hidden(timeout=WAIT)  # saving ends by opening the request

    def edit_request(self, request: str, amount: int) -> None:
        self.hook("nav-requests").click()
        self.hook(f"request-{request}").click()
        self.hook("request-edit").click()
        self.fill("request-form", amount=amount)
        self.hook("request-save").click()
        expect(self.hook("request-form")).to_be_hidden(timeout=WAIT)  # saving ends by opening the request

    def entries(self, command: str, state: str, count: int = 1) -> Any:
        """Wait until the queue screen shows this many entries in this state."""
        self.hook("nav-queue").click()
        found = self.page.locator(f'[data-testid="queue-item"][data-command="{command}"][data-state="{state}"]')
        expect(found).to_have_count(count, timeout=WAIT)
        return found

    def status(self, **values: Any) -> None:
        for name, value in values.items():
            expect(self.hook("sync-status")).to_have_attribute(f"data-{name}", str(value), timeout=WAIT)

    def send(self) -> None:
        try:
            self.hook("sync-now").click(timeout=3000)
        except BrowserTimeout:
            pass  # nothing to press when it has sent by itself

    def operations(self) -> List[Dict[str, Any]]:
        """The stored queue, as the contract defines it."""
        return self.page.evaluate("""() => new Promise((ok, fail) => {
            const open = indexedDB.open('flood'); open.onerror = () => fail(open.error);
            open.onsuccess = () => { const all = open.result.transaction('queue').objectStore('queue').getAll();
                all.onsuccess = () => { open.result.close(); ok(all.result); }; }; })""")


@unittest.skipIf(MISSING, MISSING)
class OfflineBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not (APP / "flood_logistics/web/app.js").exists():
            raise AssertionError("flood_logistics/web is not here yet: merge the interface before running these tests")
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = getattr(cls.playwright, ENGINE).launch(**OPTIONS)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.service = Service(Database(str(self.folder / "server.sqlite3")))
        self.lots = seed_reference(self.service, PASSWORD)
        self.server = ServerProcess(str(self.folder / "server.sqlite3")).start()
        self.addCleanup(self.server.kill)

    def tearDown(self) -> None:
        with self.service.db.reading() as tx:
            self.assertTrue(audit.verify(tx)["valid"])

    def device(self, who: str, url: str = "") -> Device:
        context = self.browser.new_context(viewport={"width": 1280, "height": 900})
        self.addCleanup(context.close)
        device = Device(context, url or self.server.url).open().log_in(who)
        device.ready_for_offline()
        return device

    def lossy_link(self) -> LossyLink:
        link = LossyLink(self.server)
        self.addCleanup(link.close)
        return link

    def run_as(self, who: str, command: str, **payload: Any) -> Dict[str, Any]:
        return self.service.run(actor(f"demo-{who}"), command, payload)

    def stored(self, section: str) -> List[Dict[str, Any]]:
        return queries.snapshot(self.service, actor("demo-coordina"))[section]

    def amount(self, request: str) -> Decimal:
        return next(Decimal(r["lines"][0]["amount"]) for r in self.stored("requests") if r["id"] == request)

    def end_sessions(self) -> None:
        with self.service.db.transaction() as tx:
            tx.execute("DELETE FROM sessions")

    # The three mandatory tests

    def test_a_request_is_created_and_saved_without_connection(self):
        device = self.device("carga")
        device.context.set_offline(True)
        device.status(online="false")
        device.new_request(25, "LISTA-77")
        device.status(pending=1)
        device.entries("request.create", "PENDING")
        device.page.reload()  # the page itself opens without connection, and the entry is still there
        device.entries("request.create", "PENDING")
        self.assertEqual(self.stored("requests"), [])

        device.context.set_offline(False)
        device.send()
        device.entries("request.create", "SENT")
        device.status(pending=0, online="true")
        for _ in range(3):
            device.send()
        device.page.reload()
        device.entries("request.create", "SENT")
        requests, operation = self.stored("requests"), device.operations()[0]
        self.assertEqual([(r["id"], r["source_reference"], r["lines"][0]["amount"]) for r in requests],
                         [("PED-" + operation["op_id"].replace("-", "")[:12].upper(), "LISTA-77", "25")])
        with self.service.db.reading() as tx:
            self.assertEqual(tx.one("SELECT COUNT(*) FROM audit_log WHERE command = 'request.create' AND outcome = 'APPLIED'")[0], 1)

    def test_b_delivery_confirmation_survives_a_restart_without_connection(self):
        request = self.run_as("carga", "request.create", **WorkflowCase.request_payload())["id"]
        self.run_as("verifica", "request.verify", request_id=request, source_checked=True, location_checked=True, quantity_checked=True,
                    urgency_checked=True, method="Llamada", lines=[{"line_id": "L1", "verified_base": 800}])
        allocation = self.run_as("coordina", "allocation.propose", request_id=request, line_id="L1", lot_id=self.lots["water"], amount=40, unit="bidon")["id"]
        self.run_as("autoriza", "allocation.authorize", allocation_id=allocation)
        dispatch = self.run_as("coordina", "dispatch.plan", shelter_id="SITIO-A", allocation_ids=[allocation], vehicle_id="CAMION-1",
                               operator="demo-campo", route="RUTA-DEMO-1")["id"]
        self.run_as("autoriza", "dispatch.authorize", dispatch_id=dispatch, route_basis="Informe vial")
        self.run_as("campo", "dispatch.depart", dispatch_id=dispatch)

        def start_browser() -> Any:
            context = getattr(self.playwright, ENGINE).launch_persistent_context(str(self.folder / "profile"), viewport={"width": 1280, "height": 900}, **OPTIONS)
            self.addCleanup(context.close)
            return context
        device = Device(start_browser(), self.server.url).open().log_in("campo")
        device.ready_for_offline()
        device.hook("nav-dispatches").click()
        expect(device.hook(f"dispatch-{dispatch}")).to_be_visible(timeout=WAIT)

        self.server.kill()  # no emulation: nothing answers at this address any more
        before = datetime.now(timezone.utc)
        device.hook(f"dispatch-{dispatch}").click()
        device.hook("delivery-open").click()
        device.fill("delivery-form", **{f"received-{allocation}": 790, "receiver_role": "COMMITTEE_MEMBER",
                                        "evidence_kind": "SIGNED_RECEIPT", "evidence_reference": "REC-0042"})
        # People count drums, not litres, so the form shows both.
        device.fill("delivery-form", **{f"received-{allocation}": 700})
        expect(device.hook("delivery-form")).to_contain_text(re.compile(r"Son 700\s*litros \(35\s*bidones\)\. Faltan 100\s*litros \(5\s*bidones\)"))
        device.fill("delivery-form", **{f"received-{allocation}": 790})
        device.hook("delivery-save").click()
        device.entries("delivery.report", "PENDING")
        after = datetime.now(timezone.utc)
        device.context.close()

        device = Device(start_browser(), self.server.url).open()
        device.entries("delivery.report", "PENDING")
        device.status(pending=1)
        self.assertEqual(self.stored("confirmations"), [])

        self.server.start()
        restarted = datetime.now(timezone.utc)
        device.send()
        device.entries("delivery.report", "SENT")
        device.status(pending=0)
        confirmations = self.stored("confirmations")
        self.assertEqual([(c["dispatch_id"], c["lines"][0]["received"], c["created_by"]) for c in confirmations], [(dispatch, "790", "demo-campo")])
        self.assertEqual([e["reference"] for e in self.stored("evidence")], ["REC-0042"])
        captured = datetime.fromisoformat(confirmations[0]["captured_at"].replace("Z", "+00:00"))
        self.assertTrue(before.timestamp() - 0.01 <= captured.timestamp() <= after.timestamp(), (before, captured, after))
        self.assertLess(captured, restarted)

    def test_c_two_devices_edit_one_request_and_the_conflict_is_shown(self):
        request = self.run_as("carga", "request.create", **WorkflowCase.request_payload())["id"]
        first, second = self.device("carga"), self.device("verifica")
        for device, amount in ((first, 50), (second, 70)):
            device.hook("nav-requests").click()
            expect(device.hook(f"request-{request}")).to_be_visible(timeout=WAIT)
            device.context.set_offline(True)
            device.status(online="false")
            device.edit_request(request, amount)
            device.entries("request.update", "PENDING")
        self.assertEqual(self.amount(request), 40)

        first.context.set_offline(False)
        first.send()
        first.entries("request.update", "SENT")
        second.context.set_offline(False)
        second.send()
        second.entries("request.update", "CONFLICT")
        second.status(pending=0, attention=1)
        self.assertEqual(self.amount(request), 50, "the server keeps the first value")
        conflicts = self.stored("conflicts")
        self.assertEqual([(c["server_copy"]["lines"][0]["amount"], str(c["device_copy"]["lines"][0]["amount"])) for c in conflicts], [("50", "70")])

        coordinator, conflict = self.device("coordina"), conflicts[0]["id"]
        coordinator.hook("nav-exceptions").click()
        expect(coordinator.hook(f"conflict-{conflict}")).to_be_visible(timeout=WAIT)
        if not coordinator.hook("conflict-reason").first.is_visible():
            coordinator.hook(f"conflict-{conflict}").click()
        coordinator.hook("conflict-reason").first.fill("Conteo más reciente")
        coordinator.hook("conflict-apply-device").first.click()
        expect(coordinator.hook(f"conflict-{conflict}")).to_have_count(0, timeout=WAIT)
        self.assertEqual((self.amount(request), self.stored("conflicts")), (70, []))

    # Other ways to lose or repeat work

    def test_lost_answer_does_not_create_a_duplicate(self):
        link = self.lossy_link()
        device = self.device("carga", link.url)
        link.losing = True
        device.new_request(25, "LISTA-78")
        device.send()
        device.entries("request.create", "PENDING")
        self.assertIn(200, link.lost)
        self.assertEqual(len(self.stored("requests")), 1)
        device.status(pending=1)
        link.losing = False
        device.send()
        device.entries("request.create", "SENT")
        device.status(pending=0)
        self.assertEqual(len(self.stored("requests")), 1)

    def test_two_devices_with_an_interrupted_connection_end_in_agreement(self):
        """Answers are lost, the server dies in the middle, and both devices worked on the same records offline."""
        request = self.run_as("carga", "request.create", **WorkflowCase.request_payload())["id"]
        link = self.lossy_link()
        first, second = self.device("carga", link.url), self.device("verifica")
        for device in (first, second):
            device.hook("nav-requests").click()
            expect(device.hook(f"request-{request}")).to_be_visible(timeout=WAIT)
            device.context.set_offline(True)
            device.status(online="false")
        for device, amount, name in ((first, 51, "A"), (second, 72, "B")):
            device.edit_request(request, amount)
            for number in range(3):
                device.new_request(10 + number, f"LISTA-{name}{number}")
            device.status(pending=4)

        # The first device reaches the server, but no answer comes back. Then it loses signal again.
        link.losing = True
        first.context.set_offline(False)
        first.send()
        first.page.wait_for_timeout(1500)
        first.context.set_offline(True)
        link.losing = False
        self.assertIn(200, link.lost)
        first.status(pending=4)
        self.assertEqual(self.amount(request), 51)

        # The second device's signal comes and goes while the server is killed and started again.
        self.server.kill()
        second.context.set_offline(False)
        second.send()
        second.page.wait_for_timeout(500)
        second.status(pending=4)
        second.context.set_offline(True)
        self.server.start()
        for device in (second, first):
            device.context.set_offline(False)
            device.send()
        first.status(pending=0, attention=0)
        second.status(pending=0, attention=1)

        second.entries("request.update", "CONFLICT")
        self.assertEqual(self.amount(request), 51, "nothing is overwritten")
        conflicts = self.stored("conflicts")
        self.assertEqual([(c["server_copy"]["lines"][0]["amount"], c["device_copy"]["lines"][0]["amount"]) for c in conflicts], [("51", "72")])
        self.assertEqual(sorted(r["source_reference"] for r in self.stored("requests")),
                         ["LISTA-01", "LISTA-A0", "LISTA-A1", "LISTA-A2", "LISTA-B0", "LISTA-B1", "LISTA-B2"], "each entry once")

    def test_route_reports_are_shown_as_unverified(self):
        self.run_as("campo", "route.report", route="RUTA-DEMO-1", status="PASSABLE", source="Ministerio (ficticio), informe oficial")
        device = self.device("coordina")
        device.page.goto(self.server.url + "/#/rutas/RUTA-DEMO-1")
        reports = device.hook("route-report")
        expect(reports).to_have_count(2, timeout=WAIT)
        for number in range(2):
            expect(reports.nth(number)).to_contain_text("Sin verificar")
            expect(reports.nth(number)).to_contain_text("Fuente que declaró")
        expect(device.page.locator("main")).to_contain_text("No prueba que el informe sea oficial")

    def test_expired_session_loses_nothing(self):
        device = self.device("carga")
        device.context.set_offline(True)
        device.status(online="false")
        device.new_request(25, "LISTA-79")
        device.new_request(30, "LISTA-80")
        device.status(pending=2)
        self.end_sessions()
        device.context.set_offline(False)
        device.send()
        expect(device.hook("login-user")).to_be_visible(timeout=WAIT)
        self.assertRegex(device.page.inner_text("body"), r"\b2\b", "the login screen says how many entries wait")
        self.assertEqual([o["state"] for o in device.operations()], ["PENDING", "PENDING"])
        self.assertEqual(self.stored("requests"), [])
        device.log_in("carga")
        device.send()
        device.entries("request.create", "SENT", 2)
        self.assertEqual({r["source_reference"] for r in self.stored("requests")}, {"LISTA-79", "LISTA-80"})

    def test_second_user_neither_sends_nor_loses_the_entries_of_the_first(self):
        device = self.device("carga")
        device.context.set_offline(True)
        device.status(online="false")
        device.new_request(25, "LISTA-81")
        device.status(pending=1)
        self.end_sessions()
        device.context.set_offline(False)
        device.send()
        device.log_in("campo")
        device.new_request(30, "LISTA-82")
        device.send()
        device.entries("request.create", "SENT")
        self.assertEqual([(r["source_reference"], r["created_by"]) for r in self.stored("requests")], [("LISTA-82", "demo-campo")])
        self.assertEqual(sorted((o["captured_by"], o["state"]) for o in device.operations()), [("demo-campo", "SENT"), ("demo-carga", "PENDING")])
        self.end_sessions()
        device.page.reload()
        device.log_in("carga")
        device.send()
        device.entries("request.create", "SENT")
        self.assertEqual({(r["source_reference"], r["created_by"]) for r in self.stored("requests")},
                         {("LISTA-81", "demo-carga"), ("LISTA-82", "demo-campo")})

    def test_rejected_entry_stays_visible_with_its_reason(self):
        device = self.device("carga")
        device.context.set_offline(True)
        device.status(online="false")
        device.new_request(25, "LISTA-83")
        device.status(pending=1)
        # Another record already has the ID this one will get, so the server must refuse it whatever the screen checks.
        taken = device.operations()[0]["op_id"].replace("-", "")[:12]
        self.service.run(actor("demo-verifica"), "request.create", WorkflowCase.request_payload(item="ARROZ", unit="bolsa"), op_id=taken + "0" * 20)
        device.context.set_offline(False)
        device.send()
        for _ in range(2):
            entry = device.entries("request.create", "REJECTED")
            expect(entry).to_contain_text(re.compile(f"Ya existe.*{taken}", re.I), timeout=WAIT)
            device.status(pending=0, attention=1)
            device.page.reload()
        self.assertEqual([r["source_reference"] for r in self.stored("requests")], ["LISTA-01"])


if __name__ == "__main__":
    unittest.main()

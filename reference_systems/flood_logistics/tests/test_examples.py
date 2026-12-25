"""Every file in examples/ does what examples/README.md says it does."""

import unittest
from pathlib import Path

from flood_logistics.application import csv_io
from flood_logistics.synthetic import actor
from tests.support import WorkflowCase

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
WHO = {"lots": "demo-deposito", "requests": "demo-carga"}

# File: {row number as a spreadsheet shows it: part of the message the person reads}
MISTAKES = {
    "lots-ambiguous-thousands.csv": {3: "«1.500» no es una cantidad clara", 4: "«1,500» no es una cantidad clara"},
    "lots-wrong-date.csv": {3: "«31/02/2027» no es una fecha válida", 4: "«12/31/2027» no es una fecha válida"},
    "lots-undefined-pack.csv": {3: "no define cuánto contiene una «bolsa»"},
    "lots-repeated-receipt.csv": {2: "REM-001 ya fue cargado", 4: "FICTICIO-501 ya fue cargado"},
    "requests-unknown-unit-kit.csv": {3: "La unidad «kit» no está en la lista"},
}


class Examples(WorkflowCase):
    def import_file(self, name: str, commit: bool = True) -> dict:
        kind = name.split("-")[0]
        text = (EXAMPLES / name).read_text(encoding="utf-8")
        return csv_io.import_csv(self.service, actor(WHO[kind]), kind, text, commit)

    def test_every_file_is_covered(self):
        self.assertEqual({p.name for p in EXAMPLES.glob("*.csv")}, {*MISTAKES, "lots-valid.csv", "requests-valid.csv"})

    def test_valid_lots(self):
        before = {x["id"] for x in self.view()["lots"]}
        self.assertEqual(self.import_file("lots-valid.csv"), {"rows": 5, "errors": [], "imported": 5, "ready": True})
        added = {x["source_document"]: (x["received_base"], x["expires_on"]) for x in self.view()["lots"] if x["id"] not in before}
        self.assertEqual(added, {
            "FICTICIO-101": ("1200", "2027-12-31"), "FICTICIO-102": ("12.5", "2027-09-30"), "FICTICIO-103": ("150", None),
            "FICTICIO-104": ("1500", None), "FICTICIO-105": ("100", None)})

    def test_valid_requests(self):
        self.assertEqual(self.import_file("requests-valid.csv"), {"rows": 4, "errors": [], "imported": 4, "ready": True})
        added = {x["source_reference"]: x["lines"][0]["base_amount"] for x in self.view()["requests"]}
        self.assertEqual(added, {"LISTA-FICTICIA-11": "150", "LLAMADA-FICTICIA-12": "40", "VISITA-FICTICIA-13": "500",
                                 "MENSAJE-FICTICIO-14": "62.5"})
        self.assertEqual(self.open_kinds(), [])

    def test_files_with_mistakes_import_nothing_and_name_the_row(self):
        before = (len(self.view()["lots"]), len(self.view()["requests"]))
        for name, expected in MISTAKES.items():
            with self.subTest(name):
                result = self.import_file(name)
                self.assertEqual((result["ready"], result["imported"]), (False, 0))
                messages = {e["row"]: e["message"] for e in result["errors"]}
                self.assertEqual(set(messages), set(expected))
                for row, part in expected.items():
                    self.assertIn(part, messages[row])
        self.assertEqual((len(self.view()["lots"]), len(self.view()["requests"])), before)


if __name__ == "__main__":
    unittest.main()

"""The contract documents must match the code."""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("render_contracts", ROOT / "tools" / "render_contracts.py")
render_contracts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(render_contracts)


class ContractDocuments(unittest.TestCase):
    def test_generated_tables_are_current(self):
        for file, blocks in render_contracts.tables().items():
            with self.subTest(file):
                text = (ROOT / "docs" / "architecture" / file).read_text(encoding="utf-8")
                self.assertEqual(text, render_contracts.render(text, blocks), "run tools/render_contracts.py")


if __name__ == "__main__":
    unittest.main()

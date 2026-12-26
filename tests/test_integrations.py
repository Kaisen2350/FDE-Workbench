"""Unit tests for Messy Enterprise TMS Integration Connector."""

import unittest
from fde_workbench.integrations.legacy_connector import LegacyTMSConnector, MESSY_TMS_SAMPLE_CSV
from fde_workbench.domain.provenance import ProvenanceType


class TestIntegrations(unittest.TestCase):

    def test_mercosur_number_parsing(self):
        connector = LegacyTMSConnector()
        self.assertEqual(connector.parse_mercosur_number('"42.350,00"'), 42350.0)
        self.assertEqual(connector.parse_mercosur_number('12,4%'), 12.4)
        self.assertEqual(connector.parse_mercosur_number('"39.120,50"'), 39120.50)
        for unreadable in ('', None, 'N/D', '42350.50', '42.35,00', '-5'):
            with self.assertRaises(ValueError, msg=repr(unreadable)):
                connector.parse_mercosur_number(unreadable)

    def test_latin_date_parsing(self):
        connector = LegacyTMSConnector()
        self.assertEqual(connector.parse_latin_date("23/09/2026"), "2026-09-23")
        self.assertEqual(connector.parse_latin_date("04/07/2026"), "2026-07-04")
        for unreadable in ('', None, '2026/13/45', '31/02/2026'):
            with self.assertRaises(ValueError, msg=repr(unreadable)):
                connector.parse_latin_date(unreadable)

    def test_rows_that_cannot_be_read_are_quarantined_not_guessed(self):
        header = MESSY_TMS_SAMPLE_CSV.splitlines()[0]
        row = "{id};{date};SYNTHETIC SA;X (CHAPA SYN-1);SOJA;{gross};{tare};12,4%;FOZ"
        good = dict(date="23/09/2026", gross="42.000,00", tare="15.000,00")
        bad = [{"gross": "N/D"}, {"tare": ""}, {"gross": "42000.50"}, {"date": ""},
               {"date": "2026/13/45"}, {"gross": "15.000,00", "tare": "42.000,00"}]
        rows = [row.format(id="OK", **good)] + [row.format(id=f"BAD-{i}", **{**good, **b}) for i, b in enumerate(bad)]
        shipments, _, evidence, report = LegacyTMSConnector().process_csv_stream("\n".join([header, *rows]))

        self.assertEqual([s.shipment_code for s in shipments], ["OK"])
        self.assertEqual(len(evidence), 1)
        self.assertEqual(report.rows_quarantined, len(bad))
        self.assertEqual(sum("QUARANTINED" in a for a in report.anomaly_details), len(bad))

    def test_messy_csv_normalization_and_anomalies(self):
        connector = LegacyTMSConnector()
        shipments, carriers, evidence, report = connector.process_csv_stream(MESSY_TMS_SAMPLE_CSV)

        self.assertEqual(report.total_raw_rows, 4)
        self.assertEqual(report.normalized_shipments, 4)
        self.assertEqual(report.evidence_records_created, 4)
        self.assertGreaterEqual(report.anomalies_detected, 2)  # Missing plate, high moisture

        # Check explicit provenance: default is SYNTHETIC for reference fixture
        for s in shipments:
            self.assertEqual(s.provenance, ProvenanceType.SYNTHETIC)
            self.assertIn("net_weight_kg", s.attributes)
            self.assertGreater(s.attributes["net_weight_kg"], 0)

        for e in evidence:
            self.assertEqual(e.provenance, ProvenanceType.SYNTHETIC)
            self.assertEqual(len(e.references_entity_ids), 2)

    def test_live_production_provenance_override(self):
        """In live on-site deployments, connector stamps ProvenanceType.CUSTOMER_OBSERVED."""
        connector = LegacyTMSConnector()
        shipments, carriers, evidence, report = connector.process_csv_stream(
            MESSY_TMS_SAMPLE_CSV, provenance=ProvenanceType.CUSTOMER_OBSERVED
        )
        for s in shipments:
            self.assertEqual(s.provenance, ProvenanceType.CUSTOMER_OBSERVED)
        for e in evidence:
            self.assertEqual(e.provenance, ProvenanceType.CUSTOMER_OBSERVED)

    def test_synthetic_fixture_contains_zero_production_pii(self):
        """Invariant 8: Assert legacy connector fixtures are explicitly synthetic and free of PII."""
        # Must not contain real civilian names
        prohibited_names = ["JUAN PEREZ", "RODRIGO DUARTE", "MIGUEL BENITEZ", "TRANSPORTE SAN BLAS"]
        for prohibited in prohibited_names:
            self.assertNotIn(prohibited, MESSY_TMS_SAMPLE_CSV)

        # Must explicitly contain synthetic demonstration markers
        self.assertIn("SYNTHETIC", MESSY_TMS_SAMPLE_CSV)
        self.assertIn("CHOFER FICTICIO", MESSY_TMS_SAMPLE_CSV)
        self.assertIn("DSP-SYN-", MESSY_TMS_SAMPLE_CSV)


if __name__ == "__main__":
    unittest.main()

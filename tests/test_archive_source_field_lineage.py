"""Field lineage export publishes only version-bound aggregate data."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from build_archive_data import APPROVED_IDS, FILES, LINEAGE_DATASETS, LINEAGE_SCHEMA, digest
from build_archive_data import verified_source_field_lineage


class ArchiveSourceFieldLineageTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        receipts = [{"tab": "T01", "field": "kt_profile", "evidence": [{}, {}]}]
        receipt_bytes = json.dumps(receipts).encode()
        (self.root / "field-evidence.json").write_bytes(receipt_bytes)
        field_hash = digest(receipt_bytes)
        self.delivery = json.dumps({"rows": 2, "files": {"field-evidence.json": field_hash}}).encode()
        self.sources = {key: {"rows": 1} for key in LINEAGE_DATASETS}
        self.valid = {
            "schema": LINEAGE_SCHEMA,
            "delivery_sha256": digest(self.delivery),
            "field_evidence_sha256": field_hash,
            "population": {
                "distinct_source_ids": 10,
                "institutions": len(APPROVED_IDS),
                "populated_published_field_values": 2,
                "published_business_rows": 2,
                "published_field_values_without_receipt": 1,
                "receipt_references": 2,
                "registered_intake_rows": 10,
                "resolved_references": 1,
                "source_ids_in_multiple_datasets": 0,
                "tracked_field_values": 1,
                "tracked_values_supported_by_multiple_datasets": 0,
                "tracked_values_with_any_unresolved_reference": 1,
                "tracked_values_with_no_resolved_reference": 0,
                "tracked_values_with_registered_evidence": 1,
                "unresolved_references": 1,
            },
            "resolved_references_by_method": {"exact_source_id": 1},
            "unresolved_references_by_reason": {"source_not_registered": 1},
            "unresolved_references_by_tab": {tab: {"source_not_registered": 1} if tab == "T01" else {} for tab in FILES},
            "datasets": [
                {"dataset": key, "label": label, "registered_rows": 1, "supported_tabs": int(i == 0),
                 "supported_field_values": int(i == 0), "tabs": [
                     {"tab": tab, "field_values": int(i == 0 and tab == "T01"),
                      "distinct_field_names": int(i == 0 and tab == "T01"),
                      "field_names": ["kt_profile"] if i == 0 and tab == "T01" else [],
                      "resolved_references": int(i == 0 and tab == "T01")}
                     for tab in FILES
                 ]}
                for i, (key, label) in enumerate(LINEAGE_DATASETS.items())
            ],
        }

    def validate(self, fixture):
        return verified_source_field_lineage(fixture, self.root, APPROVED_IDS, self.sources, self.delivery)

    def test_one_supported_field_with_mixed_reference_status(self):
        self.assertEqual(self.validate(self.valid), self.valid)

    def test_integrity_pins(self):
        for key in ("delivery_sha256", "field_evidence_sha256"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "different verified release"):
                self.validate({**self.valid, key: "0" * 64})
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            (self.root / "field-evidence.json").write_bytes(b"[]")
            self.validate(self.valid)

    def test_raw_values_do_not_enter_aggregate(self):
        for key, value in (("source_id", "record-1"), ("text", "<script>"), ("url", "https://example.org")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                fixture = deepcopy(self.valid)
                fixture["datasets"][0]["tabs"][0][key] = value
                self.validate(fixture)
        fixture = deepcopy(self.valid)
        fixture["datasets"][0]["tabs"][0]["field_names"] = ["source_id"]
        with self.assertRaisesRegex(ValueError, "tab statistics"):
            self.validate(fixture)

    def test_duplicate_or_wrong_source_group_cannot_enter_aggregate(self):
        fixture = deepcopy(self.valid)
        fixture["datasets"][1] = deepcopy(fixture["datasets"][0])
        with self.assertRaisesRegex(ValueError, "source group"):
            self.validate(fixture)
        fixture = deepcopy(self.valid)
        fixture["datasets"][0]["label"] = "/home/ubuntu/secret"
        with self.assertRaisesRegex(ValueError, "source group"):
            self.validate(fixture)

    def test_count_categories_and_totals_are_checked(self):
        for field, value in (("receipt_references", 3), ("institutions", True), ("unresolved_references", -1)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                fixture = deepcopy(self.valid)
                fixture["population"][field] = value
                self.validate(fixture)
        fixture = deepcopy(self.valid)
        fixture["resolved_references_by_method"] = {"arbitrary_private_label": 1}
        with self.assertRaisesRegex(ValueError, "count categories"):
            self.validate(fixture)
        fixture = deepcopy(self.valid)
        fixture["unresolved_references_by_tab"]["T01"] = {}
        with self.assertRaisesRegex(ValueError, "totals"):
            self.validate(fixture)


if __name__ == "__main__":
    unittest.main()

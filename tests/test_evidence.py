import json
import unittest
from pathlib import Path

from evidence import select_evidence

class TestSelectEvidence(unittest.TestCase):
    def setUp(self):
        fixture = Path(__file__).parent / "fixtures" / "path_glob_evidence.json"
        self.records = json.loads(fixture.read_text(encoding="utf-8"))

    def test_returns_exact_312_record(self):
        expected = next(r for r in self.records if r["doc_version"] == "3.12")
        actual = select_evidence(self.records, "pathlib.Path.glob", "3.12")
        self.assertEqual(actual, [expected])

    def test_returns_empty_list_for_missing_versions(self):
        actual = select_evidence(self.records,"pathlib.Path.glob","3.11")
        self.assertEqual(actual,[])

    def test_returns_empty_list_for_different_api(self):
        actual = select_evidence(self.records,"pathlib.Path.rglob","3.13")
        self.assertEqual(actual,[])

    def test_filters_by_applicable_version(self):
        record = {
            "api": "example.demo",
            "doc_version": "3.13",
            "applies_to": ["3.12"],
        }
        actual = select_evidence([record],"example.demo","3.12")
        self.assertEqual(actual,[record])
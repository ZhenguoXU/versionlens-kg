import copy
import tempfile
import unittest
from pathlib import Path

from evidence import load_evidence, select_evidence
from models import validate_evidence_records


class TestEvidenceValidation(unittest.TestCase):
    def setUp(self):
        self.records = load_evidence()

    def test_312_exact_api_and_applicable_version(self):
        records = select_evidence(self.records, "pathlib.Path.glob", "3.12")
        self.assertEqual({r["evidence_id"] for r in records}, {
            "glob-signature-312",
            "glob-terminal-star-312",
            "glob-trailing-slash-312-313",
        })
        previous = next(r for r in records if r["fact_id"] == "glob.terminal_double_star")
        self.assertEqual(previous["doc_version"], "3.13")
        self.assertEqual(previous["applies_to"], ["3.12"])

    def test_313_exact_api_and_applicable_version(self):
        records = select_evidence(self.records, "pathlib.Path.glob", "3.13")
        self.assertEqual({r["evidence_id"] for r in records}, {
            "glob-signature-313",
            "glob-terminal-star-313",
            "glob-trailing-slash-312-313",
        })
        self.assertTrue(all(r["api"] == "pathlib.Path.glob" for r in records))

    def test_valid_missing_version_or_api_returns_empty(self):
        self.assertEqual(select_evidence(self.records, "pathlib.Path.glob", "3.14"), [])
        self.assertEqual(select_evidence(self.records, "pathlib.Path.rglob", "3.13"), [])
        self.assertEqual(select_evidence([], "pathlib.Path.glob", "3.13"), [])

    def test_supporting_fact_does_not_leak_into_glob_results(self):
        records = select_evidence(self.records, "pathlib.Path.iterdir", "3.13")
        self.assertEqual([r["evidence_id"] for r in records], ["iterdir-nondirectory-313"])

    def test_invalid_query_raises(self):
        for api, version in [
            ("glob", "3.13"), ("", "3.13"), (None, "3.13"),
            ("pathlib.Path.glob", 3.13), ("pathlib.Path.glob", "3.013"),
            ("pathlib.Path.glob", "3.13.1"), ("pathlib.Path.glob", "3.x"),
        ]:
            with self.subTest(api=api, version=version):
                with self.assertRaises(ValueError):
                    select_evidence(self.records, api, version)

    def test_invalid_records_raise_even_when_they_would_not_match(self):
        for records in [
            {}, ["invalid"], [{}],
            [{"api": "example.demo", "doc_version": "3.13", "applies_to": "3.12"}],
            [{"api": "example.demo", "doc_version": "3.13", "applies_to": []}],
            [{"api": "example.demo", "doc_version": "3.13", "applies_to": ["3.12", "3.12"]}],
            [{"api": "example.demo", "doc_version": "3.x", "applies_to": ["3.12"]}],
        ]:
            with self.subTest(records=records):
                with self.assertRaises(ValueError):
                    select_evidence(records, "pathlib.Path.glob", "3.13")

    def test_full_schema_missing_fields_and_invalid_provenance(self):
        for field, value in [
            ("evidence_id", ""), ("fact_id", None), ("summary", ""),
            ("section", ""), ("source_excerpt", ""),
            ("source_url", "https://docs.python.org/3.13/library/pathlib.html#pathlib.Path.glob"),
            ("source_url", "https://example.com/3.12/library/pathlib.html#pathlib.Path.glob"),
            ("source_url", "https://docs.python.org/3.12/library/pathlib.html"),
            ("checked_on", "2026-02-30"),
        ]:
            with self.subTest(field=field, value=value):
                record = copy.deepcopy(self.records[0])
                record[field] = value
                with self.assertRaises(ValueError):
                    validate_evidence_records([record])
        record = copy.deepcopy(self.records[0])
        del record["summary"]
        with self.assertRaises(ValueError):
            validate_evidence_records([record])

    def test_full_schema_rejects_duplicate_evidence_ids(self):
        record = copy.deepcopy(self.records[0])
        with self.assertRaises(ValueError):
            validate_evidence_records([record, copy.deepcopy(record)])

    def test_loader_rejects_malformed_json_and_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evidence.json"
            for text in ["[", '[{"api": "example.demo", "api": "other.demo"}]']:
                with self.subTest(text=text):
                    path.write_text(text, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_evidence(path)

    def test_corroborating_source_has_independent_version_validation(self):
        original = next(r for r in self.records if r["evidence_id"] == "glob-trailing-slash-312-313")
        self.assertEqual(original["doc_version"], "3.12")
        self.assertEqual(original["corroborating_doc_version"], "3.13")
        for field, value in [("corroborating_doc_version", "3.12"),
                             ("corroborating_source_url", None)]:
            with self.subTest(field=field):
                record = copy.deepcopy(original)
                record[field] = value
                with self.assertRaises(ValueError):
                    validate_evidence_records([record])

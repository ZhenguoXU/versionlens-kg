"""P0 retained-report integrity and coverage regressions; no external code execution."""
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from verify_real_case import (DEFAULT_RECORD_DIR, file_index, file_sha256,
                              verify_archive, verify_record, verify_report, verify_source)

ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / ".pytest_cache"


class TestRealCaseRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TMP.mkdir(exist_ok=True)
        cls.record = json.loads((DEFAULT_RECORD_DIR / "record.json").read_text(encoding="utf-8"))
        report_path = DEFAULT_RECORD_DIR / "report.json"
        cls.report = (json.loads(report_path.read_text(encoding="utf-8-sig"))
                      if report_path.is_file() and os.environ.get("VERSIONLENS_PUBLIC_ONLY") != "1" else None)

    def require_local_report(self):
        if self.report is None:
            self.skipTest("raw third-party report is withheld from the public checkout")

    def temporary(self):
        return tempfile.TemporaryDirectory(dir=TMP)

    def test_retained_report_analyzed_without_candidate_source(self):
        self.require_local_report()
        result = verify_record()
        self.assertEqual(result["status"], "verified_retained_record")
        self.assertEqual(result["report_check"], {
            "files_discovered": 9, "files_scanned": 8, "diagnostics": 1,
            "confirmed_targets": 1, "judgments": {"risk": 1, "not_impacted": 1, "unknown": 146},
        })
        self.assertEqual(result["archive_check"], "not_checked")
        self.assertEqual(result["source_check"], "not_checked")
        self.assertEqual(result["owner_report_check"], "not_checked")

    def test_changed_report_bytes_rejected(self):
        self.require_local_report()
        with self.temporary() as directory:
            root = Path(directory)
            (root / "record.json").write_bytes((DEFAULT_RECORD_DIR / "record.json").read_bytes())
            (root / "report.json").write_bytes((DEFAULT_RECORD_DIR / "report.json").read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                verify_record(root)

    def test_changed_target_annotation_and_evidence_rejected(self):
        self.require_local_report()
        for field in ("status", "guard", "evidence"):
            with self.subTest(field=field):
                report = copy.deepcopy(self.report)
                risk = next(j for j in report["judgments"] if j["status"] == "risk")
                if field == "status":
                    risk["status"] = "not_impacted"
                elif field == "guard":
                    risk["context"]["downstream"][0]["guard_status"] = "same_object_is_dir"
                else:
                    risk["evidence"][0]["applies_to"] = ["3.13"]
                with self.assertRaises(ValueError):
                    verify_report(report, self.record)

    def test_existing_archive_and_extracted_bytes_without_extraction(self):
        # This fixture is self-created data, not copied external source.
        payload = b"ordinary test bytes\n"
        with self.temporary() as directory:
            root = Path(directory)
            archive = root / "tiny.zip"
            source = root / "extracted"
            source.mkdir()
            (source / "fixture.txt").write_bytes(payload)
            with ZipFile(archive, "w") as zipped:
                zipped.comment = b"fixed-revision"
                zipped.writestr("fixed-root/fixture.txt", payload)
            entries = file_index([{"path": "fixture.txt", "sha256": hashlib.sha256(payload).hexdigest(),
                                   "size_bytes": len(payload)}])
            metadata = {"sha256": file_sha256(archive), "size_bytes": archive.stat().st_size,
                        "archive_root": "fixed-root", "zip_comment": "fixed-revision"}
            self.assertEqual(verify_archive(archive, metadata, entries), 1)
            self.assertEqual(verify_source(source, entries), 1)
            (source / "fixture.txt").write_bytes(payload + b"changed")
            with self.assertRaises(ValueError):
                verify_source(source, entries)
            with self.assertRaises(ValueError):
                verify_archive(archive, {**metadata, "sha256": "0" * 64}, entries)

    def test_archive_traversal_is_rejected_without_extracting(self):
        with self.temporary() as directory:
            archive = Path(directory) / "unsafe.zip"
            payload = b"x"
            with ZipFile(archive, "w") as zipped:
                zipped.comment = b"fixed-revision"
                zipped.writestr("fixed-root/../outside.txt", payload)
            metadata = {"sha256": file_sha256(archive), "size_bytes": archive.stat().st_size,
                        "archive_root": "fixed-root", "zip_comment": "fixed-revision"}
            entries = file_index([{"path": "outside.txt", "sha256": hashlib.sha256(payload).hexdigest(),
                                   "size_bytes": 1}])
            with self.assertRaises(ValueError):
                verify_archive(archive, metadata, entries)
            self.assertFalse((Path(directory) / "outside.txt").exists())

    def test_mixed_valid_positive_and_indentation_failure_cli(self):
        with self.temporary() as directory:
            root = Path(directory)
            # Intentionally synthetic, unrelated to the external source.
            code = ('from pathlib import Path\n'
                    'for entry in Path("fixture").glob("**"):\n'
                    '    for item in entry.iterdir():\n        pass\n')
            valid = root / "valid.py"
            valid.write_text(code, encoding="utf-8")
            broken = root / "invalid.py"
            broken.write_text("class Unfinished:\n\nnext_value = 1\n", encoding="utf-8")
            before = {p.name: p.read_bytes() for p in root.iterdir()}
            result = subprocess.run([sys.executable, "-B", str(ROOT / "cli.py"), str(root),
                                     "--source", "3.12", "--target", "3.13"], cwd=ROOT,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            report = json.loads(result.stdout)
            self.assertEqual(report["summary"]["files_scanned"], 1)
            self.assertEqual(report["summary"]["judgments"]["risk"], 1)
            self.assertEqual(report["summary"]["call_inventory"]["confirmed_target_calls"], 1)
            self.assertEqual(report["diagnostics"][0]["error_type"], "IndentationError")
            self.assertEqual(report["diagnostics"][0]["status"], "unknown")
            self.assertEqual(report["diagnostics"][0]["file"], "invalid.py")
            self.assertEqual({p.name:p.read_bytes() for p in root.iterdir()}, before)

    def test_relative_paths_required_for_report_locations(self):
        self.require_local_report()
        report = copy.deepcopy(self.report)
        report["judgments"][0]["location"]["file"] = "C:/local/private.py"
        with self.assertRaises(ValueError):
            verify_report(report, self.record)

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from assessment import Catalogue, assess_call, combine_status, pattern_kind
from changes import load_change_events
from evidence import load_evidence
from evaluate_p0 import evaluate
from models import validate_evidence_records
from report import build_report
from scanner import scan_call_contexts

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "p0"
FIXTURES = DATA / "controlled_cases"
TMP = ROOT / ".pytest_cache"


class TestP0Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TMP.mkdir(exist_ok=True)
        cls.catalogue = Catalogue.load()

    def temporary(self):
        return tempfile.TemporaryDirectory(dir=TMP)

    def call(self, name, expression=None):
        path = FIXTURES / (name + ".py")
        lines = path.read_text(encoding="utf-8").splitlines()
        line = next(i for i, text in enumerate(lines, 1) if "# target" in text)
        records = [r for r in scan_call_contexts(path) if r["line"] == line]
        if expression:
            return next(r for r in records if r["expression"] == expression)
        return max(records, key=lambda r: len(r["expression"]))

    def judgments(self, name, expression=None, source="3.12", target="3.13"):
        return assess_call(self.call(name, expression), source, target, self.catalogue)

    def test_exact_full_signatures_and_distinct_events(self):
        evidence = {r["evidence_id"]: r for r in load_evidence()}
        self.assertEqual(evidence["glob-signature-312"]["source_excerpt"],
                         "Path.glob(pattern, *, case_sensitive=None)")
        self.assertEqual(evidence["glob-signature-313"]["source_excerpt"],
                         "Path.glob(pattern, *, case_sensitive=None, recurse_symlinks=False)")
        bad = copy.deepcopy(list(evidence.values()))
        bad[0]["source_excerpt"] = "case_sensitive=None"
        with self.assertRaises(ValueError):
            validate_evidence_records(bad)
        behavior = next(e for e in load_change_events() if e["change_type"] == "behavior")
        self.assertEqual(behavior["evidence_roles"]["signature_before"], ["glob-signature-312"])
        self.assertNotEqual(behavior["evidence_roles"]["before"], behavior["evidence_roles"]["signature_before"])

    def test_strict_schema_and_event_role_rejection(self):
        records = copy.deepcopy(self.catalogue.evidence)
        records[0]["applicable_to"] = ["3.12"]
        with self.assertRaises(ValueError):
            validate_evidence_records(records)
        events = copy.deepcopy(self.catalogue.events)
        events[1]["evidence_roles"]["signature_before"] = ["glob-signature-313"]
        with self.assertRaises(ValueError):
            Catalogue(events, self.catalogue.evidence)
        events = copy.deepcopy(self.catalogue.events)
        events[0]["typo"] = "unexpected"
        with self.assertRaises(ValueError):
            Catalogue(events, self.catalogue.evidence)
        duplicate = copy.deepcopy(self.catalogue.events[0])
        duplicate["change_id"] = "duplicate-type"
        with self.assertRaises(ValueError):
            Catalogue([self.catalogue.events[0], duplicate], self.catalogue.evidence)

    def test_behavior_is_independent_of_signature_and_traceable(self):
        sig, behavior = self.judgments("plain_terminal")
        self.assertEqual((sig["status"], behavior["status"]), ("not_impacted", "risk"))
        self.assertEqual(behavior["location"]["line"], 3)
        self.assertEqual(behavior["trigger"]["component"], "**")
        self.assertEqual(behavior["context"]["downstream"][0]["expression"], "p.iterdir()")
        self.assertTrue(all(e["source_url"].startswith("https://docs.python.org/") and e["source_excerpt"]
                            for e in behavior["evidence"]))
        before = next(e for e in behavior["evidence"] if e["role"] == "before")
        self.assertEqual((before["doc_version"], before["applies_to"]), ("3.13", ["3.12"]))
        self.assertTrue(behavior["limitations"] and behavior["test_suggestions"])

    def test_guard_pair_and_unproven_protection(self):
        for name, expected in [
            ("same_guard", "not_impacted"), ("wrong_guard", "risk"),
            ("or_guard", "unknown"), ("rebound_result", "unknown"),
            ("guard_then_escape", "unknown"), ("early_continue", "unknown"),
        ]:
            with self.subTest(name=name):
                self.assertEqual(combine_status(self.judgments(name)), expected)
        result = self.judgments("same_guard")[1]
        self.assertEqual(result["reason_code"], "same_object_guard")
        self.assertTrue(any(e["role"] == "guard" for e in result["evidence"]))
        self.assertTrue(any("OSError" in s for s in result["limitations"]))

    def test_whole_component_and_trailing_separator(self):
        for value, expected in [("**", "terminal_recursive"), ("assets/**", "terminal_recursive"),
                                ("**/", "directory_only"), ("assets/**/", "directory_only"),
                                ("**/*.txt", "other_supported"), ("item**", "unsupported"),
                                ("assets\\**", "unsupported"), ("", "unsupported")]:
            with self.subTest(value=value):
                self.assertEqual(pattern_kind(value), expected)
        self.assertEqual(self.judgments("embedded_star")[1]["reason_code"], "unsupported_pattern")

    def test_new_keyword_is_source_incompatible_not_upgrade_risk(self):
        for judgment in self.judgments("explicit_new_keyword"):
            self.assertEqual(judgment["status"], "unknown")
            self.assertEqual(judgment["reason_code"], "source_incompatible")

    def test_identity_and_dynamic_boundaries(self):
        for name, expr in [
            ("parameter_shadow", 'P(".").glob("**")'),
            ("late_local_shadow", 'P(".").glob("**")'),
            ("module_rebind", 'root.glob("**")'),
            ("branch_conflict", 'root.glob("**")'),
            ("dynamic_getattr", 'getattr(root, method)("**")'),
            ("bound_method", 'f("**")'),
            ("unknown_receiver", 'root.glob("**")'),
        ]:
            with self.subTest(name=name):
                self.assertEqual(self.judgments(name, expr)[0]["reason_code"], "identity_unresolved")
        for name in ("dynamic_pattern", "dynamic_kwargs", "dynamic_star", "dynamic_old_keyword", "invalid_duplicate"):
            self.assertTrue(all(j["status"] == "unknown" for j in self.judgments(name)))
        self.assertEqual(combine_status(self.judgments("branch_agreement")), "risk")
        self.assertEqual(self.judgments("other_glob")[0]["reason_code"], "different_api")

    def test_non_ascii_utf8_byte_offsets(self):
        call = self.call("non_ascii", 'root.glob("*.txt")')
        line = (FIXTURES / "non_ascii.py").read_text(encoding="utf-8").splitlines()[call["line"] - 1]
        self.assertEqual(line.index("root.glob"), 8)
        self.assertEqual(call["column_utf8"], 14)
        self.assertEqual(line.encode("utf-8")[call["column_utf8"]:call["end_column_utf8"]].decode("utf-8"),
                         call["expression"])

    def test_unsupported_version_and_invalid_input(self):
        self.assertEqual(self.judgments("plain_terminal", source="3.13", target="3.12")[0]["reason_code"],
                         "unsupported_version_pair")
        with self.assertRaises(ValueError):
            self.judgments("plain_terminal", source="3.12.0")
        report = build_report(FIXTURES, "3.11", "3.13")
        self.assertEqual(report["summary"]["judgments"]["not_impacted"], 0)
        self.assertEqual(report["summary"]["repository_status"], "unknown")

    def test_incomplete_event_catalogue_never_combines_to_safe(self):
        partial = Catalogue([self.catalogue.by_type["signature"]], self.catalogue.evidence)
        judgments = assess_call(self.call("same_guard"), "3.12", "3.13", partial)
        self.assertEqual(combine_status(judgments), "unknown")
        self.assertEqual(judgments[1]["reason_code"], "missing_change_event")

    def test_missing_or_invalid_evidence_reports_unknown(self):
        with self.temporary() as directory:
            path = Path(directory) / "bad.json"
            entries = [r for r in load_evidence() if r["evidence_id"] != "glob-terminal-star-312"]
            path.write_text(json.dumps(entries), encoding="utf-8")
            for evidence_path in (path, path.parent / "missing.json"):
                report = build_report(FIXTURES, "3.12", "3.13", evidence_path=evidence_path)
                self.assertEqual(report["summary"]["judgments"]["not_impacted"], 0)
                self.assertEqual(report["summary"]["judgments"]["risk"], 0)
                self.assertEqual(report["diagnostics"][0]["reason_code"], "catalogue_invalid")
                self.assertTrue(any(j["reason_code"] == "catalogue_unavailable" for j in report["judgments"]))

    def test_parse_failure_and_mocked_read_failure_are_unknown(self):
        with self.temporary() as directory:
            root = Path(directory)
            (root / "broken.py").write_text("def broken(:\n", encoding="utf-8")
            (root / "encoded.py").write_bytes(b"\xff\xfeINVALID")
            (root / "unreadable.py").write_text("pass\n", encoding="utf-8")
            actual_scanner = scan_call_contexts
            def fail_one(path):
                if path.name == "unreadable.py":
                    raise PermissionError("simulated access denial")
                return actual_scanner(path)
            with patch("report.scan_call_contexts", side_effect=fail_one):
                report = build_report(root, "3.12", "3.13")
            self.assertEqual(report["summary"]["files_scanned"], 0)
            self.assertEqual(report["summary"]["repository_status"], "unknown")
            by_file = {d["file"]: d["error_type"] for d in report["diagnostics"]}
            self.assertEqual(by_file["broken.py"], "SyntaxError")
            self.assertIn(by_file["encoded.py"], {"SyntaxError", "UnicodeDecodeError"})
            self.assertEqual(by_file["unreadable.py"], "PermissionError")

    @unittest.skipUnless(sys.version_info[:2] == (3, 11), "3.11 parser coverage check")
    def test_valid_312_fstring_syntax_not_parseable_on_311(self):
        with self.temporary() as directory:
            (Path(directory) / "new_syntax.py").write_text('text = f"{mapping["k"]}"\n', encoding="utf-8")
            report = build_report(directory, "3.12", "3.13")
            self.assertEqual(report["summary"]["repository_status"], "unknown")
            self.assertEqual(report["diagnostics"][0]["reason_code"], "source_scan_failed")

    def test_utf8_bom_valid_source_and_utf8_positions(self):
        with self.temporary() as directory:
            path = Path(directory) / "bom.py"
            text = 'from pathlib import Path\nroot = Path(".")\nfor p in root.glob("**"):\n    list(p.iterdir())\n'
            path.write_bytes(text.encode("utf-8-sig"))
            report = build_report(directory, "3.12", "3.13")
            self.assertFalse(report["diagnostics"])
            self.assertEqual(report["summary"]["judgments"]["risk"], 1)
            target = next(j for j in report["judgments"] if j["status"] == "risk")
            self.assertEqual(target["location"]["line"], 3)
            self.assertEqual(target["location"]["column_utf8"], 9)
            self.assertEqual(target["expression"], 'root.glob("**")')

    def test_declared_encoding_and_decoded_utf8_offsets(self):
        with self.temporary() as directory:
            path = Path(directory) / "latin.py"
            text = '# coding: latin-1\nfrom pathlib import Path\nroot = Path(".")\né="é"; root.glob("*.txt")\n'
            path.write_bytes(text.encode("latin-1"))
            report = build_report(directory, "3.12", "3.13")
            self.assertFalse(report["diagnostics"])
            records = [j for j in report["judgments"] if j["api"] == "pathlib.Path.glob"]
            self.assertEqual(len(records), 2)
            self.assertTrue(all(j["status"] == "not_impacted" for j in records))
            self.assertEqual(records[0]["location"]["column_utf8"], len('é="é"; '.encode("utf-8")))

    def test_bad_encoding_declaration_and_bom_conflict_unknown(self):
        with self.temporary() as directory:
            fixtures = {
                "bad_codec.py": b"# coding: nonexistent_codec_xyz\npass\n",
                "conflict.py": b"\xef\xbb\xbf# coding: latin-1\npass\n",
                "invalid_bytes.py": b"# coding: utf-8\n\xff\n",
                "non_text_codec.py": b"# coding: base64_codec\npass\n",
            }
            for name, data in fixtures.items():
                (Path(directory) / name).write_bytes(data)
            report = build_report(directory, "3.12", "3.13")
            self.assertEqual(report["summary"]["files_scanned"], 0)
            self.assertEqual(report["summary"]["repository_status"], "unknown")
            self.assertEqual({d["file"] for d in report["diagnostics"]}, set(fixtures))
            self.assertTrue(all(d["reason_code"] == "source_scan_failed" for d in report["diagnostics"]))
            self.assertEqual(report["summary"]["judgments"]["not_impacted"], 0)

    def test_unrelated_global_declaration_remains_unknown(self):
        with self.temporary() as directory:
            path = Path(directory) / "global_case.py"
            path.write_text('from pathlib import Path\ndef scan():\n    global unrelated\n'
                            '    root = Path(".")\n    root.glob("**")\n', encoding="utf-8")
            report = build_report(directory, "3.12", "3.13")
            self.assertEqual(report["summary"]["call_inventory"]["confirmed_target_calls"], 0)
            self.assertEqual(report["summary"]["judgments"]["not_impacted"], 0)
            self.assertTrue(any(j["expression"] == 'root.glob("**")' and j["status"] == "unknown"
                                for j in report["judgments"]))

    def test_summary_distinguishes_target_calls_and_unresolved_noise(self):
        with self.temporary() as directory:
            path = Path(directory) / "case.py"
            path.write_text('from pathlib import Path\nroot = Path(".")\nroot.glob("**/")\n'
                            'ordinary_call()\nimport glob\nglob.glob("*")\n', encoding="utf-8")
            report = build_report(directory, "3.12", "3.13")
            self.assertEqual(report["summary"]["call_inventory"], {
                "total_syntactic_calls": 4, "confirmed_target_calls": 1,
                "resolved_other_api_calls": 2, "identity_unresolved_calls": 1,
            })
            self.assertEqual(report["summary"]["judgments"]["unknown"], 2)
            self.assertEqual(report["summary"]["repository_status"], "unknown")

    def test_possible_import_shadow_invalidates_identity(self):
        with self.temporary() as directory:
            root = Path(directory)
            (root / "pathlib.py").write_text("raise RuntimeError('must not import')\n", encoding="utf-8")
            (root / "call.py").write_text((FIXTURES / "plain_terminal.py").read_text(encoding="utf-8"), encoding="utf-8")
            report = build_report(root, "3.12", "3.13")
            self.assertTrue(any(d["reason_code"] == "possible_import_shadow" for d in report["diagnostics"]))
            self.assertEqual(report["summary"]["judgments"]["not_impacted"], 0)
            self.assertEqual(report["summary"]["judgments"]["risk"], 0)

    def test_rebound_after_guard_and_invalid_downstream_not_excluded(self):
        with self.temporary() as directory:
            path = Path(directory) / "case.py"
            path.write_text('from pathlib import Path\nroot=Path(".")\nfor p in root.glob("**"):\n'
                            '    if p.is_dir():\n        p.iterdir("bad")\n', encoding="utf-8")
            call = next(c for c in scan_call_contexts(path) if c["api"] == "pathlib.Path.glob")
            self.assertEqual(combine_status(assess_call(call, "3.12", "3.13", self.catalogue)), "unknown")

    def test_cli_read_only_does_not_execute_and_has_diagnostics(self):
        with self.temporary() as directory:
            root = Path(directory)
            file = root / "sample.py"
            file.write_text((FIXTURES / "never_execute.py").read_text(encoding="utf-8"), encoding="utf-8")
            before = file.read_bytes()
            command = [sys.executable, "-B", str(ROOT / "cli.py"), str(root), "--source", "3.12", "--target", "3.13"]
            result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
            report = json.loads(result.stdout)
            self.assertEqual(report["summary"]["judgments"]["risk"], 1)
            self.assertEqual(report["summary"]["files_scanned"], 1)
            self.assertEqual(file.read_bytes(), before)
            self.assertEqual(list(root.iterdir()), [file])
            (root / "broken.py").write_text("def broken(:\n", encoding="utf-8")
            result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertTrue(json.loads(result.stdout)["diagnostics"])

    def test_controlled_baseline_all_labeled_cases(self):
        result = evaluate()
        self.assertEqual(result["case_count"], 40)
        self.assertEqual(result["semantic_change_events"], 2)
        self.assertEqual(result["failures"], [])
        self.assertEqual(result["event_matches"], 40)
        self.assertEqual(result["development_checks"], {
            "event_match": 40, "api_match": 40, "argument_match": 40,
            "object_guard_match": 40, "position_match": 40, "evidence_match": 40,
        })
        self.assertEqual(result["call_inventory"]["confirmed_target_calls"], 32)
        self.assertEqual(result["deterministic_baseline"]["false_safe"], 0)
        self.assertEqual(result["deterministic_baseline"]["judgment_coverage"], 0.4)

    @unittest.skipIf(sys.version_info[:2] in {(3, 12), (3, 13)}, "requires a mismatched interpreter")
    def test_pair_driver_rejects_wrong_versions(self):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "replay_pair.py"),
                                 "--python312", sys.executable, "--python313", sys.executable],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        output = json.loads(result.stdout)
        self.assertEqual(output["status"], "not_verified")
        self.assertIsNone(output["comparison"])
        self.assertTrue(all(r["status"] == "not_verified" for r in output["runs"].values()))

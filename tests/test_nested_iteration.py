"""Synthetic regressions for direct nested directory traversal; no external source."""
import tempfile
import unittest
from pathlib import Path

from assessment import Catalogue, assess_call, combine_status
from report import build_report
from scanner import scan_call_contexts

ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / ".pytest_cache"
FIXTURE = ROOT / "tests" / "fixtures" / "nested_iteration_sample.py"

PREFIX = 'from pathlib import Path\ndef inspect():\n    for entry in Path("inbox").glob("**"):\n'
NESTED = '        for child in entry.iterdir():\n            pass\n'


class TestNestedIteration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TMP.mkdir(exist_ok=True)
        cls.catalogue = Catalogue.load()

    def analyze(self, source, expression='Path("inbox").glob("**")'):
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            path = Path(directory) / "synthetic.py"
            path.write_text(source, encoding="utf-8")
            calls = scan_call_contexts(path)
            call = next(c for c in calls if c["expression"] == expression)
            judgments = assess_call(call, "3.12", "3.13", self.catalogue)
            return call, judgments

    def behavior(self, results):
        return next(j for j in results if j["change_type"] == "behavior")

    def assert_unknown(self, source, expression='Path("inbox").glob("**")'):
        call, judgments = self.analyze(source, expression)
        self.assertEqual(combine_status(judgments), "unknown")
        self.assertFalse(any(j["status"] == "risk" for j in judgments))
        return call, judgments

    def test_real_structure_synthetic_fixture_existing_direct_loop_support(self):
        # This independently written file represents the generic shape, not
        # the external project or a runtime replay.
        before = FIXTURE.read_bytes()
        call = next(c for c in scan_call_contexts(FIXTURE) if c["api"] == "pathlib.Path.glob")
        self.assertEqual(call["expression"], 'Path("synthetic_inbox").glob("**")')
        self.assertEqual((call["line"], call["column_utf8"]), (7, 17))
        self.assertEqual(call["loop_target"], "entry")
        self.assertEqual(call["context_status"], "direct_loop_partial")
        self.assertFalse(call["loop_body_supported"])
        self.assertEqual(len(call["downstream"]), 1)
        use = call["downstream"][0]
        self.assertEqual((use["line"], use["column_utf8"]), (9, 21))
        self.assertEqual(use["expression"], "entry.iterdir()")
        self.assertEqual(use["receiver"], "entry")
        self.assertEqual(use["guard_status"], "no_recognized_guard")
        sig, change = assess_call(call, "3.12", "3.13", self.catalogue)
        self.assertEqual(sig["status"], "not_impacted")
        self.assertEqual(change["status"], "risk")
        self.assertEqual(change["reason_code"], "non_directory_iterdir")
        self.assertIn("may raise OSError", change["reason"])
        self.assertTrue(change["evidence"] and change["limitations"])
        self.assertEqual(FIXTURE.read_bytes(), before)

    def test_synthetic_report_read_only(self):
        with tempfile.TemporaryDirectory(dir=TMP) as directory:
            path = Path(directory) / "synthetic.py"
            path.write_bytes(FIXTURE.read_bytes())
            before = path.read_bytes()
            report = build_report(directory, "3.12", "3.13")
            self.assertEqual(report["summary"]["files_scanned"], 1)
            self.assertEqual(report["summary"]["call_inventory"]["confirmed_target_calls"], 1)
            self.assertEqual(report["summary"]["judgments"]["risk"], 1)
            self.assertFalse(report["diagnostics"])
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_literal_assignment_and_unshadowed_print_before_nested_loop(self):
        call, results = self.analyze(PREFIX + '        label = "checking"\n        print("entry", entry)\n' + NESTED)
        self.assertEqual(self.behavior(results)["status"], "risk")
        self.assertEqual(call["downstream"][0]["guard_status"], "no_recognized_guard")

    def test_unprotected_nested_loop_in_direct_root_guard_still_risk(self):
        source = ('from pathlib import Path\ndef inspect():\n    root = Path("inbox")\n'
                  '    for entry in root.glob("**"):\n        if root.is_dir():\n'
                  '            for child in entry.iterdir():\n                pass\n')
        call, results = self.analyze(source, 'root.glob("**")')
        self.assertEqual(self.behavior(results)["status"], "risk")
        self.assertEqual(call["downstream"][0]["guard_status"], "other_object_is_dir")

    def test_guarded_nested_loop_does_not_expand_exclusion(self):
        call, results = self.assert_unknown(PREFIX + '        if entry.is_dir():\n'
                                            '            for child in entry.iterdir():\n                pass\n')
        self.assertEqual(call["downstream"][0]["guard_status"], "same_object_is_dir")
        self.assertFalse(call["loop_body_supported"])
        self.assertEqual(self.behavior(results)["status"], "unknown")

    def test_rebound_or_inconsistent_branch_breaks_lineage(self):
        for prefix in ('        entry = other\n',
                       '        entry = Path("another")\n',
                       '        if flag:\n            entry = other\n'):
            with self.subTest(prefix=prefix):
                call, _ = self.assert_unknown(PREFIX + prefix + NESTED)
                self.assertEqual(call["downstream"], [])

    def test_opaque_calls_before_iteration_abstain(self):
        for prelude in ('        callback(entry)\n',
                        '        result = callback(entry)\n',
                        '        print(callback(entry))\n',
                        '        print(entry, file=destination)\n'):
            with self.subTest(prelude=prelude):
                call, _ = self.assert_unknown(PREFIX + prelude + NESTED)
                self.assertEqual(call["downstream"][0]["guard_status"], "unknown")

    def test_shadowed_print_is_not_a_transparent_prelude(self):
        for source in (PREFIX.replace("inspect()", "inspect(print)") + '        print(entry)\n' + NESTED,
                       'print = opaque\n' + PREFIX + '        print(entry)\n' + NESTED,
                       PREFIX + '        print = opaque\n        print(entry)\n' + NESTED):
            with self.subTest(source=source):
                call, _ = self.assert_unknown(source)
                self.assertEqual(call["downstream"][0]["guard_status"], "unknown")

    def test_shadowed_list_cannot_establish_guarded_exclusion(self):
        source = PREFIX.replace("inspect()", "inspect(list)") + (
            '        if entry.is_dir():\n            list(entry.iterdir())\n')
        call, results = self.assert_unknown(source)
        self.assertFalse(call["loop_body_supported"])
        self.assertEqual(self.behavior(results)["status"], "unknown")

    def test_branch_or_prior_control_flow_abstains(self):
        for prelude in ('        if flag:\n            print(entry)\n',
                        '        if flag:\n            continue\n',
                        '        for ignored in unknown_iterable:\n            pass\n'):
            with self.subTest(prelude=prelude):
                call, _ = self.assert_unknown(PREFIX + prelude + NESTED)
                self.assertEqual(call["downstream"][0]["guard_status"], "unknown")

    def test_or_guard_and_opaque_after_same_guard_abstain(self):
        for body in ('        if entry.is_dir() or flag:\n            for child in entry.iterdir():\n                pass\n',
                     '        if entry.is_dir():\n            callback(entry)\n            for child in entry.iterdir():\n                pass\n'):
            with self.subTest(body=body):
                call, _ = self.assert_unknown(PREFIX + body)
                self.assertEqual(call["downstream"][0]["guard_status"], "unknown")

    def test_dynamic_dispatch_and_constructor_shadowing_abstain(self):
        call, _ = self.assert_unknown(PREFIX + '        for child in getattr(entry, method)():\n            pass\n')
        self.assertEqual(call["downstream"], [])
        call, _ = self.assert_unknown(PREFIX.replace("inspect()", "inspect(Path)") + NESTED)
        self.assertIsNone(call["api"])
        self.assertEqual(call["downstream"], [])

    def test_unmodeled_control_flow_and_conditional_expression_not_safe(self):
        for body in ('        try:\n            for child in entry.iterdir():\n                pass\n        except OSError:\n            pass\n',
                     '        flag and entry.iterdir()\n'):
            with self.subTest(body=body):
                self.assert_unknown(PREFIX + body)

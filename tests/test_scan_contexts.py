import tempfile
import unittest
from pathlib import Path

from scanner import scan_calls, scan_call_contexts


FIXTURES = Path(__file__).parent / "fixtures"


class TestScanContexts(unittest.TestCase):
    def setUp(self):
        self.path = FIXTURES / "scan_context_sample.py"
        self.records = scan_call_contexts(self.path)
        self.lines = self.path.read_text(encoding="utf-8").splitlines()

    def call_in(self, function, expression):
        start = next(i for i, line in enumerate(self.lines, 1) if line.startswith(f"def {function}("))
        end = next((i for i, line in enumerate(self.lines, 1)
                    if i > start and line.startswith("def ")), len(self.lines) + 1)
        matches = [r for r in self.records if start < r["line"] < end and r["expression"] == expression]
        self.assertEqual(len(matches), 1, (function, expression))
        return matches[0]

    def test_legacy_projection_and_exact_source_locations(self):
        self.assertEqual(scan_calls(self.path), [
            {k: r[k] for k in ("file", "line", "expression", "api")} for r in self.records
        ])
        record = self.call_in("guarded", 'root.glob("**")')
        self.assertEqual(record["api"], "pathlib.Path.glob")
        self.assertEqual(record["file"], str(self.path))
        self.assertEqual(self.lines[record["line"] - 1][record["column_utf8"]:record["end_column_utf8"]], record["expression"])
        self.assertEqual(record["loop_target"], "p")

    def test_same_object_guard_and_wrong_object_guard(self):
        paired = [
            ("guarded", "same_object_is_dir", "p.is_dir()"),
            ("wrong_guard", "other_object_is_dir", "root.is_dir()"),
        ]
        for function, status, guard in paired:
            with self.subTest(function=function):
                record = self.call_in(function, 'root.glob("**")')
                self.assertEqual(record["pattern"], "**")
                self.assertEqual(record["context_status"], "direct_loop_partial")
                self.assertEqual(len(record["downstream"]), 1)
                use = record["downstream"][0]
                self.assertEqual(use["expression"], "p.iterdir()")
                self.assertEqual(use["guard_status"], status)
                self.assertEqual(use["guards"][0]["expression"], guard)
                self.assertEqual(use["api"], "pathlib.Path.iterdir")

    def test_unguarded_and_directory_only_are_separate_facts(self):
        for func, pattern in [("unguarded", "**"), ("directory_only", "**/")]:
            record = self.call_in(func, f'root.glob("{pattern}")')
            self.assertTrue(record["pattern_known"])
            self.assertEqual(record["pattern"], pattern)
            self.assertEqual(record["downstream"][0]["guard_status"], "no_recognized_guard")

    def test_known_api_unknown_pattern_distinguished_from_unknown_receiver(self):
        known = self.call_in("unknown_pattern", "root.glob(pattern)")
        self.assertEqual(known["api"], "pathlib.Path.glob")
        self.assertIsNone(known["pattern"])
        self.assertFalse(known["pattern_known"])
        self.assertEqual(len(known["downstream"]), 1)
        unknown = self.call_in("unknown_receiver", 'root.glob("**")')
        self.assertIsNone(unknown["api"])
        self.assertEqual(unknown["api_resolution"], "unknown")

    def test_simple_aliases_keyword_and_dynamic_kwargs(self):
        for expression, pattern in [
            ('other.glob(pattern="**")', "**"),
            ('pl.Path(".").glob("*.txt")', "*.txt"),
            ('P(".").glob(**kwargs)', None),
        ]:
            with self.subTest(expression=expression):
                record = self.call_in("aliases", expression)
                self.assertEqual(record["api"], "pathlib.Path.glob")
                self.assertEqual(record["pattern"], pattern)

    def test_rebinding_branches_and_scope_shadowing(self):
        for func, expr in [
            ("rebound", 'value.glob("rebound")'),
            ("branch_conflict", 'value.glob("conflict")'),
            ("shadowed", 'P(".").glob("parameter_shadow")'),
            ("local_late_shadow", 'P(".").glob("late_shadow")'),
            ("nested_scope", 'local.glob("closure")'),
        ]:
            with self.subTest(func=func):
                self.assertIsNone(self.call_in(func, expr)["api"])
        self.assertEqual(self.call_in("branch_agreement", 'alias.glob("agreed")')["api"],
                         "pathlib.Path.glob")

    def test_global_rebinding_after_function_definition_is_unknown(self):
        records = scan_call_contexts(FIXTURES / "scan_global_rebinding.py")
        call = next(r for r in records if r["expression"] == 'P(".").glob("global_rebound")')
        self.assertIsNone(call["api"])
        mutated = next(r for r in records if r["expression"] == 'Q(".").glob("global_mutated_by_call")')
        self.assertIsNone(mutated["api"])

    def test_dynamic_and_non_path_same_name(self):
        self.assertIsNone(self.call_in("dynamic", 'getattr(root, method)("**")')["api"])
        self.assertEqual(self.call_in("dynamic", 'std_glob.glob("**")')["api"], "glob.glob")
        non_path = self.call_in("dynamic", '"not_path".glob("**")')
        self.assertIsNone(non_path["api"])
        self.assertEqual(non_path["api_resolution"], "known_non_path_receiver")
        records = scan_call_contexts(FIXTURES / "scan_dynamic_mutation.py")
        call = next(r for r in records if r["expression"] == 'root.glob("**")')
        self.assertIsNone(call["api"])

    def test_guard_is_not_carried_to_rebound_result_or_complex_control(self):
        record = self.call_in("rebound_result", 'root.glob("**")')
        self.assertEqual(record["downstream"], [])
        self.assertEqual(record["context_status"], "direct_loop_partial")
        for func in ("complex_guard", "early_continue"):
            with self.subTest(func=func):
                record = self.call_in(func, 'root.glob("**")')
                self.assertEqual(record["downstream"][0]["guard_status"], "unknown")

    def test_missing_file_reports_error(self):
        with self.assertRaises(FileNotFoundError):
            scan_call_contexts(FIXTURES / "does_not_exist.py")

    def test_scanner_does_not_execute_source_and_reports_invalid_syntax(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.py"
            path.write_text('from pathlib import Path\nPath(".").glob("**")\nraise RuntimeError("must not execute")\n', encoding="utf-8")
            records = scan_call_contexts(path)
            glob_call = next(r for r in records if r["expression"] == 'Path(".").glob("**")')
            self.assertEqual(glob_call["api"], "pathlib.Path.glob")
            path.write_text("def broken(:\n", encoding="utf-8")
            with self.assertRaises(SyntaxError):
                scan_call_contexts(path)

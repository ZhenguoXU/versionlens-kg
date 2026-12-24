"""Regression checks for the package and the original P0 interface."""
import copy
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from scripts.check_project import compare_baseline, verify_snapshot, verify_public_snapshot
from versionlens_kg.paths import catalogue_path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "p0"


class TestPackageEntry(unittest.TestCase):
    def test_legacy_imports_resolve_to_same_module(self):
        for name in ("models", "evidence", "changes", "scanner", "assessment", "report", "cli"):
            with self.subTest(module=name):
                self.assertIs(importlib.import_module(name), importlib.import_module(f"versionlens_kg.{name}"))

    def test_package_metadata_matches_module_and_entry(self):
        import versionlens_kg
        metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(metadata["project"]["version"], versionlens_kg.__version__)
        self.assertEqual(metadata["project"]["scripts"]["versionlens"], "versionlens_kg.cli:main")
        self.assertEqual(metadata["project"]["dependencies"], [])

    def test_source_catalogue_paths_are_canonical(self):
        for name in ("path_glob_evidence.json", "change_events.json"):
            self.assertEqual(catalogue_path(name), DATA / name)
        with self.assertRaises(ValueError):
            catalogue_path("../untrusted.json")

    def test_missing_wheel_catalogue_does_not_use_unrelated_data(self):
        cache = ROOT / ".pytest_cache"
        cache.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as directory:
            parent = Path(directory)
            package = parent / "versionlens_kg"
            package.mkdir()
            unrelated = parent / "data" / "p0"
            unrelated.mkdir(parents=True)
            (unrelated / "path_glob_evidence.json").write_text("[]", encoding="utf-8")
            with patch("versionlens_kg.paths._PACKAGE", package):
                actual = catalogue_path("path_glob_evidence.json")
                self.assertEqual(actual, package / "_catalogue" / "path_glob_evidence.json")
                self.assertFalse(actual.exists())

    def test_bundled_catalogue_takes_precedence_over_checkout(self):
        with patch("versionlens_kg.paths._PACKAGE", ROOT / "versionlens_kg"), \
             patch.object(Path, "is_dir", return_value=True):
            self.assertEqual(catalogue_path("change_events.json"),
                             ROOT / "versionlens_kg" / "_catalogue" / "change_events.json")

    def _cli(self, entry, directory, source="3.12", target="3.13", cwd=ROOT, env=None):
        return subprocess.run([sys.executable, "-B", *entry, str(directory),
                               "--source", source, "--target", target],
                              cwd=cwd, env=env, capture_output=True, encoding="utf-8", timeout=60)

    def test_module_entry_matches_legacy_script(self):
        old = self._cli([str(ROOT / "cli.py")], DATA / "controlled_cases")
        new = self._cli(["-m", "versionlens_kg"], DATA / "controlled_cases")
        self.assertEqual(old.returncode, 0, old.stderr)
        self.assertEqual(new.returncode, old.returncode, new.stderr)
        self.assertEqual(json.loads(new.stdout), json.loads(old.stdout))

    def test_module_entry_preserves_unknown_and_error_exit(self):
        old = self._cli([str(ROOT / "cli.py")], DATA / "controlled_cases", target="3.14")
        new = self._cli(["-m", "versionlens_kg"], DATA / "controlled_cases", target="3.14")
        self.assertEqual(new.returncode, 2)
        self.assertEqual(old.returncode, 2)
        self.assertEqual(json.loads(new.stdout), json.loads(old.stdout))
        self.assertTrue(json.loads(new.stdout)["diagnostics"])

    def test_source_entry_independent_of_working_directory(self):
        cache = ROOT / ".pytest_cache"
        cache.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as directory:
            env = os.environ.copy()
            env["PYTHONPATH"] = str(ROOT)
            new = self._cli(["-P", "-m", "versionlens_kg"], DATA / "controlled_cases",
                            cwd=directory, env=env)
            self.assertEqual(new.returncode, 0, new.stderr)
            self.assertEqual(json.loads(new.stdout)["catalogue"]["evidence_count"], 7)

    def test_baseline_comparison_rejects_silent_changes(self):
        reference = {"analyzer_python": "3.11.8", "code_sha256": {"old": "old"},
                     "failures": [], "case_count": 40}
        current = {**reference, "code_sha256": {"new": "new"}}
        record = {"analyzer_python": "3.11.8",
                  "only_expected_result_difference": ["code_sha256"],
                  "code_sha256": {"new": "new"}}
        compare_baseline(reference, current, record)
        for key, value in (("case_count", 39), ("code_sha256", {"new": "tampered"}),
                           ("analyzer_python", "3.12.0"), ("failures", ["regression"])):
            with self.subTest(key=key):
                changed = copy.deepcopy(current)
                changed[key] = value
                with self.assertRaises(ValueError):
                    compare_baseline(reference, changed, record)

    def test_pre_packaging_snapshot_matches_its_original_manifest(self):
        record = json.loads((DATA / "packaging_regression.json").read_text(encoding="utf-8"))
        if os.environ.get("VERSIONLENS_PUBLIC_ONLY") == "1" or not (ROOT / record["accepted_pre_packaging_archive"]).is_file():
            self.skipTest("complete pre-packaging archive is withheld from the public checkout")
        self.assertEqual(verify_snapshot(record), 79)

    def test_public_original_baseline_subset(self):
        record = json.loads((DATA / "packaging_regression.json").read_text(encoding="utf-8"))
        self.assertEqual(verify_public_snapshot(record), 53)


if __name__ == "__main__":
    unittest.main()

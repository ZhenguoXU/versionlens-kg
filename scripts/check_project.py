"""Dependency-free local/CI gate for the accepted P0 research baseline."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "p0"


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def compare_baseline(reference: dict, current: dict, record: dict) -> None:
    """Only the explicitly recorded code-fingerprint change is permissible."""
    require(reference.keys() == current.keys(), "baseline output keys changed")
    require(record["only_expected_result_difference"] == ["code_sha256"],
            "unexpected baseline comparison policy")
    require(current["analyzer_python"] == record["analyzer_python"],
            "baseline reproduction requires the recorded analyzer Python version")
    differences = [key for key in reference if reference[key] != current[key]]
    require(differences == ["code_sha256"], f"unexpected baseline differences: {differences}")
    require(current["code_sha256"] == record["code_sha256"], "current engine fingerprints changed")
    require(not current["failures"], "controlled development regression failed")


def verify_snapshot(record: dict) -> int:
    """Check the complete pre-packaging archive against its embedded manifest, without extraction."""
    archive = ROOT / record["accepted_pre_packaging_archive"]
    require(digest(archive.read_bytes()) == record["archive_sha256"], "historical archive hash mismatch")
    manifest_name = "data/p0/worktree_manifest.json"
    with ZipFile(archive) as zipped:
        manifest_raw = zipped.read(manifest_name)
        require(digest(manifest_raw) == record["archived_manifest_sha256"], "archived manifest hash mismatch")
        manifest = json.loads(manifest_raw)
        expected = {item["path"]: item for item in manifest["files"]}
        names = zipped.namelist()
        require(len(names) == len(set(names)) == record["archive_file_count"],
                "archive file count or duplicate entry mismatch")
        require(set(names) == set(expected) | {manifest_name}, "archive members mismatch")
        for name, item in expected.items():
            raw = zipped.read(name)
            require(len(raw) == item["size_bytes"] and digest(raw) == item["sha256"],
                    f"archived file mismatch: {name}")
    return len(names)


def verify_public_snapshot(record: dict) -> int:
    """Verify the explicitly reviewed subset needed to reproduce the old baseline."""
    subset = record["public_baseline_subset"]
    archive = ROOT / subset["path"]
    require(digest(archive.read_bytes()) == subset["sha256"], "public baseline archive hash mismatch")
    with ZipFile(archive) as zipped:
        manifest = json.loads(zipped.read("PUBLIC_BASELINE_MANIFEST.json"))
        require(manifest["source_manifest_sha256"] == record["archived_manifest_sha256"]
                and manifest["source_archive_sha256"] == record["archive_sha256"],
                "public subset provenance mismatch")
        expected = {item["path"]: item for item in manifest["files"]}
        original = json.loads(zipped.read("data/p0/baseline_result.json"))
        allowed = set(original["code_sha256"]) | {
            "data/p0/baseline_result.json", "data/p0/controlled_gold.json",
            "data/p0/path_glob_evidence.json", "data/p0/change_events.json",
        }
        gold = json.loads(zipped.read("data/p0/controlled_gold.json"))
        allowed |= {"data/p0/" + case["file"] for case in gold["cases"]}
        require(set(expected) == allowed and len(expected) == manifest["file_count"],
                "public subset includes unexpected or missing files")
        names = zipped.namelist()
        require(len(names) == len(set(names)) == subset["members"], "public subset member count mismatch")
        require(set(names) == allowed | {"PUBLIC_BASELINE_MANIFEST.json"}, "public subset members mismatch")
        for name, item in expected.items():
            raw = zipped.read(name)
            require(len(raw) == item["size_bytes"] and digest(raw) == item["sha256"],
                    f"public subset file mismatch: {name}")
        require(digest(zipped.read("data/p0/baseline_result.json")) == record["reference_baseline_sha256"],
                "public subset original baseline mismatch")
        for name, expected_digest in original["code_sha256"].items():
            require(digest(zipped.read(name)) == expected_digest, f"original code mismatch: {name}")
    return len(names)


def run(*args: str, capture: bool = False, env: dict | None = None) -> subprocess.CompletedProcess:
    result = subprocess.run([sys.executable, "-B", *args], cwd=ROOT,
                            capture_output=capture, encoding="utf-8" if capture else None,
                            env=env, timeout=180)
    if result.returncode:
        if capture:
            print(result.stdout, result.stderr, file=sys.stderr)
        raise RuntimeError(f"{' '.join(args)} exited {result.returncode}")
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-only", action="store_true",
                        help="Verify public baseline subset; skip withheld original-report tests explicitly")
    args = parser.parse_args(argv)
    try:
        record = json.loads((DATA / "packaging_regression.json").read_text(encoding="utf-8"))
        original_raw = (ROOT / record["reference_baseline"]).read_bytes()
        require(digest(original_raw) == record["reference_baseline_sha256"],
                "original baseline hash mismatch")
        public_count = verify_public_snapshot(record)
        print(f"Public original-baseline subset: {public_count} archive members verified", flush=True)
        env = os.environ.copy()
        env.pop("VERSIONLENS_PUBLIC_ONLY", None)
        if args.public_only:
            env["VERSIONLENS_PUBLIC_ONLY"] = "1"
            print("Public-only scope: full local archive and raw real report intentionally not checked.", flush=True)
        else:
            count = verify_snapshot(record)
            print(f"Accepted pre-packaging snapshot: {count} archive members verified", flush=True)
        run("-m", "unittest", "discover", "-s", "tests", "-v", env=env)
        current = json.loads(run("evaluate_p0.py", capture=True).stdout)
        compare_baseline(json.loads(original_raw), current, record)
        print(f"P0 baseline: {current['case_count']} development cases, all evaluation fields unchanged; "
              "recorded code fingerprints match", flush=True)
        if not args.public_only:
            retained = json.loads(run("verify_real_case.py", capture=True).stdout)
            require(retained["status"] == "verified_retained_record", "retained report verification failed")
            print("Retained real case:", json.dumps(retained["report_check"], sort_keys=True), flush=True)
        scope = "Public-only" if args.public_only else "Full local"
        print(f"{scope} P0 engineering gate passed. No external repository or paired-runtime execution.", flush=True)
        return 0
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"Engineering gate failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

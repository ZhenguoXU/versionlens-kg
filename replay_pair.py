"""Compare the same fixed fixture under explicitly supplied CPython 3.12 and 3.13.

No interpreter download, installation, or inspected-repository code execution.
Only this project's trusted probe is executed; fixture files are never modified.
"""
import argparse
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

TREE = Path(__file__).resolve().parent / "data" / "p0" / "replay_tree"


def probe(expected_version):
    actual = f"{sys.version_info.major}.{sys.version_info.minor}"
    if actual != expected_version or sys.implementation.name != "cpython":
        raise ValueError(f"Expected CPython {expected_version}, found {sys.implementation.name} {actual}")
    if set(p.relative_to(TREE).as_posix() for p in TREE.rglob("*")) != {
        "sentinel.txt", "assets", "assets/nested.txt",
    } or not (TREE / "sentinel.txt").is_file() or not (TREE / "assets/nested.txt").is_file():
        raise ValueError("fixed replay tree differs from expected fixture")
    if any(p.is_symlink() for p in TREE.rglob("*")):
        raise ValueError("replay tree must not contain symlinks")
    observations = {}
    for pattern in ("**", "**/", "assets/**", "assets/**/", "**/*.txt"):
        matches = sorted(TREE.glob(pattern), key=lambda p: p.relative_to(TREE).as_posix())
        matched = [p.relative_to(TREE).as_posix() for p in matches]
        unguarded, guarded, root_guarded = [], [], []
        for p in matches:
            rel = p.relative_to(TREE).as_posix()
            for bucket, allowed in ((unguarded, True), (guarded, p.is_dir()), (root_guarded, TREE.is_dir())):
                if not allowed:
                    continue
                try:
                    list(p.iterdir())  # materialize, not merely construct iterator
                except OSError as error:
                    bucket.append({"path": rel, "exception": type(error).__name__})
        observations[pattern] = {
            "matches": matched, "regular_file_sentinel": "sentinel.txt" in matched,
            "nested_file_sentinel": "assets/nested.txt" in matched,
            "unguarded_errors": unguarded, "same_result_guard_errors": guarded,
            "root_guard_errors": root_guarded,
        }
    return {"python": sys.version, "version": actual, "implementation": sys.implementation.name,
            "platform": sys.platform, "path_separator": os.sep,
            "signature": str(inspect.signature(Path.glob)), "patterns": observations}


def compare(a, b):
    errors = []
    for result, new in ((a, False), (b, True)):
        expected = "(self, pattern, *, case_sensitive=None" + (", recurse_symlinks=False)" if new else ")")
        if result["signature"] != expected:
            errors.append(f"{result['version']}: signature differs")
        for pattern, sentinel in (("**", "sentinel.txt"), ("assets/**", "assets/nested.txt")):
            p = result["patterns"][pattern]
            if (sentinel in p["matches"]) != new:
                errors.append(f"{result['version']}: {pattern} sentinel membership differs")
            for key in ("unguarded_errors", "root_guard_errors"):
                if any(x["path"] == sentinel for x in p[key]) != new:
                    errors.append(f"{result['version']}: {pattern} {key} differs")
            if p["same_result_guard_errors"]:
                errors.append(f"{result['version']}: {pattern} guarded errors")
        for pattern in ("**/", "assets/**/"):
            p = result["patterns"][pattern]
            if p["regular_file_sentinel"] or p["nested_file_sentinel"] or p["unguarded_errors"]:
                errors.append(f"{result['version']}: {pattern} directory-only check failed")
    if a["platform"] != b["platform"] or a["path_separator"] != b["path_separator"]:
        errors.append("Interpreter platforms differ; not a matched-platform replay.")
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--python312", help="Explicit path to existing CPython 3.12 executable")
    parser.add_argument("--python313", help="Explicit path to existing CPython 3.13 executable")
    parser.add_argument("--probe", choices=["3.12", "3.13"], help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.probe:
        try:
            print(json.dumps(probe(args.probe)))
            return 0
        except (ValueError, OSError) as error:
            print(json.dumps({"status": "not_verified", "error": str(error)}))
            return 2
    if not args.python312 or not args.python313:
        parser.error("supply both existing interpreter paths; no automatic installation")
    results = {}
    for version, executable in (("3.12", args.python312), ("3.13", args.python313)):
        try:
            path = Path(executable).resolve(strict=True)
            if not path.is_file():
                raise ValueError("interpreter path is not a file")
            child = subprocess.run([str(path), "-I", "-B", str(Path(__file__).resolve()), "--probe", version],
                                   capture_output=True, text=True, encoding="utf-8", timeout=60)
            if child.returncode:
                results[version] = {"status": "not_verified", "output": child.stdout.strip(),
                                    "returncode": child.returncode}
            else:
                data = json.loads(child.stdout)
                if data.get("version") != version or data.get("implementation") != "cpython":
                    raise ValueError("interpreter identity mismatch")
                results[version] = data
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            results[version] = {"status": "not_verified", "error": str(error)}
    if any(r.get("status") == "not_verified" for r in results.values()):
        output = {"status": "not_verified", "runs": results, "comparison": None}
        code = 2
    else:
        errors = compare(results["3.12"], results["3.13"])
        output = {"status": "failed" if errors else "verified", "runs": results, "comparison": errors}
        code = int(bool(errors))
    print(json.dumps(output, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())

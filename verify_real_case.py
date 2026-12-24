"""Verify a retained P0 real-source report and optionally existing local inputs.

Never downloads, extracts, scans, imports or executes the candidate repository.
This checks correspondence and integrity, not repository-wide migration safety.
"""
import argparse
import hashlib
import json
import ntpath
import os
import stat
from collections import Counter
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

from changes import load_change_events
from evidence import load_evidence

DEFAULT_RECORD_DIR = Path(__file__).resolve().parent / "data" / "p0" / "real_case_musicorganizer"


def stream_sha256(stream):
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def file_sha256(path):
    with Path(path).open("rb") as stream:
        return stream_sha256(stream)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def relative_name(name):
    require(isinstance(name, str) and bool(name) and "\\" not in name
            and not ntpath.splitdrive(name)[0], "invalid relative file name")
    path = PurePosixPath(name)
    require(not path.is_absolute() and ".." not in path.parts and path.as_posix() == name
            and name != ".", "invalid relative file name")
    return name


def file_index(records):
    require(isinstance(records, list) and bool(records), "missing source file hashes")
    index = {}
    for entry in records:
        name = relative_name(entry["path"])
        require(name not in index, "duplicate source path")
        require(type(entry["size_bytes"]) is int and entry["size_bytes"] >= 0
                and isinstance(entry["sha256"], str)
                and len(entry["sha256"]) == 64
                and all(c in "0123456789abcdef" for c in entry["sha256"]), "invalid source digest")
        index[name] = (entry["sha256"], entry["size_bytes"])
    return index


def _blocked(path):
    info = path.lstat()
    return (stat.S_ISLNK(info.st_mode)
            or bool(getattr(info, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)))


def verify_source(root, expected):
    root = Path(root)
    require(not _blocked(root) and root.is_dir(), "source root must be a real directory")
    root = root.resolve(strict=True)
    actual = {}

    def onerror(error):
        raise error

    for folder, dirs, files in os.walk(root, followlinks=False, onerror=onerror):
        for name in dirs + files:
            path = Path(folder) / name
            require(not _blocked(path) and path.resolve().is_relative_to(root),
                    "linked or outside source member")
        for name in files:
            path = Path(folder) / name
            require(stat.S_ISREG(path.lstat().st_mode), "non-regular source member")
            rel = path.relative_to(root).as_posix()
            require(rel in expected, f"unexpected extracted file: {rel}")
            actual[rel] = (file_sha256(path), path.stat().st_size)
    require(actual == expected, "source file inventory or SHA-256 mismatch")
    return len(actual)


def verify_archive(path, metadata, expected):
    path = Path(path)
    require(path.stat().st_size == metadata["size_bytes"] and file_sha256(path) == metadata["sha256"],
            "archive size or SHA-256 mismatch")
    prefix = relative_name(metadata["archive_root"])
    require("/" not in prefix, "archive must declare exactly one root component")
    actual = {}
    with ZipFile(path) as archive:
        require(archive.comment.decode("ascii") == metadata["zip_comment"], "archive commit comment mismatch")
        for member in archive.infolist():
            name = relative_name(member.filename.rstrip("/"))
            require(name == prefix or name.startswith(prefix + "/"), "archive member outside declared root")
            require(not stat.S_ISLNK(member.external_attr >> 16), "linked archive member")
            if member.is_dir():
                continue
            rel = name[len(prefix)+1:]
            require(rel in expected and rel not in actual, "unexpected or duplicate archive member")
            require(member.file_size == expected[rel][1], "archive member size mismatch")
            with archive.open(member, "r") as stream:
                actual[rel] = (stream_sha256(stream), member.file_size)
    require(actual == expected, "archive member inventory or SHA-256 mismatch")
    return len(actual)


def verify_report(report, record):
    """Cross-check report metadata, scoped positive, catalogue roles and coverage."""
    expected = file_index(record["source_files"])
    owner = record["owner_scan"]
    require((report["source_version"], report["target_version"], report["analyzer_python"])
            == (owner["source_version"], owner["target_version"], owner["analyzer_python"]),
            "version mismatch")
    require(report["scope"]["read_only"] is True and report["scope"]["file_paths"] == "repository-relative",
            "report scope mismatch")
    require(report["summary"] == owner["report_summary"]
            and report["diagnostics"] == owner["report_diagnostics"], "summary or diagnostic mismatch")
    discovered = [relative_name(f["file"]) for f in report["files"]]
    require(len(discovered) == owner["python_files_discovered"]
            and len(discovered) == len(set(discovered))
            and set(discovered) == {p for p in expected if p.lower().endswith(".py")},
            "Python-file inventory mismatch")
    counts = Counter(j["status"] for j in report["judgments"])
    require(set(counts) <= {"risk", "not_impacted", "unknown"}
            and all(counts[k] == v for k, v in report["summary"]["judgments"].items()), "status counts mismatch")
    scanned = [f for f in report["files"] if f["status"] == "scanned"]
    require(len(scanned) == report["summary"]["files_scanned"], "scanned file count mismatch")
    inventory = report["summary"]["call_inventory"]
    require(sum(f["call_count"] for f in scanned) == inventory["total_syntactic_calls"]
            == sum(inventory[k] for k in ("confirmed_target_calls", "resolved_other_api_calls",
                                         "identity_unresolved_calls")), "call inventory mismatch")
    per_file = Counter()
    for j in report["judgments"]:
        name = relative_name(j["location"]["file"])
        require(name in discovered, "judgment outside source inventory")
        per_file[name] += 1
    require(all(per_file[f["file"]] == f["judgment_count"] for f in scanned)
            and not any(per_file[f["file"]] for f in report["files"] if f["status"] != "scanned"),
            "per-file judgment count mismatch")

    annotation = record["manual_annotation"]
    targets = [j for j in report["judgments"] if j["api"] == annotation["expected_api"]]
    require(len(targets) == 2 and inventory["confirmed_target_calls"] == 1, "target count mismatch")
    evidence = load_evidence()
    events = load_change_events(evidence=evidence)
    indexed = {e["evidence_id"]: e for e in evidence}
    event_index = {e["change_id"]: e for e in events}
    require(report["catalogue"] == {"validated": True, "event_count": len(events),
                                    "evidence_count": len(evidence)}, "catalogue count mismatch")
    require({j["change_id"] for j in targets} == set(annotation["expected_change_ids"]),
            "target event IDs mismatch")
    for j in targets:
        kind = j["change_type"]
        require(kind in ("signature", "behavior") and
                j["status"] == annotation[f"expected_{kind}_status"] and
                j["location"] == annotation["location"] and j["expression"] == annotation["expression"],
                "target annotation mismatch")
        ctx = j["context"]
        require(ctx["pattern"] == annotation["expected_pattern"] and ctx["pattern_known"] is True
                and ctx["context_status"] == annotation["context_status"]
                and ctx["loop_body_supported"] is annotation["loop_body_supported"]
                and ctx["downstream"] == [annotation["downstream"]], "context mismatch")
        expected_reason = dict(zip(annotation["expected_change_ids"], annotation["expected_reason_codes"]))[j["change_id"]]
        require(j["reason_code"] == expected_reason, "target reason mismatch")
        event = event_index[j["change_id"]]
        require(all(j[k] == event[k] for k in
                    ("api", "source_version", "target_version", "change_type", "trigger", "before", "after")),
                "judgment event fields mismatch")
        roles = {(role, eid) for role, ids in event["evidence_roles"].items() for eid in ids}
        refs = j["evidence"]
        actual_roles = {(ref["role"], ref["evidence_id"]) for ref in refs}
        require(actual_roles == roles and len(refs) == len(roles), "evidence role mismatch")
        require(all({k:v for k,v in ref.items() if k != "role"} == indexed.get(ref["evidence_id"])
                    for ref in refs), "evidence metadata mismatch")
        ids = {ref["evidence_id"] for ref in refs}
        require(any(set(group) <= ids for group in annotation["sufficient_evidence_sets_by_event"][kind]),
                "expected sufficient supporting references absent")
    return {"files_discovered": len(discovered), "files_scanned": len(scanned),
            "diagnostics": len(report["diagnostics"]), "confirmed_targets": inventory["confirmed_target_calls"],
            "judgments": dict(report["summary"]["judgments"])}


def verify_record(record_dir=DEFAULT_RECORD_DIR, *, archive=None, source=None, owner_report=None):
    directory = Path(record_dir)
    record = json.loads((directory / "record.json").read_text(encoding="utf-8"))
    metadata = record["report"]
    path = directory / relative_name(metadata["file"])
    digest = file_sha256(path)
    require(path.stat().st_size == metadata["size_bytes"]
            and digest == metadata["saved_report_sha256"]
            and digest == metadata["raw_owner_report_sha256"]
            and metadata["byte_identical_to_owner_report"] is True
            and metadata["redaction_count"] == 0, "retained report hash mismatch")
    report = json.loads(path.read_text(encoding="utf-8-sig"))
    result = {"status": "verified_retained_record", "case_id": record["case_id"],
              "report_sha256": digest, "report_check": verify_report(report, record),
              "archive_check": "not_checked", "source_check": "not_checked",
              "owner_report_check": "not_checked",
              "scope": "Integrity and retained-report consistency only; no candidate execution or rescan."}
    expected = file_index(record["source_files"])
    require(len(expected) == record["source_integrity"]["file_count"]
            and record["archive"]["zip_comment"] == record["commit"], "record identity mismatch")
    if archive is not None:
        result["archive_check"] = {"verified_files": verify_archive(archive, record["archive"], expected)}
    if source is not None:
        result["source_check"] = {"verified_files": verify_source(source, expected)}
    if owner_report is not None:
        require(file_sha256(owner_report) == digest, "owner original report hash mismatch")
        result["owner_report_check"] = "byte_identical"
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record-dir", default=DEFAULT_RECORD_DIR)
    parser.add_argument("--archive", help="Existing snapshot ZIP path (optional, no extraction)")
    parser.add_argument("--source", help="Existing extracted source root (optional)")
    parser.add_argument("--owner-report", help="Existing original JSON path (optional)")
    args = parser.parse_args(argv)
    try:
        result = verify_record(args.record_dir, archive=args.archive, source=args.source,
                               owner_report=args.owner_report)
    except (ValueError, OSError, KeyError, TypeError, UnicodeError, BadZipFile) as error:
        print(json.dumps({"status": "verification_failed", "reason": str(error)}, ensure_ascii=True))
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

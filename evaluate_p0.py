"""Reproducible controlled P0 baseline; annotations never enter the analyzer."""
import hashlib
import json
from collections import Counter
from pathlib import Path

from assessment import combine_status
from changes import DEFAULT_CHANGE_PATH
from evidence import DEFAULT_EVIDENCE_PATH, load_evidence
from report import build_report

DATA = Path(__file__).parent / "data" / "p0"
LABELS = ("risk", "not_impacted", "unknown")


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summarize(rows, label_key):
    matrix = {true: {pred: 0 for pred in LABELS} for true in LABELS}
    for row in rows:
        matrix[row["expected"]][row[label_key]] += 1
    n = len(rows)
    covered = sum(row[label_key] != "unknown" for row in rows)
    return {
        "count": n, "accuracy": sum(row["expected"] == row[label_key] for row in rows) / n,
        "judgment_coverage": covered / n,
        "wrong_non_unknown": sum(row[label_key] != "unknown" and row[label_key] != row["expected"] for row in rows),
        "false_safe": sum(row[label_key] == "not_impacted" and row["expected"] != "not_impacted" for row in rows),
        "confusion": matrix,
    }


def evaluate():
    labels = DATA / "controlled_gold.json"
    gold = json.loads(labels.read_text(encoding="utf-8"))
    cases = gold["cases"]
    if not 30 <= len(cases) <= 50 or len({c["case_id"] for c in cases}) != len(cases):
        raise ValueError("invalid controlled case count or duplicate case id")
    # The analyzer sees the source directory, version pair and catalogue only.
    report = build_report(DATA / "controlled_cases", "3.12", "3.13")
    if report["diagnostics"]:
        raise RuntimeError(f"controlled scan incomplete: {report['diagnostics']}")
    rows = []
    evidence_index = {e["evidence_id"]: e for e in load_evidence()}
    seen_locations = set()
    for case in cases:
        file = Path(case["file"])
        if (file.parts[:1] != ("controlled_cases",) or len(file.parts) != 2
                or case["expected_status"] not in LABELS
                or (case["source_version"], case["target_version"]) != ("3.12", "3.13")):
            raise ValueError(f"invalid case: {case['case_id']}")
        source = DATA / file
        if not source.resolve().is_relative_to((DATA / "controlled_cases").resolve()):
            raise ValueError("case outside controlled directory")
        anchor = (file.as_posix(), case["line"], case["column_utf8"])
        if (anchor in seen_locations or case["partition"] != "development"
                or case["source_sha256"] != sha256(source)):
            raise ValueError(f"invalid or changed source/anchor: {case['case_id']}")
        seen_locations.add(anchor)
        matched = [j for j in report["judgments"]
                   if j["location"]["file"] == file.name
                   and j["location"]["line"] == case["line"]
                   and j["location"]["column_utf8"] == case["column_utf8"]
                   and j["expression"] == case["expression"]]
        if not matched:
            raise RuntimeError(f"annotated call not found: {case['case_id']}")
        events = {j["change_type"]: j["status"] for j in matched if j["change_type"]}
        expected_events = {k: v for k, v in case["expected_events"].items() if v is not None}
        expected_context = case["expected_context"]
        contexts = [{"api": j["api"], **j["context"]} for j in matched]
        api_match = all(c["api"] == expected_context["api"]
                        and c["api_resolution"] == expected_context["api_resolution"] for c in contexts)
        argument_keys = ("arguments", "keywords", "pattern", "pattern_known")
        argument_match = all(all(c[k] == expected_context[k] for k in argument_keys) for c in contexts)
        object_keys = ("receiver", "loop_target", "context_status", "loop_body_supported", "downstream")
        object_guard_match = all(all(c[k] == expected_context[k] for k in object_keys) for c in contexts)
        position_match = all(j["location"]["end_line"] == case["end_line"]
                             and j["location"]["end_column_utf8"] == case["end_column_utf8"]
                             for j in matched)
        evidence_checks = []
        actual_references = {}
        expected_evidence = case["evidence_expectations"]
        for event_type, label in expected_events.items():
            spec = expected_evidence[event_type]
            group = [j for j in matched if j["change_type"] == event_type]
            if len(group) != 1:
                evidence_checks.append(False)
                continue
            j = group[0]
            refs = j["evidence"]
            ids = {e["evidence_id"] for e in refs}
            expected_ids = set(spec["supporting_evidence_ids"])
            sets = spec["sufficient_evidence_sets"]
            # Gold is evaluation-only. Check every referenced record against
            # the independently validated catalogue, not merely ID strings.
            if (not expected_ids or expected_ids - evidence_index.keys()
                    or any(not alt or set(alt) - evidence_index.keys() for alt in sets)
                    or (label != "unknown" and not sets)
                    or (label == "unknown" and sets)):
                raise ValueError(f"invalid evidence annotation: {case['case_id']}")
            metadata_match = all({k: v for k, v in ref.items() if k != "role"}
                                 == evidence_index.get(ref["evidence_id"]) for ref in refs)
            evidence_checks.append(j["change_id"] == spec["change_id"] and metadata_match
                                   and expected_ids <= ids and (not sets or any(set(alt) <= ids for alt in sets)))
            actual_references[event_type] = [{k: ref[k] for k in
                ("role", "evidence_id", "source_url", "doc_version", "applies_to")} for ref in refs]
        if not expected_events:
            evidence_checks.append(not any(j["evidence"] for j in matched))
        evidence_match = all(evidence_checks) and set(expected_evidence) == set(expected_events)
        # Crude comparator: textual API method name + version pair, no context.
        # It intentionally cannot resolve aliases or distinguish same-name APIs.
        name_only = "risk" if ".glob(" in case["expression"] else "unknown"
        rows.append({
            "case_id": case["case_id"], "group_id": case["group_id"],
            "expected": case["expected_status"], "actual": combine_status(matched),
            "expected_events": expected_events, "actual_events": events,
            "event_match": expected_events == events,
            "name_only": name_only, "reasons": [j["reason_code"] for j in matched],
            "file_sha256": sha256(source), "location": matched[0]["location"],
            "api_match": api_match, "argument_match": argument_match,
            "object_guard_match": object_guard_match, "position_match": position_match,
            "evidence_match": evidence_match, "actual_context": contexts[0],
            "actual_references": actual_references,
        })
    check_fields = ("event_match", "api_match", "argument_match", "object_guard_match",
                    "position_match", "evidence_match")
    failures = [r["case_id"] for r in rows
                if r["actual"] != r["expected"] or not all(r[k] for k in check_fields)]
    return {
        "dataset": gold["dataset"], "annotation_scope": gold["annotation_scope"],
        "scope": "Synthetic controlled regression, not held-out research or a two-interpreter run.",
        "source_version": "3.12", "target_version": "3.13",
        "analyzer_python": report["analyzer_python"], "seed": None,
        "gold_sha256": sha256(labels), "evidence_sha256": sha256(DEFAULT_EVIDENCE_PATH),
        "changes_sha256": sha256(DEFAULT_CHANGE_PATH),
        "case_count": len(rows), "groups": dict(Counter(r["group_id"] for r in rows)),
        "semantic_change_events": 2,
        "name_only_baseline": summarize(rows, "name_only"),
        "deterministic_baseline": summarize(rows, "actual"),
        "event_matches": sum(r["event_match"] for r in rows),
        "development_checks": {key: sum(r[key] for r in rows) for key in check_fields},
        "call_inventory": report["summary"]["call_inventory"],
        "source_revision_kind": "local_content_hashes_not_committed_snapshot",
        "code_sha256": {name: sha256(DATA.parent.parent / name)
                        for name in ("versionlens_kg/models.py", "versionlens_kg/evidence.py",
                                     "versionlens_kg/changes.py", "versionlens_kg/scanner.py",
                                     "versionlens_kg/assessment.py", "versionlens_kg/report.py",
                                     "versionlens_kg/cli.py", "versionlens_kg/paths.py",
                                     "versionlens_kg/__init__.py", "versionlens_kg/__main__.py",
                                     "evaluate_p0.py", "models.py", "evidence.py", "changes.py",
                                     "scanner.py", "assessment.py", "report.py", "cli.py")},
        "failures": failures, "cases": rows,
    }


if __name__ == "__main__":
    output = evaluate()
    print(json.dumps(output, indent=2, ensure_ascii=True))
    raise SystemExit(bool(output["failures"]))

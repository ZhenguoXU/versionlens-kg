"""Read a reviewed Git commit only. Never import or run code from the source repository."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
DEFAULT = "9f7759aa94f01d33e84072503d18a77867381951"
STATES = {"risk", "not_impacted", "unknown"}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def snapshot(repo, revision):
    require(re.fullmatch(r"[0-9a-f]{40}", revision), "Use a full, reviewed commit SHA")
    def blob(path, expected=None):
        # No working tree, local reports, shell expansion or executable Python fixtures.
        raw = subprocess.check_output(["git", "--no-optional-locks", "-C", str(repo),
                                       "cat-file", "blob", revision + ":data/p0/" + path])
        digest = hashlib.sha256(raw).hexdigest()
        require(expected is None or digest == expected, "Digest mismatch: " + path)
        return raw.decode("utf-8")

    result = json.loads(blob("baseline_result.json"))
    gold = json.loads(blob("controlled_gold.json", result["gold_sha256"]))
    evidence = json.loads(blob("path_glob_evidence.json", result["evidence_sha256"]))
    require((result["source_version"], result["target_version"]) == ("3.12", "3.13"),
            "Review UI and descriptions for a new version pair")
    records = {}
    for e in evidence:
        key = e["evidence_id"]
        link = urlparse(e["source_url"])
        require(key not in records and link.scheme == "https" and link.netloc == "docs.python.org", key)
        records[key] = dict(version=e["doc_version"], applies=e["applies_to"], url=e["source_url"],
                            checked=e["checked_on"], api=e["api"])
    index = {c["case_id"]: c for c in gold["cases"]}
    require(len(index) == len(gold["cases"]) == len(result["cases"]) == result["case_count"],
            "Mismatched case counts")
    cases = []
    for r in result["cases"]:
        key = r["case_id"]
        c = index.pop(key)
        require(re.fullmatch("[a-z_0-9]+", key) and c["file"] == "controlled_cases/" + key + ".py", key)
        require(c["source_sha256"] == r["file_sha256"] and c["partition"] == "development", key)
        require(c["expected_status"] == r["expected"] and r["actual"] in STATES and r["name_only"] in STATES, key)
        require(c["source_version"] == "3.12" and c["target_version"] == "3.13", key)
        src = blob(c["file"], c["source_sha256"])
        require(c["line"] == r["location"]["line"] and c["expression"] in src.splitlines()[c["line"]-1], key)
        refs = {part: list(dict.fromkeys(e["evidence_id"] for e in entries))
                for part, entries in r["actual_references"].items()}
        require(all(e in records for entries in refs.values() for e in entries), key)
        cases.append(dict(id=key, code=src, line=c["line"], expr=c["expression"], group=c["group_id"],
                          state=r["actual"], expected=r["expected"], simple=r["name_only"],
                          events=r["actual_events"], reasons=list(dict.fromkeys(r["reasons"])), refs=refs))
    for name, col in [("deterministic_baseline","state"), ("name_only_baseline","simple")]:
        metrics = result[name]
        n = len(cases)
        require(sum(c[col] != "unknown" for c in cases)/n == metrics["judgment_coverage"], name)
        require(sum(c[col] == c["expected"] for c in cases)/n == metrics["accuracy"], name)
        require(sum(c[col] != "unknown" and c[col] != c["expected"] for c in cases)
                == metrics["wrong_non_unknown"], name)
    return dict(commit=revision, source="3.12", target="3.13", cases=cases, evidence=records)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--revision", default=DEFAULT)
    args = ap.parse_args()
    data = snapshot(args.repo, args.revision)
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    (HERE / "cases.js").write_text("window.VL_DATA = " + encoded + ";\n", encoding="utf-8", newline="\n")
    print("Cases:", len(data["cases"]), "Evidence:", len(data["evidence"]), "Commit:", args.revision)


if __name__ == "__main__":
    main()

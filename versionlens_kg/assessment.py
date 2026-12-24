"""Deterministic P0 judgments; no inference beyond the two catalogued changes."""
import ast
import re
from dataclasses import dataclass

from .changes import load_change_events, validate_change_events
from .evidence import load_evidence
from .models import validate_version

API = "pathlib.Path.glob"
SUPPORTED_PAIR = ("3.12", "3.13")
TYPES = ("signature", "behavior")
LIMITS = [
    "Only the two catalogued Path.glob changes for Python 3.12 -> 3.13 are assessed.",
    "AST facts assume ordinary stdlib imports and a stable filesystem; no source is executed.",
    "No proof of iterator consumption, reachability, filesystem contents, symlink or permission safety.",
    "No full interprocedural, dynamic dispatch, import resolution or external mutation analysis.",
    "not_impacted excludes only the named mechanism, never all migration or OSError risks.",
]


@dataclass
class Catalogue:
    events: list
    evidence: list

    def __post_init__(self):
        validate_change_events(self.events, self.evidence)
        self.by_type = {e["change_type"]: e for e in self.events}
        self.by_id = {e["evidence_id"]: e for e in self.evidence}

    @classmethod
    def load(cls, evidence_path=None, change_path=None):
        evidence = load_evidence() if evidence_path is None else load_evidence(evidence_path)
        events = (load_change_events(evidence=evidence) if change_path is None
                  else load_change_events(change_path, evidence=evidence))
        return cls(events, evidence)

    def references(self, event):
        refs = []
        for role, ids in event["evidence_roles"].items():
            for eid in ids:
                refs.append({"role": role, **self.by_id[eid]})
        return refs


def pattern_kind(value):
    """Portable, deliberately restricted subset; preserve trailing slash.

    Do not use endswith('**'): item** was invalid in 3.12. Backslash
    semantics depend on platform, so unsupported patterns remain unknown.
    """
    if not isinstance(value, str) or not value or "\\" in value or value.startswith("/"):
        return "unsupported"
    trailing = value.endswith("/")
    parts = (value[:-1] if trailing else value).split("/")
    if any(not part or part in (".", "..") or
           not re.fullmatch(r"[\w.*?-]+", part) or
           ("**" in part and part != "**") for part in parts):
        return "unsupported"
    if trailing:
        return "directory_only"
    return "terminal_recursive" if parts[-1] == "**" else "other_supported"


def _literal_bool_or_none(expression):
    try:
        node = ast.parse(expression, mode="eval").body
        return isinstance(node, ast.Constant) and (node.value is None or type(node.value) is bool)
    except (TypeError, SyntaxError, ValueError):
        return False


def _argument_problem(call):
    keywords = call["keywords"]
    names = [kw["name"] for kw in keywords]
    if "recurse_symlinks" in names:
        return ("source_incompatible",
                "The explicit recurse_symlinks keyword is absent from the 3.12 signature; "
                "this is not a regression caused by upgrading.")
    if (None in names or len(names) != len(set(names))
            or any(name not in {"pattern", "case_sensitive"} for name in names)
            or not call["pattern_known"]):
        return ("dynamic_or_invalid_arguments", "Cannot establish one valid literal pattern and supported keywords.")
    if any(kw["name"] == "case_sensitive" and not _literal_bool_or_none(kw["expression"])
           for kw in keywords):
        return ("dynamic_or_invalid_arguments", "case_sensitive is not a literal bool or None.")
    if pattern_kind(call["pattern"]) == "unsupported":
        return ("unsupported_pattern", "Pattern is outside the portable P0 grammar or invalid in the source version.")
    return None


def _result(call, source, target, status, reason_code, reason, event=None, refs=None, change_type=None):
    return {
        "source_version": source, "target_version": target,
        "location": {k: call[k] for k in ("file", "line", "column_utf8", "end_line", "end_column_utf8")},
        "expression": call["expression"], "api": call["api"],
        "change_id": event["change_id"] if event else None,
        "change_type": event["change_type"] if event else change_type,
        "trigger": event["trigger"] if event else None,
        "before": event["before"] if event else None,
        "after": event["after"] if event else None,
        "status": status, "reason_code": reason_code, "reason": reason,
        "evidence": refs or [],
        "context": {"pattern": call["pattern"], "pattern_known": call["pattern_known"],
                    "receiver": call["receiver"], "arguments": call["arguments"], "keywords": call["keywords"],
                    "api_resolution": call["api_resolution"], "loop_target": call["loop_target"],
                    "context_status": call["context_status"],
                    "loop_body_supported": call.get("loop_body_supported", False),
                    "downstream": call["downstream"]},
        "limitations": LIMITS,
        "test_suggestions": (
            ["Run the same controlled tree on 3.12 and 3.13; check a regular-file sentinel, "
             "directory-only patterns, and materialize iterdir on matches.",
             "Test permissions, filesystem changes and symlinks separately."]
            if change_type == "behavior" or (event and event["change_type"] == "behavior")
            else ["Check the original and target signatures; verify actual argument binding on both interpreters.",
                  "Resolve unknown identities, versions or evidence before inferring safety."]
        ),
    }


def assess_call(call, source_version, target_version, catalogue=None, *, catalogue_error=None, identity_error=None):
    """One result per applicable event; unknown calls remain visible.

    A malformed catalogue is reported as unknown by the caller. A validated
    but incomplete catalogue cannot justify a missing event's exclusion.
    Non-target resolved calls are omitted from judgments and retained in
    the report's inventory. Unknown calls are retained without guessing API.
    """
    validate_version(source_version)
    validate_version(target_version)
    source, target = source_version, target_version
    if call["api"] != API and call["api_resolution"] == "resolved" and not identity_error:
        if call["api"] == "glob.glob":
            return [_result(call, source, target, "unknown", "different_api",
                            "Resolved to glob.glob, not pathlib.Path.glob; outside this catalogue.")]
        return []
    if catalogue_error or catalogue is None:
        return [_result(call, source, target, "unknown", "catalogue_unavailable",
                        catalogue_error or "No validated catalogue available.")]
    if (source, target) != SUPPORTED_PAIR:
        return [_result(call, source, target, "unknown", "unsupported_version_pair",
                        "Only 3.12 -> 3.13 has validated change evidence.")]
    if identity_error or call["api"] != API:
        return [_result(call, source, target, "unknown", "identity_unresolved",
                        identity_error or "The static call is not established as pathlib.Path.glob.")]
    problem = _argument_problem(call)
    results = []
    for kind in TYPES:
        event = catalogue.by_type.get(kind)
        if event is None:
            results.append(_result(call, source, target, "unknown", "missing_change_event",
                                   "Required change event or evidence is not available.", change_type=kind))
            continue
        refs = catalogue.references(event)
        if problem:
            code, reason = problem
            status = "unknown"
        elif kind == "signature":
            status, code, reason = ("not_impacted", "keyword_addition_only",
                                    "This supported source call does not use the newly added keyword; "
                                    "the signature addition alone does not break it.")
        else:
            pattern = pattern_kind(call["pattern"])
            uses = call["downstream"]
            if pattern == "directory_only":
                status, code, reason = ("not_impacted", "directory_only_pattern",
                                        "Trailing slash restricts matches to directories in both versions.")
            elif pattern == "other_supported":
                status, code, reason = ("not_impacted", "not_terminal_recursive",
                                        "No terminal whole-component **; this specific change does not apply.")
            elif any(u["guard_status"] in {"no_recognized_guard", "other_object_is_dir"} for u in uses):
                status, code, reason = ("risk", "non_directory_iterdir",
                                        "A regular file may now be matched and reach iterdir without "
                                        "a proved same-result directory check; consuming it may raise OSError.")
            elif (uses and call.get("loop_body_supported")
                  and all(u["guard_status"] == "same_object_is_dir" for u in uses)):
                status, code, reason = ("not_impacted", "same_object_guard",
                                        "All observed iterdir uses in the restricted loop are directly "
                                        "guarded by the same result's is_dir; excludes only the "
                                        "new regular-file-as-directory risk, assuming no filesystem change.")
            else:
                status, code, reason = ("unknown", "downstream_unproved",
                                        "Terminal recursive behavior changes, but downstream use or "
                                        "protection is incomplete, dynamic, or outside the supported loop.")
        results.append(_result(call, source, target, status, code, reason, event, refs))
    return results


def combine_status(judgments):
    """Combine within one annotated call, not a project-wide safety claim."""
    statuses = {j["status"] for j in judgments}
    if "risk" in statuses:
        return "risk"
    if not statuses or "unknown" in statuses:
        return "unknown"
    return "not_impacted"

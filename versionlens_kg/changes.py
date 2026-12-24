"""Validated change-event catalogue for the bounded Python 3.12 -> 3.13 P0 task."""
import json
from pathlib import Path

from .evidence import load_evidence, _unique_json_object
from .models import validate_api, validate_version, validate_evidence_records


from .paths import catalogue_path


DEFAULT_CHANGE_PATH = catalogue_path("change_events.json")

# Each role requires a specific fact, API and applicable endpoint. A source
# document may describe either endpoint; selection uses applies_to.
_SPECS = {
    "signature": {
        "trigger": {"kind": "keyword_added", "keyword": "recurse_symlinks"},
        "roles": {
            "before": ("pathlib.Path.glob", "glob.signature", "3.12"),
            "after": ("pathlib.Path.glob", "glob.signature", "3.13"),
        },
    },
    "behavior": {
        "trigger": {"kind": "terminal_component", "component": "**", "trailing_separator": False},
        "roles": {
            "before": ("pathlib.Path.glob", "glob.terminal_double_star", "3.12"),
            "signature_before": ("pathlib.Path.glob", "glob.signature", "3.12"),
            "signature_after": ("pathlib.Path.glob", "glob.signature", "3.13"),
            "after": ("pathlib.Path.glob", "glob.terminal_double_star", "3.13"),
            "directory_filter_source": ("pathlib.Path.glob", "glob.trailing_slash", "3.12"),
            "directory_filter_target": ("pathlib.Path.glob", "glob.trailing_slash", "3.13"),
            "downstream": ("pathlib.Path.iterdir", "iterdir.requires_directory", "3.13"),
            "guard": ("pathlib.Path.is_dir", "is_dir.directory_check", "3.13"),
        },
    },
}


def validate_change_events(events, evidence):
    validate_evidence_records(evidence)
    if not isinstance(events, list):
        raise ValueError("change events must be a list")
    indexed = {record["evidence_id"]: record for record in evidence}
    seen = set()
    seen_types = set()
    for i, event in enumerate(events):
        if not isinstance(event, dict):
            raise ValueError(f"event {i} must be a dictionary")
        text_fields = ("change_id", "api", "source_version", "target_version", "change_type", "before", "after")
        if set(event) != {*text_fields, "trigger", "evidence_roles"}:
            raise ValueError(f"event {i}: missing or unexpected event fields")
        for field in text_fields:
            value = event.get(field)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValueError(f"event {i}: {field} must be nonempty text")
        validate_api(event["api"])
        validate_version(event["source_version"])
        validate_version(event["target_version"])
        if (event["api"], event["source_version"], event["target_version"]) != ("pathlib.Path.glob", "3.12", "3.13"):
            raise ValueError(f"event {i}: unsupported API or upgrade direction for P0")
        if event["change_id"] in seen:
            raise ValueError(f"duplicate change_id: {event['change_id']}")
        seen.add(event["change_id"])
        if event["change_type"] in seen_types:
            raise ValueError("duplicate change type in P0 catalogue")
        seen_types.add(event["change_type"])
        spec = _SPECS.get(event["change_type"])
        if spec is None or event.get("trigger") != spec["trigger"]:
            raise ValueError(f"event {i}: unsupported change type or trigger")
        # bool is not an integer in the trigger schema, even though False == 0.
        if event["change_type"] == "behavior" and event["trigger"]["trailing_separator"] is not False:
            raise ValueError(f"event {i}: trailing_separator must be false")
        roles = event.get("evidence_roles")
        if not isinstance(roles, dict) or set(roles) != set(spec["roles"]):
            raise ValueError(f"event {i}: incomplete or unexpected evidence roles")
        for role, (api, fact, version) in spec["roles"].items():
            ids = roles[role]
            if (not isinstance(ids, list) or not ids
                    or any(not isinstance(eid, str) or not eid for eid in ids)
                    or len(ids) != len(set(ids))):
                raise ValueError(f"event {i}: {role} must contain distinct evidence IDs")
            for eid in ids:
                record = indexed.get(eid)
                if (record is None or record["api"] != api or record["fact_id"] != fact
                        or version not in record["applies_to"]):
                    raise ValueError(f"event {i}: evidence {eid} does not satisfy {role}")


def load_change_events(file_path=DEFAULT_CHANGE_PATH, evidence=None):
    if evidence is None:
        evidence = load_evidence()
    events = json.loads(Path(file_path).read_text(encoding="utf-8"), object_pairs_hook=_unique_json_object)
    validate_change_events(events, evidence)
    return events

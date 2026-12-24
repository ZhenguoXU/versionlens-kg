"""Version-aware evidence selection for the deterministic P0 baseline."""
import json
from pathlib import Path

from .models import validate_api, validate_version, validate_selection_records, validate_evidence_records


from .paths import catalogue_path


DEFAULT_EVIDENCE_PATH = catalogue_path("path_glob_evidence.json")


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_evidence(file_path=DEFAULT_EVIDENCE_PATH):
    """Read and validate the full official-source corpus before use."""
    records = json.loads(
        Path(file_path).read_text(encoding="utf-8"),
        object_pairs_hook=_unique_json_object,
    )
    validate_evidence_records(records)
    return records


def select_evidence(records, api, target_version):
    """Return exact API/applicability matches; [] means no available match.

    Invalid input raises ValueError. A valid empty result is not a safety
    judgment. Legacy in-memory screening fixtures need only the original
    three selection fields; production data must enter via load_evidence().
    """
    validate_api(api)
    validate_version(target_version)
    validate_selection_records(records)
    matches = []
    for record in records:
        if record["api"] == api and target_version in record["applies_to"]:
            matches.append(record)
    return matches

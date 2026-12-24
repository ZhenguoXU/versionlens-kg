"""Validation contracts for P0 versioned evidence."""
import re
from datetime import date
from urllib.parse import urlsplit


def validate_api(api):
    if not isinstance(api, str) or not re.fullmatch(
        r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+", api
    ):
        raise ValueError("api must be a dotted, canonical API name")


def validate_version(version):
    # A syntactically valid version need not have evidence in our corpus.
    if not isinstance(version, str) or not re.fullmatch(r"3\.(?:0|[1-9][0-9]*)", version):
        raise ValueError("version must be a Python 3 minor version, e.g. '3.12'")


def validate_selection_records(records):
    """Validate the original selection contract, including legacy test fixtures."""
    if not isinstance(records, list):
        raise ValueError("records must be a list of dictionaries")
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(f"record {index} must be a dictionary")
        if not {"api", "doc_version", "applies_to"} <= record.keys():
            raise ValueError(f"record {index} lacks required selection fields")
        validate_api(record["api"])
        validate_version(record["doc_version"])
        versions = record["applies_to"]
        if not isinstance(versions, list) or not versions:
            raise ValueError(f"record {index}: applies_to must be a nonempty list")
        for version in versions:
            validate_version(version)
        if len(versions) != len(set(versions)):
            raise ValueError(f"record {index}: duplicate applicable versions")


def validate_evidence_records(records):
    """Validate the complete, official-source P0 corpus contract.

    doc_version identifies the source document; applies_to identifies the
    versions for which the individual fact was verified. They need not match.
    This validates structure and provenance metadata, not the truth of a page.
    """
    validate_selection_records(records)
    seen = set()
    required_text = (
        "evidence_id", "fact_id", "source_url", "section",
        "source_excerpt", "summary", "checked_on",
    )
    fields = {"api", "doc_version", "applies_to", *required_text}
    optional = {"corroborating_source_url", "corroborating_doc_version"}
    for index, record in enumerate(records):
        if not fields <= record.keys() or set(record) - fields - optional:
            raise ValueError(f"record {index}: missing or unexpected evidence fields")
        for field in required_text:
            value = record.get(field)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValueError(f"record {index}: {field} must be nonempty text without outer whitespace")

        if record["fact_id"] == "glob.signature":
            signatures = {
                "3.12": "Path.glob(pattern, *, case_sensitive=None)",
                "3.13": "Path.glob(pattern, *, case_sensitive=None, recurse_symlinks=False)",
            }
            expected = signatures.get(record["doc_version"])
            if (expected is None or record["api"] != "pathlib.Path.glob"
                    or record["applies_to"] != [record["doc_version"]]
                    or record["source_excerpt"] != expected
                    or record["source_url"] != f"https://docs.python.org/{record['doc_version']}/library/pathlib.html#pathlib.Path.glob"):
                raise ValueError(f"record {index}: incomplete or mismatched P0 signature")
        evidence_id = record["evidence_id"]
        if evidence_id in seen:
            raise ValueError(f"duplicate evidence_id: {evidence_id}")
        seen.add(evidence_id)

        parsed = urlsplit(record["source_url"])
        if (
            parsed.scheme != "https"
            or parsed.netloc != "docs.python.org"
            or not parsed.path.startswith(f"/{record['doc_version']}/")
            or not parsed.fragment
            or parsed.query
        ):
            raise ValueError(f"record {index}: official source URL must match doc_version and include an anchor")

        if "corroborating_source_url" in record or "corroborating_doc_version" in record:
            corroborating_version = record.get("corroborating_doc_version")
            validate_version(corroborating_version)
            url = record.get("corroborating_source_url")
            if not isinstance(url, str):
                raise ValueError(f"record {index}: corroborating source URL is required")
            parsed = urlsplit(url)
            if (parsed.scheme != "https" or parsed.netloc != "docs.python.org"
                    or not parsed.path.startswith(f"/{corroborating_version}/")
                    or not parsed.fragment or parsed.query):
                raise ValueError(f"record {index}: invalid corroborating source URL or version")

        try:
            checked = date.fromisoformat(record["checked_on"])
            if checked.isoformat() != record["checked_on"]:
                raise ValueError("date must use YYYY-MM-DD")
        except ValueError as exc:
            raise ValueError(f"record {index}: invalid checked_on date") from exc

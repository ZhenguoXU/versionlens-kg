"""Locate the same validated catalogue in source trees and built distributions."""
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parent
_NAMES = frozenset({"path_glob_evidence.json", "change_events.json"})


def catalogue_path(name: str) -> Path:
    if name not in _NAMES:
        raise ValueError("unknown bundled catalogue file")
    packaged = _PACKAGE / "_catalogue"
    # Source checkout keeps the canonical evidence in data/p0. Wheels ship
    # these exact two files under the package; never use CWD as a fallback.
    checkout = _PACKAGE.parent
    source_data = checkout / "data" / "p0"
    if packaged.is_dir():
        return packaged / name
    if (checkout / "pyproject.toml").is_file() and source_data.is_dir():
        return source_data / name
    # Missing wheel resources must fail the normal evidence loader, not
    # accidentally resolve an unrelated adjacent data directory.
    return packaged / name

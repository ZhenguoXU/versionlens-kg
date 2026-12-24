"""Read-only repository scan and JSON-ready P0 report."""
import os
import stat
import sys
from pathlib import Path

from .assessment import API, LIMITS, SUPPORTED_PAIR, Catalogue, assess_call
from .models import validate_version
from .scanner import scan_call_contexts

EXCLUDED_DIRS = {".git", ".idea", ".venv", "venv", "__pycache__", ".pytest_cache", "node_modules"}


def _reparse(path):
    info = path.lstat()
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)))


def _discover(root):
    files, diagnostics, exclusions = [], [], []
    def name(path):
        try:
            return Path(path).relative_to(root).as_posix()
        except ValueError:
            return "<outside root>"
    def onerror(error):
        diagnostics.append({"file": name(error.filename or root), "status": "unknown",
                            "reason_code": "directory_read_failed", "reason": type(error).__name__})
    for directory, dirs, names in os.walk(root, topdown=True, followlinks=False, onerror=onerror):
        for sub in sorted(dirs):
            path = Path(directory) / sub
            if sub in EXCLUDED_DIRS:
                dirs.remove(sub)
                exclusions.append({"file": name(path), "reason": "excluded tooling directory"})
                continue
            try:
                blocked = _reparse(path) or not path.resolve().is_relative_to(root)
            except (OSError, RuntimeError):
                blocked = True
            if blocked:
                dirs.remove(sub)
                diagnostics.append({"file": name(path), "status": "unknown",
                                    "reason_code": "skipped_link_or_unreadable_directory",
                                    "reason": "Directory not traversed; no safety judgment."})
        dirs.sort()
        for filename in sorted(names):
            if not filename.lower().endswith(".py"):
                continue
            path = Path(directory) / filename
            try:
                blocked = (_reparse(path) or not path.resolve().is_relative_to(root)
                           or not stat.S_ISREG(path.lstat().st_mode))
            except (OSError, RuntimeError):
                blocked = True
            if blocked:
                diagnostics.append({"file": name(path), "status": "unknown", "reason_code": "skipped_source",
                                    "reason": "Not a readable regular file within the repository."})
            else:
                files.append(path)
    return sorted(files, key=lambda p: name(p)), diagnostics, exclusions


def build_report(repository, source_version, target_version, *, evidence_path=None, change_path=None):
    """Scan .py files but never import, run, or modify the inspected repository."""
    validate_version(source_version)
    validate_version(target_version)
    root = Path(repository).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("repository must be a directory")

    diagnostics = []
    catalogue = None
    catalogue_error = None
    try:
        catalogue = Catalogue.load(evidence_path, change_path)
    except (ValueError, OSError, UnicodeError) as error:
        catalogue_error = f"Evidence/change catalogue could not be validated ({type(error).__name__}): {error}"
        diagnostics.append({"status": "unknown", "reason_code": "catalogue_invalid", "reason": catalogue_error})

    if (source_version, target_version) != SUPPORTED_PAIR:
        diagnostics.append({"status": "unknown", "reason_code": "unsupported_version_pair",
                            "reason": "No validated 3.12 -> 3.13 pair for this request."})
    if catalogue and set(catalogue.by_type) != {"signature", "behavior"}:
        diagnostics.append({"status": "unknown", "reason_code": "incomplete_catalogue",
                            "reason": "One or more required events are missing."})

    files, traversal_errors, exclusions = _discover(root)
    diagnostics.extend(traversal_errors)
    # A project-local module named pathlib can shadow stdlib import resolution.
    # Do not import it or assume it is actually selected at runtime.
    shadow = any(p.name.lower() == "pathlib.py" or
                 (p.name.lower() == "__init__.py" and p.parent.name.lower() == "pathlib")
                 for p in files)
    identity_error = ("Repository contains a possible local pathlib shadow; "
                      "stdlib identity cannot be established by this scanner.") if shadow else None
    if identity_error:
        diagnostics.append({"status": "unknown", "reason_code": "possible_import_shadow",
                            "reason": identity_error})

    file_results, judgments = [], []
    call_inventory = {"total_syntactic_calls": 0, "confirmed_target_calls": 0,
                      "resolved_other_api_calls": 0, "identity_unresolved_calls": 0}
    for path in files:
        rel = path.relative_to(root).as_posix()
        try:
            # Recheck containment before reading; not a security sandbox.
            if _reparse(path) or not path.resolve().is_relative_to(root):
                raise OSError("source changed to a link")
            calls = scan_call_contexts(path)
        except (OSError, UnicodeError, SyntaxError, ValueError, RecursionError) as error:
            diagnostic = {"file": rel, "status": "unknown", "reason_code": "source_scan_failed",
                          "error_type": type(error).__name__,
                          "reason": ("Source could not be read or parsed by the analyzer's Python; "
                                     "this is missing analysis coverage, not a migration judgment.")}
            if isinstance(error, SyntaxError):
                diagnostic.update(line=error.lineno, parser_offset_1based=error.offset, parser_message=error.msg)
            diagnostics.append(diagnostic)
            file_results.append({"file": rel, "status": "unknown", "call_count": None})
            continue
        before = len(judgments)
        for call in sorted(calls, key=lambda c: (c["line"], c["column_utf8"], c["end_line"], c["end_column_utf8"])):
            call["file"] = rel
            call_inventory["total_syntactic_calls"] += 1
            if not identity_error and call["api_resolution"] == "resolved":
                key = "confirmed_target_calls" if call["api"] == API else "resolved_other_api_calls"
            else:
                key = "identity_unresolved_calls"
            call_inventory[key] += 1
            judgments.extend(assess_call(call, source_version, target_version, catalogue,
                                         catalogue_error=catalogue_error, identity_error=identity_error))
        file_results.append({"file": rel, "status": "scanned", "call_count": len(calls),
                             "judgment_count": len(judgments)-before})
    if not files:
        diagnostics.append({"status": "unknown", "reason_code": "no_python_sources",
                            "reason": "No eligible Python files; no migration safety conclusion."})
    counts = {status: sum(j["status"] == status for j in judgments)
              for status in ("risk", "not_impacted", "unknown")}
    return {
        "schema_version": "p0.1", "source_version": source_version, "target_version": target_version,
        "analyzer_python": sys.version.split()[0],
        "scope": {"api": API, "catalogued_change_types": ["signature", "behavior"],
                  "positions": "lines 1-based, columns 0-based UTF-8 bytes; end exclusive",
                  "file_paths": "repository-relative", "read_only": True},
        "catalogue": {"validated": catalogue is not None,
                      "event_count": len(catalogue.events) if catalogue else 0,
                      "evidence_count": len(catalogue.evidence) if catalogue else 0},
        "summary": {"judgments": counts, "call_inventory": call_inventory,
                    "files_scanned": sum(f["status"] == "scanned" for f in file_results),
                    "diagnostics": len(diagnostics),
                    "repository_status": "risk" if counts["risk"] else "unknown",
                    "repository_status_reason": "Scoped exclusions never certify repository safety."},
        "files": file_results, "excluded": exclusions, "diagnostics": diagnostics,
        "judgments": judgments, "limitations": LIMITS,
    }

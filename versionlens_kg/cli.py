"""Usage: python -B cli.py REPOSITORY --source 3.12 --target 3.13"""
import argparse
import json
import sys

from .report import build_report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only P0 API migration evidence report (JSON to stdout).")
    parser.add_argument("repository")
    parser.add_argument("--source", required=True, help="Source Python minor version (e.g. 3.12)")
    parser.add_argument("--target", required=True, help="Target Python minor version (e.g. 3.13)")
    parser.add_argument("--evidence", help="Optional validated evidence JSON")
    parser.add_argument("--changes", help="Optional validated change-event JSON")
    args = parser.parse_args(argv)
    try:
        result = build_report(args.repository, args.source, args.target,
                              evidence_path=args.evidence, change_path=args.changes)
    except (OSError, ValueError, RuntimeError) as error:
        print(json.dumps({"status": "unknown", "error": str(error), "reason_code": "invalid_input"}))
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=True))
    # A report is produced even if files, input coverage or evidence are incomplete.
    # Exit 0 is NOT a safety judgment.
    return 2 if result["diagnostics"] else 0


if __name__ == "__main__":
    sys.exit(main())

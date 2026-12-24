"""Compatibility import for the pre-package P0 interface."""
import sys
from versionlens_kg import cli as _implementation

if __name__ == "__main__":
    raise SystemExit(_implementation.main())

sys.modules[__name__] = _implementation

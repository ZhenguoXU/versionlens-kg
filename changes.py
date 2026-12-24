"""Compatibility import for the pre-package P0 interface."""
import sys
from versionlens_kg import changes as _implementation

sys.modules[__name__] = _implementation

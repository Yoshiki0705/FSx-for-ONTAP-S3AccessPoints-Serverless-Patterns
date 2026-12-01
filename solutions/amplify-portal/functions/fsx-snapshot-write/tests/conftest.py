"""Load the handler under a unique module name (several functions have a handler.py)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

MODULE_NAME = "fsx_snapshot_write_handler"
_spec = importlib.util.spec_from_file_location(MODULE_NAME, Path(__file__).parent.parent / "handler.py")
assert _spec and _spec.loader
_module = importlib.util.module_from_spec(_spec)
sys.modules[MODULE_NAME] = _module
_spec.loader.exec_module(_module)

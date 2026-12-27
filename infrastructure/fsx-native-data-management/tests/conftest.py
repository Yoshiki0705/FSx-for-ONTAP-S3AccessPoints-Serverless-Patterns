"""Load the clone creator under a unique module name (every handler is called ``handler``)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_PATH = Path(__file__).parent.parent / "functions" / "clone_creator" / "handler.py"
_spec = importlib.util.spec_from_file_location("fsx_native_clone_creator", _PATH)
assert _spec and _spec.loader
_module = importlib.util.module_from_spec(_spec)
sys.modules["fsx_native_clone_creator"] = _module
_spec.loader.exec_module(_module)

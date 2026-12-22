"""Thin shim forwarding to the bundled review_decision.py script."""
import importlib.util
from pathlib import Path
import sys


_TARGET = (
    Path(__file__).resolve().parents[1]
    / "plugins"
    / "myst-dev-kit"
    / "skills"
    / "review-and-submit"
    / "scripts"
    / "review_decision.py"
)
_SPEC = importlib.util.spec_from_file_location("_bundled_review_decision", _TARGET)
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)

for _name in dir(_MOD):
    if not _name.startswith("_"):
        globals()[_name] = getattr(_MOD, _name)


if __name__ == "__main__":
    sys.exit(_MOD.main())

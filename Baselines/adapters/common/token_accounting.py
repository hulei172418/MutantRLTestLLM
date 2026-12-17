"""Compatibility import for token accounting in Baselines/analysis."""

from pathlib import Path
import runpy

_script = Path(__file__).resolve().parents[2] / "analysis" / "token_accounting.py"
_namespace = runpy.run_path(str(_script))
for _name, _value in _namespace.items():
    if not _name.startswith("__"):
        globals()[_name] = _value

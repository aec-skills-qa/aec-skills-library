#!/usr/bin/env python3
"""Load White-Box QA coverage/mutation thresholds for the v2 report.

Single source of truth for the goal markers the PDF draws on coverage bars
(lines/branches/functions/mutation). Reads an optional
``evidence/<ts>/thresholds.json`` and merges it field-by-field over the
hardcoded ``DEFAULTS`` — a missing file, a missing field, or a corrupt JSON all
degrade to the default for that field, never an exception. Data/logic only, no
CLI, no writes.

Usage (as a library):
    from thresholds import load_thresholds
    targets = load_thresholds(evidence_dir)
"""

import json
from pathlib import Path

DEFAULTS: dict[str, int] = {
    "lines_pct": 80,
    "branches_pct": 70,
    "functions_pct": 80,
    "mutation_pct": 60,
    "max_method_nloc": 60,
    "max_function_ccn": 15,
}


def _read_overrides(path: Path) -> dict:
    """Return the parsed thresholds.json dict, or {} if absent/unreadable/invalid."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_thresholds(evidence_dir: Path) -> dict[str, int]:
    """Merge thresholds.json over DEFAULTS, field by field (defaults win on gaps)."""
    overrides = _read_overrides(Path(evidence_dir) / "thresholds.json")
    merged = dict(DEFAULTS)
    for key in DEFAULTS:
        value = overrides.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            merged[key] = value
    return merged

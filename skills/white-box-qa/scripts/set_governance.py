#!/usr/bin/env python3
"""Persist runtime governance answers into evidence metadata.json (SP-2C).

The orchestrator collects governance fields through the question channel in the main
loop, then calls this script to write them under ``metadata.json``'s
``governance`` namespace before F5/F6. Kept separate from ``update_metadata.py``
so that mutator's flat f2_gate/phase allowlist and "never arbitrary JSON"
invariant stay untouched: this script writes ONLY the nested ``governance``
namespace and ONLY the canonical governance keys.

Refuses any path outside ``evidence/<ts>/metadata.json``, refuses path
traversal, and refuses any key not in ``GOVERNANCE_FIELDS``. Existing metadata
(and any already-set governance fields) are preserved; output is UTF-8 no BOM.

Usage:
    python3 set_governance.py <evidence/<ts>/metadata.json> --set key=value [--set ...]

Allowed keys (the canonical cover contract): report_id, product_squad,
qa_responsible, classification, sprint_release, target_environment,
assessment_objective, expected_decision, approvers, period, report_date.

Exit codes:
    0 - governance written (JSON summary on stdout)
    1 - invalid path or key not on the governance allowlist (reason on stderr)
"""

import json
import sys
from typing import Optional

from _evidence_paths import validate_metadata_path
from _report_governance import GOVERNANCE_FIELDS

ALLOWED_KEYS = {key for key, _label in GOVERNANCE_FIELDS}


def _parse_sets(args: list[str]) -> Optional[dict[str, str]]:
    """Parse repeated ``--set key=value`` flags into a dict (None on bad form)."""
    pairs: dict[str, str] = {}
    index = 0
    while index < len(args):
        if args[index] != "--set" or index + 1 >= len(args):
            return None
        key, sep, value = args[index + 1].partition("=")
        if not sep or not key:
            return None
        pairs[key] = value
        index += 2
    return pairs or None


def _fail(message: str) -> None:
    """Write an error to stderr and exit 1."""
    sys.stderr.write(message + "\n")
    sys.exit(1)


def apply_governance(path, sets: dict[str, str]) -> dict:
    """Merge sets into metadata['governance'] and write; return the namespace.

    Raises ValueError if any key is off the governance allowlist (caller -> exit 1).
    Existing metadata and prior governance fields are preserved.
    """
    bad = set(sets) - ALLOWED_KEYS
    if bad:
        raise ValueError(f"key(s) off governance allowlist: {sorted(bad)} "
                         f"(allowed: {sorted(ALLOWED_KEYS)})")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    governance = data.get("governance")
    if not isinstance(governance, dict):
        governance = {}
    governance.update(sets)
    data["governance"] = governance
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return governance


def main() -> None:
    """Entry point: validate path + keys, merge, write the governance namespace."""
    if len(sys.argv) < 4:
        _fail("usage: set_governance.py <metadata.json> --set key=value [--set ...]")
    path = validate_metadata_path(sys.argv[1])
    if path is None or not path.is_file():
        _fail(f"error: not an evidence metadata.json path: {sys.argv[1]}")
    sets = _parse_sets(sys.argv[2:])
    if sets is None:
        _fail("error: expected one or more --set key=value")
    try:
        governance = apply_governance(path, sets)
    except ValueError as exc:
        _fail(f"error: {exc}")
    sys.stdout.write(json.dumps({"governance": governance}) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

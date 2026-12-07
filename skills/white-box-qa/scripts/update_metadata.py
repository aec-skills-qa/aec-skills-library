#!/usr/bin/env python3
"""Mutate evidence metadata.json under a strict allowlist for White-Box QA v1.

The agent has no Write/Edit tool, yet the F2 gate lifecycle must be recorded
(e.g. ``f2_gate`` PENDING → APPROVED before F3). This is the only sanctioned
metadata mutator. It refuses any path outside ``evidence/<ts>/metadata.json``,
refuses path traversal, and only writes allowlisted keys — never arbitrary
JSON. Existing fields are preserved; output is UTF-8 without BOM.

Usage:
    python3 update_metadata.py <evidence/<ts>/metadata.json> --set key=value [--set ...]

Allowed keys: f2_gate, phase, stack, scope, has_unit_tests, repo_kind,
server_side_authz.
f2_gate ∈ {PENDING, APPROVED, SKIPPED_DRY_RUN}.
has_unit_tests ∈ {true, false}.
repo_kind ∈ {frontend-only, backend-only, fullstack-monorepo}.
server_side_authz ∈ {true, false, unknown}.

Exit codes:
    0 - metadata updated (JSON summary on stdout)
    1 - invalid path, forbidden key, or bad value (reason on stderr)
"""

import json
import sys
from typing import Optional

from _evidence_paths import validate_metadata_path

ALLOWED_KEYS = {"f2_gate", "has_unit_tests", "phase", "stack", "scope",
                "repo_kind", "server_side_authz"}
GATE_VALUES = {"PENDING", "APPROVED", "SKIPPED_DRY_RUN"}
HAS_UNIT_TESTS_VALUES = {"true", "false"}
REPO_KIND_VALUES = {"frontend-only", "backend-only", "fullstack-monorepo"}
# "unknown" is the safe default: absent key == never declared == mitigates nothing.
SERVER_SIDE_AUTHZ_VALUES = {"true", "false", "unknown"}
ENUMS = {
    "f2_gate": GATE_VALUES,
    "has_unit_tests": HAS_UNIT_TESTS_VALUES,
    "repo_kind": REPO_KIND_VALUES,
    "server_side_authz": SERVER_SIDE_AUTHZ_VALUES,
}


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


def main() -> None:
    """Entry point: validate path + keys, merge, write metadata.json."""
    if len(sys.argv) < 4:
        _fail("usage: update_metadata.py <metadata.json> --set key=value [--set ...]")
    path = validate_metadata_path(sys.argv[1])
    if path is None or not path.is_file():
        _fail(f"error: not an evidence metadata.json path: {sys.argv[1]}")
    sets = _parse_sets(sys.argv[2:])
    if sets is None:
        _fail("error: expected one or more '--set key=value'")
    for key, value in sets.items():
        if key not in ALLOWED_KEYS:
            _fail(f"error: forbidden key: {key} (allowed: {sorted(ALLOWED_KEYS)})")
        allowed = ENUMS.get(key)
        if allowed is not None and value not in allowed:
            _fail(f"error: invalid {key}: {value} (allowed: {sorted(allowed)})")
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(sets)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(
        json.dumps({"updated": sorted(sets), "metadata_path": str(path)}) + "\n"
    )
    sys.exit(0)


if __name__ == "__main__":
    main()

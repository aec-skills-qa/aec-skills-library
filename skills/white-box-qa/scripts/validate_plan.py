#!/usr/bin/env python3
"""Validate a White-Box QA plan against the deterministic classifier (F2 gate).

The F2 plan gate must not trust the booleans written into ``plan.md``. This
validator reads the machine-readable sidecar ``plan_commands.json`` — never the
Markdown table — re-derives each command's classification via
``classify_command.py`` and fails on any drift. F3 stays blocked until this
exits 0.

Each sidecar entry must carry: ``command``, ``writes_to`` and the claimed
``allowlisted`` / ``modifies_state`` / ``requires_extra_confirmation``.

Usage:
    python3 validate_plan.py <plan_commands.json>

Exit codes:
    0 - plan consistent with the classifier (JSON {"valid": true} on stdout)
    1 - drift detected or unreadable input (violations on stdout / stderr)
"""

import json
import sys
from pathlib import Path

import classify_command as classifier

CHECKED_FIELDS = ("allowlisted", "modifies_state", "requires_extra_confirmation")


def _violations(entry: dict[str, object]) -> list[dict[str, object]]:
    """Return per-field mismatches between an entry's claims and the classifier."""
    derived = classifier.classify(str(entry.get("command", "")), entry.get("writes_to", []))
    drift: list[dict[str, object]] = []
    for field in CHECKED_FIELDS:
        if entry.get(field) != derived[field]:
            drift.append(
                {
                    "command": derived["command"],
                    "field": field,
                    "claimed": entry.get(field),
                    "expected": derived[field],
                }
            )
    return drift


def validate(entries: list[dict[str, object]]) -> dict[str, object]:
    """Validate every plan entry, collecting all classification drift."""
    violations: list[dict[str, object]] = []
    for entry in entries:
        violations.extend(_violations(entry))
    return {"valid": not violations, "violations": violations, "commands_checked": len(entries)}


def main() -> None:
    """Entry point: load the sidecar, validate, print JSON, exit on drift."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: validate_plan.py <plan_commands.json>\n")
        sys.exit(1)
    path = Path(sys.argv[1]).resolve()
    if not path.is_file():
        sys.stderr.write(f"error: not a file: {path}\n")
        sys.exit(1)
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        sys.stderr.write(f"error: invalid JSON: {exc}\n")
        sys.exit(1)
    if not isinstance(entries, list):
        sys.stderr.write("error: plan_commands.json must be a JSON list\n")
        sys.exit(1)
    result = validate(entries)
    sys.stdout.write(json.dumps(result, indent=2) + "\n")
    sys.exit(0 if result["valid"] else 1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Resolve absolute path to semgrep taint rules directory.

Handles installation paths across harness variants:
  ~/.claude/skills/white-box-qa/references/semgrep-rules
  ~/.copilot/skills/white-box-qa/references/semgrep-rules

Returns the absolute path to semgrep-rules directory if it exists,
otherwise exits with code 1 and a diagnostic message.

Usage:
    python3 semgrep_rules_path.py
"""

import sys
from pathlib import Path


def resolve_rules_path() -> Path:
    """Find semgrep-rules directory from this script's location."""
    script = Path(__file__).resolve()
    skill_root = script.parent.parent

    rules_dir = skill_root / "references" / "semgrep-rules"
    if not rules_dir.is_dir():
        sys.stderr.write(f"error: semgrep-rules directory not found at {rules_dir}\n")
        sys.exit(1)

    return rules_dir


def main() -> None:
    """Print the absolute path to semgrep-rules directory."""
    rules_path = resolve_rules_path()
    sys.stdout.write(str(rules_path) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

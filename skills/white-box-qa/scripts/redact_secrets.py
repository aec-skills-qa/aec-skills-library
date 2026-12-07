#!/usr/bin/env python3
"""Redact secrets from findings.json for White-Box QA Assessment v1.

Recursively scans every string in each finding (dicts/lists at any depth) for
secret patterns (see _redaction_patterns), replaces matches in-place with
[REDACTED-<PATTERN>], rewrites it, and emits redaction_report.json. Exit 0
always. Usage: python3 redact_secrets.py <findings_json_path> <evidence_dir>
"""

import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _redaction_patterns import (ADVISORY_URL, ENTROPY_MIN_BITS, ENTROPY_TOKEN, HIGH_RISK_PATTERNS,
                                 SECRET_VALUE_PATTERNS, SECRET_VALUE_REPLACEMENT)


def _shannon_entropy(value: str) -> float:
    """Return the Shannon entropy (bits/char) of a string."""
    if not value:
        return 0.0
    counts = Counter(value)
    length = len(value)
    return -sum((n / length) * math.log2(n / length) for n in counts.values())


def _redact_value(value: str, state: dict[str, Any]) -> str:
    """Redact secrets in a single string, recording patterns in state."""
    redacted = value
    for name, pattern in HIGH_RISK_PATTERNS.items():
        if pattern.search(redacted):
            redacted = pattern.sub(f"[REDACTED-{name}]", redacted)
            state["patterns"].add(name)
            state["high_risk"] = True

    advisory_spans = [m.span() for m in ADVISORY_URL.finditer(redacted)]

    def _entropy_sub(match: re.Match[str]) -> str:
        if any(start <= match.start() and match.end() <= end for start, end in advisory_spans):
            return match.group(0)
        if _shannon_entropy(match.group(0)) > ENTROPY_MIN_BITS:
            state["patterns"].add("ENTROPY")
            state["high_risk"] = True
            return "[REDACTED-ENTROPY]"
        return match.group(0)

    redacted = ENTROPY_TOKEN.sub(_entropy_sub, redacted)
    for pattern in SECRET_VALUE_PATTERNS:
        if pattern.search(redacted):
            redacted = pattern.sub(SECRET_VALUE_REPLACEMENT, redacted)
            state["patterns"].add("SECRET_VALUE")
    return redacted


def _redact_node(node: Any, path: str, state: dict[str, Any]) -> Any:
    """Recursively redact strings in dicts/lists; return the redacted node.

    `path` is the dotted/indexed location recorded (e.g. "items[0].secret").
    """
    if isinstance(node, str):
        new_value = _redact_value(node, state)
        if new_value != node:
            state["fields"].append(path)
            state["redacted_count"] += 1
        return new_value
    if isinstance(node, dict):
        for key, value in node.items():
            child = f"{path}.{key}" if path else str(key)
            node[key] = _redact_node(value, child, state)
        return node
    if isinstance(node, list):
        for index, value in enumerate(node):
            node[index] = _redact_node(value, f"{path}[{index}]", state)
        return node
    return node


def redact(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """Redact all findings in place at any depth; return aggregated state."""
    state: dict[str, Any] = {"fields": [], "patterns": set(), "high_risk": False, "redacted_count": 0}
    for finding in findings:
        if isinstance(finding, dict):
            _redact_node(finding, "", state)
    return state


def main() -> None:
    """Entry point: redact findings.json and write redaction_report.json."""
    if len(sys.argv) < 3:
        sys.stderr.write("usage: redact_secrets.py <findings_json_path> <evidence_dir>\n")
        sys.exit(1)
    findings_path = Path(sys.argv[1]).resolve()
    evidence_dir = Path(sys.argv[2]).resolve()
    if not findings_path.is_file():
        sys.stderr.write(f"error: not a file: {findings_path}\n")
        sys.exit(1)
    if not evidence_dir.is_dir():
        sys.stderr.write(f"error: not a directory: {evidence_dir}\n")
        sys.exit(1)
    payload = json.loads(findings_path.read_text(encoding="utf-8"))
    findings = payload.get("findings", [])
    state = redact(findings)
    findings_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    safe_to_export = not state["high_risk"]
    report = {
        "redacted_fields": state["fields"],
        "patterns_matched": sorted(state["patterns"]),
        "safe_to_export": safe_to_export,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_findings_scanned": len(findings),
        "total_fields_redacted": state["redacted_count"],
    }
    (evidence_dir / "redaction_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    flag = "true" if safe_to_export else "false"
    sys.stdout.write(f"redaction_report.json written. safe_to_export: {flag}\n")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Verify that each finding's evidence literal actually exists in the cited file.

Mechanical integrity check for the F4.x evidence-validator: a finding whose
`evidence` snippet does not appear in `file` is fabricated or stale and must not
reach the report. This is NOT the schema gate (validate_report_schema.py), which
checks field SHAPE — this checks that the quoted code is real.

Usage: python3 verify_evidence_literal.py <findings.json> <project_root>
Exit 0 = all evidence located; 1 = one or more integrity failures; 2 = bad args.

ponytail: substring match after whitespace-normalize — not a parser. Catches
fabricated/stale evidence; a coincidental substring elsewhere in the file is the
known ceiling. Upgrade to line-anchored match if false-negatives appear.
"""

import json
import re
import sys
from pathlib import Path

_LINE_PREFIX = re.compile(r"^\s*line\s+\d+\s*:\s*", re.IGNORECASE)


def _normalize(text: str) -> str:
    """Collapse whitespace runs so indentation/formatting differences don't matter."""
    return re.sub(r"\s+", " ", text).strip()


def _evidence_core(evidence: str) -> str:
    """The quoted code, without a leading 'line 42:' locator prefix."""
    return _normalize(_LINE_PREFIX.sub("", evidence))


def _line_mismatch(core: str, target: Path, line: int) -> str | None:
    """When a line is declared, the evidence must sit on it (± 1 line of slack).

    ±1 is deliberately strict: within one assessment run the `line` is read from the
    same file, so real drift is at most a line. A wider window would let a line-100
    match satisfy a line-42 claim — the exact mislocation this guards against.
    """
    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    if line < 1 or line > len(lines):
        return f"line {line} fora de range: {target.name} tem {len(lines)} linhas"
    window = _normalize(" ".join(lines[max(0, line - 2):line + 1]))
    if core not in window:
        return f"evidence não está na linha {line} de {target.name}"
    return None


def locate_evidence(finding: dict, project_root: Path) -> str | None:
    """Return None when the evidence is located, else a reason it could not be."""
    file_rel = finding.get("file")
    evidence = finding.get("evidence")
    if not file_rel or not evidence:
        return "sem file ou evidence"
    target = project_root / file_rel
    if not target.is_file():
        return f"arquivo não existe: {file_rel}"
    core = _evidence_core(str(evidence))
    if not core:
        return "evidence vazia após remover prefixo de linha"
    line = finding.get("line")
    if isinstance(line, int) and not isinstance(line, bool):
        mismatch = _line_mismatch(core, target, line)
        if mismatch is not None:
            return mismatch
        return None
    haystack = _normalize(target.read_text(encoding="utf-8", errors="replace"))
    if core not in haystack:
        return f"evidence não encontrada em {file_rel}: {core[:60]!r}"
    return None


def integrity_failures(findings: list, project_root: Path) -> list:
    """List of (finding_id, reason) for every finding whose evidence is not located."""
    failures = []
    for finding in findings:
        reason = locate_evidence(finding, project_root)
        if reason is not None:
            failures.append((finding.get("id", "<sem id>"), reason))
    return failures


def main(argv: list) -> int:
    """CLI entry: read findings.json, print failures to stderr, return exit code."""
    if len(argv) != 3:
        print("uso: verify_evidence_literal.py <findings.json> <project_root>", file=sys.stderr)
        return 2
    data = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    failures = integrity_failures(data.get("findings", []), Path(argv[2]))
    for finding_id, reason in failures:
        print(f"INTEGRIDADE: {finding_id} — {reason}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

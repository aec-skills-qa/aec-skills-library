#!/usr/bin/env python3
"""Turn complexity.json into informational maintainability findings (P3).

Long methods and high-complexity functions are code smells, not defects: they
never carry proof of a bug, so they ship as `severity="low"` /
`finding_type="informational"` and never touch the go/no-go verdict (which only
reads critical/high). Because low severity is not a gated severity, these
findings need no `refutation` and no `replication_steps` — they only need the
verification contract's baseline: a `verification_status` and the proof
`confirmed` demands (`commands_run`).

Usage:
    python3 maintainability_findings.py <evidence_dir> <complexity.json>
"""

import json
import sys
from pathlib import Path

from thresholds import load_thresholds

CATEGORY = "maintainability"
SOURCE = "wbqa-maintainability"


def _finding(fid: str, smell: str, file: str, evidence: str, impact: str,
             fix: str, commands: list[str]) -> dict:
    """A low-severity, informational finding with the fields the schema requires."""
    return {
        "id": fid,
        "severity": "low",
        "category": CATEGORY,
        "finding_type": "informational",
        "file": file,
        "line": None,
        "evidence": evidence,
        "impact": impact,
        "root_cause_hypothesis": smell,
        "recommendation": fix,
        "false_positive_risk": "low",
        "status": "open",
        "source": SOURCE,
        "verification_status": "confirmed",
        "verification_method": "derivado do complexity.json medido nesta execução",
        "commands_run": commands,
    }


def maintainability_findings(complexity: dict, thresholds: dict) -> list[dict]:
    """One finding per smell (long-method, high-complexity) per function."""
    max_nloc = thresholds["max_method_nloc"]
    max_ccn = thresholds["max_function_ccn"]
    commands = [f"leitura de {complexity.get('source_file') or 'complexity.json'}"]
    findings: list[dict] = []
    for fn in complexity.get("functions") or []:
        file = fn.get("file", "?")
        nloc, ccn = fn["nloc"], fn["ccn"]
        if nloc > max_nloc:
            findings.append(_finding(
                fid=f"MNT-{len(findings) + 1:03d}",
                smell="long-method",
                file=file,
                evidence=f"long-method: NLOC {nloc} (limiar {max_nloc})",
                impact="Função longa dificulta manutenção e teste",
                fix="Extrair sub-funções coesas",
                commands=commands,
            ))
        if ccn > max_ccn:
            findings.append(_finding(
                fid=f"MNT-{len(findings) + 1:03d}",
                smell="high-complexity",
                file=file,
                evidence=f"high-complexity: CCN {ccn} (limiar {max_ccn})",
                impact="Alta complexidade ciclomática dificulta cobertura de testes "
                       "e raciocínio sobre os caminhos de execução.",
                fix="Extrair sub-funções coesas",
                commands=commands,
            ))
    return findings


def main() -> None:
    """Entry point: complexity.json -> maintainability findings JSON on stdout."""
    if len(sys.argv) < 3:
        sys.stderr.write(
            "usage: maintainability_findings.py <evidence_dir> <complexity.json>\n"
        )
        sys.exit(1)
    evidence_dir = Path(sys.argv[1]).resolve()
    try:
        complexity = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"error: cannot read complexity json: {exc}\n")
        sys.exit(1)
    thresholds = load_thresholds(evidence_dir)
    findings = maintainability_findings(complexity, thresholds)
    sys.stdout.write(json.dumps({"findings": findings}, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()

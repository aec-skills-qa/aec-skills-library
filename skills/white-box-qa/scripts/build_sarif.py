#!/usr/bin/env python3
"""Derive evidence/<ts>/findings.sarif from the redacted findings.json (F6).

SARIF 2.1.0 is what GitHub Code Scanning ingests. With this file uploaded, every
finding shows up as an alert in the repository's Security tab and inline on the
pull request — which is where a developer actually reads it, instead of a PDF
attached to a ticket.

Runs AFTER redact_secrets.py, never before: the SARIF carries the `evidence`
snippet, and an un-redacted snippet is exactly the secret you were hiding. The
script refuses to write when `redaction_report.json` says `safe_to_export: false`.

Findings whose adversarial refutation came back `refuted` are excluded: an alert
the assessment itself knocked down has no business paging a developer.

Usage:
    python3 build_sarif.py <evidence_dir>

Exit: 0 written (JSON summary on stdout) · 0 with blocked=true when export is
unsafe · 1 on bad path/args/JSON.
"""

import json
import sys
from pathlib import Path

from _evidence_paths import validate_evidence_dir

SARIF_VERSION = "2.1.0"
SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
TOOL_NAME = "white-box-qa"

# SARIF has three levels; QA has five severities. `error` is what GitHub surfaces
# as a blocking alert, so only critical/high earn it.
LEVEL_BY_SEVERITY: dict[str, str] = {
    "critical": "error",
    "high": "error",
    "medium": "warning",
    "low": "note",
    "info": "note",
}

# GitHub ranks Code Scanning alerts by `security-severity` (0.0-10.0), not by the
# SARIF level — without it every alert lands in the same bucket in the UI.
SECURITY_SEVERITY: dict[str, str] = {
    "critical": "9.5",
    "high": "7.5",
    "medium": "5.0",
    "low": "3.0",
    "info": "1.0",
}


def _fail(message: str) -> None:
    """Write an error to stderr and exit 1."""
    sys.stderr.write(message + "\n")
    sys.exit(1)


def _read_json(path: Path, fallback: object = None) -> object:
    """Read JSON, returning `fallback` when the file is absent."""
    if not path.is_file():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        _fail(f"error: cannot read {path.name}: {error}")


def _is_exportable(evidence_dir: Path) -> bool:
    """Whether redaction ran and cleared the evidence for export."""
    report = _read_json(evidence_dir / "redaction_report.json")
    return isinstance(report, dict) and report.get("safe_to_export") is True


def _shipped(finding: dict) -> bool:
    """Whether a finding earns an alert: not withdrawn, not refuted."""
    refutation = finding.get("refutation")
    if isinstance(refutation, dict) and refutation.get("verdict") == "refuted":
        return False
    return finding.get("status") != "withdrawn"


def _rule(finding: dict) -> dict:
    """The SARIF rule descriptor a finding's category maps to."""
    category = str(finding.get("category", "quality"))
    return {
        "id": category,
        "name": category,
        "shortDescription": {"text": f"white-box-qa: {category}"},
        "defaultConfiguration": {"level": "warning"},
    }


def _result(finding: dict) -> dict:
    """One SARIF result — the alert a developer sees on the PR."""
    severity = str(finding.get("severity", "info")).lower()
    # An absent line is honest (static findings are file-granular); SARIF wants a
    # region, and 1 is the only legal placeholder there. It never leaks back into
    # findings.json, where `line: 1` would be a fabrication.
    line = finding.get("line")
    region = {"startLine": line if isinstance(line, int) else 1}

    text = str(finding.get("impact", "")).strip() or str(finding.get("id"))
    recommendation = str(finding.get("recommendation", "")).strip()
    if recommendation:
        text = f"{text}\n\nRecomendação: {recommendation}"

    result = {
        "ruleId": str(finding.get("category", "quality")),
        "level": LEVEL_BY_SEVERITY.get(severity, "note"),
        "message": {"text": text},
        "locations": [{
            "physicalLocation": {
                "artifactLocation": {"uri": str(finding.get("file", "")).replace("\\", "/")},
                "region": region,
            },
        }],
        "properties": {
            "security-severity": SECURITY_SEVERITY.get(severity, "1.0"),
            "wbqa-id": finding.get("id"),
            "wbqa-severity": severity,
            "verification_status": finding.get("verification_status"),
        },
    }
    for key in ("cwe", "severity_reference", "false_positive_risk"):
        if finding.get(key):
            result["properties"][key] = finding[key]
    refutation = finding.get("refutation")
    if isinstance(refutation, dict):
        result["properties"]["refutation_verdict"] = refutation.get("verdict")
    return result


def build_sarif(findings: list[dict]) -> dict:
    """Build the SARIF log from the findings that earn an alert."""
    shipped = [f for f in findings if isinstance(f, dict) and _shipped(f)]
    rules = {r["id"]: r for r in (_rule(f) for f in shipped)}
    return {
        "$schema": SARIF_SCHEMA,
        "version": SARIF_VERSION,
        "runs": [{
            "tool": {"driver": {
                "name": TOOL_NAME,
                "informationUri": "https://github.com/Andersonfdc/aec-skills",
                "rules": list(rules.values()),
            }},
            "results": [_result(f) for f in shipped],
        }],
    }


def main() -> None:
    """Entry point: derive findings.sarif from the redacted findings.json."""
    if len(sys.argv) < 2:
        _fail("usage: build_sarif.py <evidence_dir>")
    evidence_dir = validate_evidence_dir(sys.argv[1])

    if not _is_exportable(evidence_dir):
        sys.stdout.write(json.dumps({
            "blocked": True,
            "reason": "redaction ausente ou safe_to_export=false — SARIF não gerado",
        }, indent=2) + "\n")
        sys.exit(0)

    # write_findings.py emits the canonical object {generated_at, findings:[...]};
    # a bare list is the legacy shape. Accept both — rejecting the object made the
    # CLI unusable against its own producer (run 20260721-080923 had to bypass it).
    payload = _read_json(evidence_dir / "findings.json", [])
    findings = payload.get("findings") if isinstance(payload, dict) else payload
    if not isinstance(findings, list):
        _fail("error: findings.json must be a list or an object with a 'findings' list")

    sarif = build_sarif(findings)
    destination = evidence_dir / "findings.sarif"
    destination.write_text(json.dumps(sarif, indent=2) + "\n", encoding="utf-8")

    results = sarif["runs"][0]["results"]
    sys.stdout.write(json.dumps({
        "written": str(destination),
        "results": len(results),
        "excluded": len(findings) - len(results),
    }, indent=2) + "\n")


if __name__ == "__main__":
    main()

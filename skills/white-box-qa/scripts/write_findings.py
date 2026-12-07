#!/usr/bin/env python3
"""Write evidence/<ts>/findings.json after schema validation for White-Box QA v1.

Dedicated (not write_evidence.py) because findings.json is the canonical
findings list and must never be written invalid. Validates the payload with the
same rules as validate_report_schema.py BEFORE replacing the file; on any
violation it writes nothing and exits 1. Write is atomic: a temp file in the
same directory is replaced into place.

F4 provenance: a finding whose `source` names an F4 reviewer (wbqa-code-reviewer,
security-auditor, error-diagnostician-specialist, autoresearch:security) is only
accepted when that reviewer is proven to have run. Reviewers run via Task
(DIAGNOSTICS_ONLY, no Write), so proof comes from either a recorded dispatch in
exec_log.jsonl (an F4 entry whose `command` is the reviewer name, status
executed — the durable ledger) OR an explicit --reviewer declaration. The two
sources are unioned; a reviewer source with no proof in either is a fabricated
attribution and is rejected (nothing written).

Usage:
    python3 write_findings.py <evidence_dir> --content-file <findings_payload.json> \
        [--reviewer NAME ...]

The payload must be an object with a "findings" list. Exit: 0 written
(JSON summary on stdout); 1 on bad path/args/JSON, schema, or provenance violations.
"""

import json
import sys
from pathlib import Path

import validate_report_schema as schema
import validate_rules_catalog
import verify_evidence_literal
from _evidence_paths import validate_evidence_dir

# F4 reviewer sources that require an explicit --reviewer provenance declaration.
REVIEWER_SOURCES: frozenset[str] = frozenset({
    "wbqa-code-reviewer",
    "security-auditor",
    "error-diagnostician-specialist",
    "autoresearch:security",
})


def _fail(message: str) -> None:
    """Write an error to stderr and exit 1."""
    sys.stderr.write(message + "\n")
    sys.exit(1)


def _parse_args(args: list[str]) -> tuple[str, str, set[str]]:
    """Parse <evidence_dir> --content-file <p> [--reviewer NAME ...]; _fail on misuse."""
    usage = ("usage: write_findings.py <evidence_dir> --content-file <payload.json> "
             "[--reviewer NAME ...]")
    if not args:
        _fail(usage)
    content_file: str | None = None
    reviewers: set[str] = set()
    index = 1
    while index < len(args):
        token = args[index]
        if token in ("--content-file", "--reviewer"):
            if index + 1 >= len(args):
                _fail(f"error: {token} requires a value")
            value = args[index + 1]
            if token == "--content-file":
                content_file = value
            else:
                reviewers.add(value)
            index += 2
        else:
            _fail(f"error: unexpected argument: {token}")
    if content_file is None:
        _fail(usage)
    return args[0], content_file, reviewers


def _ledger_reviewers(evidence_dir: Path) -> set[str]:
    """Reviewers proven run by the exec_log dispatch ledger.

    A reviewer counts as executed when exec_log.jsonl carries an F4 entry whose
    `command` is the reviewer name with status `executed` (absent status defaults
    to executed, CA-52). The exploit-runner counts the same way at phase F4.6 —
    it is what proves an `exploitability: proven` finding. A skipped/absent entry
    does not count. Malformed or non-JSON lines are ignored — the ledger is
    best-effort provenance, not a gate.
    """
    proven: set[str] = set()
    try:
        lines = (evidence_dir / "exec_log.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return proven
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            entry = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        command = entry.get("command")
        executed = entry.get("status", "executed") == "executed"
        is_reviewer = command in REVIEWER_SOURCES and entry.get("phase") == "F4"
        is_runner = command == "wbqa-exploit-runner" and entry.get("phase") == "F4.6"
        if executed and (is_reviewer or is_runner):
            proven.add(command)
    return proven


def _provenance_violations(findings: list, proven: set[str]) -> list[dict]:
    """Reject a finding whose provenance is not backed by a proven run.

    Two rules, same mechanism (proven = exec_log ledger ∪ --reviewer):
    - a source naming an F4 reviewer absent from `proven` — fabricated attribution;
    - `exploitability: proven` without `wbqa-exploit-runner` in `proven` — a runtime
      claim with no runtime proof.
    """
    violations: list[dict] = []
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        fid = str(finding.get("id", "<missing-id>"))
        source = finding.get("source")
        if source in REVIEWER_SOURCES and source not in proven:
            violations.append({
                "finding_id": fid, "field": "source",
                "reason": (f"source '{source}' names an F4 reviewer with no run proof "
                           f"(record an F4 exec_log dispatch with status=executed, or "
                           f"pass --reviewer {source}); proven: {sorted(proven) or 'none'}"),
            })
        if finding.get("exploitability") == "proven" and "wbqa-exploit-runner" not in proven:
            violations.append({
                "finding_id": fid, "field": "exploitability",
                "reason": ("exploitability 'proven' without runtime proof "
                           "(record a wbqa-exploit-runner exec_log dispatch with "
                           "status=executed)"),
            })
    return violations


def _project_root(evidence_dir: Path) -> Path | None:
    """O projeto-alvo declarado no metadata.json da run, ou None se indisponível."""
    try:
        metadata = json.loads((evidence_dir / "metadata.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    raw = metadata.get("project_path") if isinstance(metadata, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        return None
    root = Path(raw)
    return root if root.is_dir() else None


def _evidence_violations(findings: list, evidence_dir: Path) -> list[dict]:
    """Reject a finding whose evidence literal is not in the file it cites.

    A regra já existia em verify_evidence_literal.py, como script avulso que o
    agente registrava no ledger e o pipeline seguia. Nas runs 20260721-173653 e
    20260721-135111 o ledger declarou `executed` e 13 achados com evidência
    fabricada ou `file` inexistente foram gravados. Aqui a verificação bloqueia
    a escrita, como schema e proveniência.

    metadata.json ausente → degrada para vazio (a run pode rodar num harness que
    não o criou). metadata.json PRESENTE mas com project_path irresolvível
    (corrompido/ausente/dir inexistente) → falha FECHADO: toda run real grava
    project_path no init, então isso é bundle adulterado e não pode pular o gate.
    """
    if not (evidence_dir / "metadata.json").is_file():
        return []
    project_root = _project_root(evidence_dir)
    if project_root is None:
        return [{"finding_id": "*", "field": "evidence",
                 "reason": ("metadata.json presente mas project_path irresolvível "
                            "(corrompido/ausente) — não é possível verificar os "
                            "literais de evidência; escrita recusada")}]
    return [{"finding_id": fid, "field": "evidence", "reason": reason}
            for fid, reason in verify_evidence_literal.integrity_failures(findings, project_root)]


def _rule_ref_violations(findings: list, evidence_dir: Path) -> list[dict]:
    """F3.9 oracle gate: every logic.rule_ref must exist in rules_catalog.json, AND the
    catalog itself must be traceable (every source_path really exists under the project,
    no duplicate ids — validate_rules_catalog.catalog_violations).

    Catalog absent → any rule_violation is rejected (there is no oracle to
    violate). Catalog present but unreadable → fail closed only for the findings
    that cite a rule: a corrupted oracle cannot back a rule claim, but it must not
    block findings that never referenced one. Catalog present, readable, but with
    an untraceable entry (e.g. source_path pointing at a file that doesn't exist)
    fails closed for the whole write — otherwise a rule_violation could cite a
    catalog id that resolves fine while the catalog entry backing it is fabricated,
    the same class of incident _evidence_violations' docstring describes.
    project_root unresolvable degrades the same way _evidence_violations does:
    metadata.json absent → skip (harness may not have created it); metadata.json
    present but project_path unresolvable → fail closed (adulterated bundle).
    """
    path = evidence_dir / "rules_catalog.json"
    if not path.is_file():
        return validate_rules_catalog.rule_ref_violations(findings, None)
    try:
        catalog = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [{"finding_id": f.get("id", "<missing-id>"), "field": "logic.rule_ref",
                 "reason": "rules_catalog.json ilegível — referência a regra não verificável"}
                for f in findings
                if isinstance(f, dict) and isinstance(f.get("logic"), dict)
                and (f["logic"].get("rule_ref") or f["logic"].get("kind") == "rule_violation")]
    violations = validate_rules_catalog.rule_ref_violations(findings, catalog)
    if (evidence_dir / "metadata.json").is_file():
        project_root = _project_root(evidence_dir)
        if project_root is None:
            violations = violations + [{"finding_id": "*", "field": "logic.rule_ref",
                     "reason": ("metadata.json presente mas project_path irresolvível "
                                "(corrompido/ausente) — não é possível verificar o "
                                "rules_catalog.json; escrita recusada")}]
        else:
            violations = violations + [{"finding_id": "*", "field": "logic.rule_ref", "reason": reason}
                                        for reason in validate_rules_catalog.catalog_violations(
                                            catalog, project_root)]
    return violations


def main() -> None:
    """Entry point: validate dir, schema, and F4 provenance, then write atomically."""
    evidence_arg, content_file, reviewers = _parse_args(sys.argv[1:])
    evidence_dir = validate_evidence_dir(evidence_arg)
    if evidence_dir is None:
        _fail(f"error: not an evidence/<ts>/ directory: {evidence_arg}")
    src = Path(content_file)
    if not src.is_file():
        _fail(f"error: content file not found: {content_file}")
    try:
        payload = json.loads(src.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        _fail(f"error: invalid JSON payload: {exc}")
    findings = payload.get("findings") if isinstance(payload, dict) else None
    if not isinstance(findings, list):
        _fail("error: payload must be an object with a 'findings' list")
    violations = schema.validate(findings)
    if violations:
        _fail(f"error: schema violations, findings.json unchanged: {json.dumps(violations)}")
    proven = reviewers | _ledger_reviewers(evidence_dir)
    provenance = _provenance_violations(findings, proven)
    if provenance:
        _fail(f"error: provenance violations, findings.json unchanged: {json.dumps(provenance)}")
    evidence_bad = _evidence_violations(findings, evidence_dir)
    if evidence_bad:
        _fail(f"error: evidence violations, findings.json unchanged: {json.dumps(evidence_bad)}")
    rule_bad = _rule_ref_violations(findings, evidence_dir)
    if rule_bad:
        _fail(f"error: rule reference violations, findings.json unchanged: {json.dumps(rule_bad)}")
    target = evidence_dir / "findings.json"
    tmp = evidence_dir / "findings.json.tmp"
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(target)
    sys.stdout.write(json.dumps({"written": str(target), "findings": len(findings)}) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Validate the findings.json schema for White-Box QA Assessment v1.

Each finding must carry the required fields, a valid severity, a non-empty
evidence field, and a unique id. ALL violations are collected (the script does
not stop at the first one) and reported as JSON on stdout.

Usage:
    python3 validate_report_schema.py <findings_json_path>

Exit codes:
    0 - all findings valid
    1 - one or more violations (or unreadable input)
"""

import json
import sys
from pathlib import Path
from typing import Any

REQUIRED_FIELDS: tuple[str, ...] = (
    "id",
    "severity",
    "category",
    "file",
    "evidence",
    "impact",
    "root_cause_hypothesis",
    "recommendation",
    "false_positive_risk",
    "status",
    "source",
)

SEVERITY_ORDER: tuple[str, ...] = ("critical", "high", "medium", "low", "info")
VALID_SEVERITIES: frozenset[str] = frozenset(SEVERITY_ORDER)

# What the finding *is*, independent of how bad it is. The agent used to smuggle
# this into the prose of `impact` ("Nenhum — ...", "Positivo — ..."), which read
# as a formal taxonomy that did not exist. Now it is a real enum.
VALID_FINDING_TYPES: frozenset[str] = frozenset(
    {"risk", "informational", "positive"}
)

# Findings whose real severity is mitigated by an architectural assumption
# declared at the F2 gate (e.g. "the backend enforces authz"). The raw severity
# is NEVER rewritten — residual_severity only feeds the go/no-go verdict, and
# the assumption that justifies it must be stated in the open.
SECURITY_CATEGORY: str = "security"

# A finding is no longer a bare hypothesis: it must declare how far it was
# verified (detect -> investigate -> try to reproduce -> classify confidence).
VALID_VERIFICATION_STATUS: frozenset[str] = frozenset(
    {"confirmed", "partially_verified", "not_reproduced", "unverified"}
)
VALID_CONFIDENCE: frozenset[str] = frozenset({"high", "medium", "low"})

# Severities that may never ship as a bare hypothesis: a critical/high finding
# must document a verification attempt (verification_method).
GATED_SEVERITIES: frozenset[str] = frozenset({"critical", "high"})

# Verification statuses that still owe an explanation of why the finding was not
# confirmed — required so an unverified/not-reproduced claim is never silent.
UNCONFIRMED_STATUS: frozenset[str] = frozenset({"not_reproduced", "unverified"})

# The verdict an adversarial reviewer returns after *trying to refute* a finding.
VALID_REFUTATION_VERDICT: frozenset[str] = frozenset(
    {"survived", "refuted", "inconclusive"}
)

# New fields for exploitability analysis (PR-A).
EXPLOITABILITY_LEVELS: tuple[str, ...] = ("proven", "likely", "theoretical")

# Valid provenance tiers for the optional per-finding `dependency` block (F3.8).
VALID_PROVENANCE_TIER: frozenset[str] = frozenset(
    {"t1-native", "t2-osv-api", "t3-offline-snapshot"})

# F3.9 logic validation — optional per-finding `logic` block.
VALID_LOGIC_AXES: frozenset[str] = frozenset(f"L{n}" for n in range(1, 9))
VALID_LOGIC_KINDS: frozenset[str] = frozenset(
    {"rule_violation", "internal_inconsistency", "logic_gap"}
)
VALID_ORACLE_PROVENANCE: frozenset[str] = frozenset({"config", "doc", "test", "code", "none"})
# A rule_violation needs an oracle the team wrote down — never one inferred from
# the implementation under assessment.
EXTERNAL_ORACLES: frozenset[str] = frozenset({"config", "doc"})
VALID_LOGIC_SIGNALS: frozenset[str] = frozenset({
    "coverage_uncovered", "mutation_survivor", "hotspot", "test_census",
    "prior_finding", "critical_path",
})


def _load_findings(path: Path) -> list[dict[str, Any]]:
    """Load and return the findings list, exiting 1 on bad input."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"error: cannot read findings json: {exc}\n")
        sys.exit(1)
    findings = payload.get("findings")
    if not isinstance(findings, list):
        sys.stderr.write("error: 'findings' must be a list\n")
        sys.exit(1)
    return findings


def _violation(finding_id: Any, field: str, reason: str) -> dict[str, str]:
    """Build a single violation record."""
    return {"finding_id": str(finding_id), "field": field, "reason": reason}


def _check_line(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """Validate the optional `line` field (L3): real positive int or null.

    `line` is optional. When the real source line is unknown the finding must
    use `line: null` (or omit it) and locate itself via the mandatory evidence
    snippet — never fabricate a fake `line: 1`. A present line that is not a
    positive integer (0, negative, float, string, bool) is not a real line.
    """
    if "line" not in finding or finding["line"] is None:
        return []
    value = finding["line"]
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return [_violation(fid, "line", f"line must be a positive integer or null: {value!r}")]
    return []


def _nonempty(finding: dict[str, Any], field: str) -> bool:
    """Whether ``field`` holds a non-empty (after-strip) string value."""
    value = finding.get(field)
    return isinstance(value, str) and value.strip() != ""


def _check_verification(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """Validate the verification contract (detect -> verify -> classify confidence).

    Every finding must carry a ``verification_status`` from the allowed set. A
    critical/high finding must document a verification *attempt*
    (``verification_method``) — it can never ship as a bare hypothesis. Any
    finding left ``not_reproduced``/``unverified`` must say why
    (``why_not_fully_verified``), so a low-confidence claim is explicit, not
    silent. ``confidence``, when present, must be ``high``/``medium``/``low``.
    """
    found: list[dict[str, str]] = []
    status = finding.get("verification_status")
    if not (isinstance(status, str) and status.strip() != ""):
        found.append(_violation(fid, "verification_status",
                                 "missing or empty required field"))
        status = None
    elif status not in VALID_VERIFICATION_STATUS:
        found.append(_violation(fid, "verification_status",
                                 f"invalid verification_status: {status}"))
    confidence = finding.get("confidence")
    if confidence not in (None, "") and confidence not in VALID_CONFIDENCE:
        found.append(_violation(fid, "confidence", f"invalid confidence: {confidence}"))
    severity = str(finding.get("severity", "")).lower()
    if severity in GATED_SEVERITIES and not _nonempty(finding, "verification_method"):
        found.append(_violation(
            fid, "verification_method",
            "critical/high finding must document a verification attempt"))
    if status in UNCONFIRMED_STATUS and not _nonempty(finding, "why_not_fully_verified"):
        found.append(_violation(
            fid, "why_not_fully_verified",
            f"verification_status '{status}' must explain why it was not confirmed"))
    return found


def _has_confirmation_proof(finding: dict[str, Any]) -> bool:
    """Whether a ``confirmed`` finding actually carries proof of confirmation.

    Proof is one of three things, and never the assessor's own say-so:

    - ``commands_run`` — a command was executed and its output backs the claim;
    - a **located literal**: a real source ``line`` (an int, never the fabricated
      ``line: 1``) plus the ``evidence`` snippet found there. This is what proves
      a statically-read finding, e.g. a hardcoded secret;
    - an adversarial pass the finding **survived** (``refutation.verdict``).
    """
    commands = finding.get("commands_run")
    if isinstance(commands, list) and any(
        isinstance(c, str) and c.strip() for c in commands
    ):
        return True
    if isinstance(finding.get("line"), int) and _nonempty(finding, "evidence"):
        return True
    refutation = finding.get("refutation")
    if isinstance(refutation, dict) and refutation.get("verdict") == "survived":
        return True
    return False


def _check_confirmation_proof(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """``verification_status: confirmed`` must be backed by proof, not asserted.

    The verification contract used to check only that ``verification_method`` was
    *filled in* — so the same agent that raised the finding could declare it
    confirmed with a sentence, and the gate let it through. Confirmation now costs
    evidence: a command that ran, a real line that was read, or a refutation the
    finding withstood. Without it, the honest status is ``partially_verified``.
    """
    if finding.get("verification_status") != "confirmed":
        return []
    if _has_confirmation_proof(finding):
        return []
    return [_violation(
        fid, "verification_status",
        "'confirmed' needs proof — commands_run, a real line + evidence, or a "
        "survived refutation; otherwise use 'partially_verified'")]


def _check_refutation(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """A critical/high finding must survive a documented attempt to refute it.

    Finding a problem and agreeing with yourself is not verification. Every
    critical/high finding is dispatched to an adversarial reviewer whose task is
    to **destroy** it; what comes back lands in ``refutation``. A finding that was
    actually refuted may not keep shipping as critical/high — downgrade it, or
    drop it.
    """
    severity = str(finding.get("severity", "")).lower()
    if severity not in GATED_SEVERITIES:
        return []

    refutation = finding.get("refutation")
    if not isinstance(refutation, dict):
        return [_violation(
            fid, "refutation",
            "critical/high finding must carry the verdict of an adversarial "
            "refutation attempt")]

    found: list[dict[str, str]] = []
    verdict = refutation.get("verdict")
    if verdict not in VALID_REFUTATION_VERDICT:
        found.append(_violation(
            fid, "refutation.verdict", f"invalid refutation verdict: {verdict}"))
    for field in ("by", "argument"):
        value = refutation.get(field)
        if not (isinstance(value, str) and value.strip()):
            found.append(_violation(
                fid, f"refutation.{field}", "missing or empty required field"))
    if verdict == "refuted":
        found.append(_violation(
            fid, "severity",
            "a refuted finding may not ship as critical/high — downgrade its "
            "severity or withdraw it"))
    return found


def _check_refuted_status(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """Um achado refutado sai retirado, em qualquer severidade.

    `_check_refutation` cobre o caso critical/high. Abaixo disso não havia regra:
    na run 20260721-104409 o WBQA-005 era medium + refuted e foi entregue como
    aberto. O SARIF já exclui refutado; o findings.json, que é o que vai para o
    time, não excluía.
    """
    refutation = finding.get("refutation")
    if not isinstance(refutation, dict) or refutation.get("verdict") != "refuted":
        return []
    if finding.get("status") == "withdrawn":
        return []
    return [_violation(
        fid, "status",
        "achado refutado deve sair com status 'withdrawn' — a avaliação o "
        "derrubou e ele não pode chegar ao time como aberto")]


def _check_severity_reference(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """Validate the optional severity_reference field.

    When absent or null: valid — the report will render the fallback text.
    When present and not null: must be a non-empty string (a real backing).
    A blank string is rejected so an empty field cannot mask a missing reference.
    """
    value = finding.get("severity_reference", None)
    if value is None:
        return []
    if not isinstance(value, str) or value.strip() == "":
        return [_violation(fid, "severity_reference",
                           "when present and non-null, severity_reference must be a non-empty string")]
    return []


def _check_replication_steps(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """A critical/high security finding must narrate how it is reached.

    `verification_method` says how the *assessor* confirmed the finding;
    `replication_steps` says how the *developer* walks into it. A high-severity
    security claim with no reachable scenario forces the reader to reverse
    engineer the attack path from a file:line — which is exactly the gap the dev
    team reported.
    """
    severity = str(finding.get("severity", "")).lower()
    category = str(finding.get("category", "")).lower()
    if category != SECURITY_CATEGORY or severity not in GATED_SEVERITIES:
        return []
    if _nonempty(finding, "replication_steps"):
        return []
    return [_violation(
        fid, "replication_steps",
        "critical/high security finding must narrate a reproduction scenario")]


def _check_finding_type(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """Validate the optional finding_type enum (absent == `risk`)."""
    value = finding.get("finding_type")
    if value is None:
        return []
    if value not in VALID_FINDING_TYPES:
        return [_violation(fid, "finding_type", f"invalid finding_type: {value}")]
    return []


def _check_residual_severity(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """Validate the optional residual_severity / mitigated_by_assumption pair.

    A finding may be mitigated by an architectural assumption declared at the F2
    gate (typically: authorization is really enforced server-side, so a
    client-side control is cosmetic). Three invariants keep this from becoming a
    mute switch:

    1. `severity` itself is never rewritten — it stays what the evidence proves,
       and keeps its place in the severity distribution.
    2. `residual_severity` may only ever be *less* severe than `severity`.
       Mitigation lowers risk; it never raises it.
    3. Downgrading requires naming the assumption (`mitigated_by_assumption`),
       so an unverifiable self-declaration is auditable in the report instead of
       silently deciding the verdict.
    """
    residual = finding.get("residual_severity")
    assumption_given = _nonempty(finding, "mitigated_by_assumption")
    if residual is None:
        if assumption_given:
            return [_violation(
                fid, "residual_severity",
                "mitigated_by_assumption present without a residual_severity")]
        return []
    if residual not in VALID_SEVERITIES:
        return [_violation(fid, "residual_severity",
                           f"invalid residual_severity: {residual}")]
    severity = finding.get("severity")
    if severity not in VALID_SEVERITIES:
        return []  # already reported by the severity check
    found: list[dict[str, str]] = []
    if SEVERITY_ORDER.index(residual) < SEVERITY_ORDER.index(severity):
        found.append(_violation(
            fid, "residual_severity",
            f"residual_severity ({residual}) may not be more severe "
            f"than severity ({severity})"))
    if residual != severity and not assumption_given:
        found.append(_violation(
            fid, "mitigated_by_assumption",
            "downgrading to a residual_severity must name the assumption "
            "that justifies it"))
    return found


def _exploitability_violations(finding: dict[str, Any]) -> list[dict[str, str]]:
    """Structural checks only: exploitability enum, attack_path shape.

    Provenance for 'proven' (needs the exploit-runner in the ledger) lives in
    write_findings._provenance_violations, next to the reviewer-source rule.
    """
    fid = finding.get("id", "<missing-id>")
    found: list[dict[str, str]] = []
    value = finding.get("exploitability")
    if value is not None and value not in EXPLOITABILITY_LEVELS:
        found.append(_violation(fid, "exploitability", f"invalid exploitability: {value!r}"))
    path = finding.get("attack_path")
    if path is not None and not isinstance(path, list):
        found.append(_violation(fid, "attack_path", "attack_path must be a list or null"))
    return found


def _check_file_target(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """O `file` de um achado descreve o alvo, nunca a própria avaliação.

    Na run 20260721-135111, 5 dos 9 achados apontavam para
    `evidence/20260721-135111/exec_log.jsonl`. São achados reais — falha de build,
    de teste, de lint — mas sem local no código: o dev abre o caminho e não acha
    nada. Ou o achado ganha o `file:line` verdadeiro, ou é achado de processo e
    não carrega `file`.
    """
    raw = finding.get("file")
    if not isinstance(raw, str) or not raw.strip():
        return []
    primeiro = Path(raw.replace("\\", "/")).parts[0] if Path(raw.replace("\\", "/")).parts else ""
    if primeiro == "evidence" or primeiro.startswith("evidence_"):
        return [_violation(
            fid, "file",
            f"file aponta para o diretório de evidências da própria avaliação "
            f"({raw!r}); use o file:line real no projeto-alvo ou registre o "
            f"achado sem file")]
    return []


def _check_cvss(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """Optional per-finding CVSS. Both fields optional; validated when present.

    Absence keeps the current behaviour — the report already carries a
    severity→CVSS-range reference. A present score must be a real number in the
    0–10 band (bool rejected, since ``True == 1`` would slip a fake score in); a
    present vector must be a non-empty string.
    """
    found: list[dict[str, str]] = []
    vector = finding.get("cvss_vector")
    if vector is not None and not (isinstance(vector, str) and vector.strip() != ""):
        found.append(_violation(
            fid, "cvss_vector", "when present, cvss_vector must be a non-empty string"))
    score = finding.get("cvss_score")
    if score is not None:
        if isinstance(score, bool) or not isinstance(score, (int, float)) \
                or not (0.0 <= score <= 10.0):
            found.append(_violation(
                fid, "cvss_score", f"cvss_score must be a number in [0,10]: {score!r}"))
    return found


def _check_dependency(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """Optional per-finding `dependency` block (F3.8 dependency audit).

    Absent → valid. When present it must be an object; the fields the report and
    the provenance guarantee rely on are typed: ecosystem/name/installed_version
    non-empty strings, direct a real bool, provenance_tier from the known set.
    Version fields (fixed/latest) are free-form strings or null.
    """
    dep = finding.get("dependency")
    if dep is None:
        return []
    if not isinstance(dep, dict):
        return [_violation(fid, "dependency", "when present, dependency must be an object")]
    found: list[dict[str, str]] = []
    for field in ("ecosystem", "name", "installed_version"):
        value = dep.get(field)
        if not (isinstance(value, str) and value.strip()):
            found.append(_violation(
                fid, f"dependency.{field}", "must be a non-empty string"))
    if not isinstance(dep.get("direct"), bool):
        found.append(_violation(
            fid, "dependency.direct", f"must be a bool: {dep.get('direct')!r}"))
    tier = dep.get("provenance_tier")
    if tier not in VALID_PROVENANCE_TIER:
        found.append(_violation(
            fid, "dependency.provenance_tier", f"invalid provenance_tier: {tier!r}"))
    return found


def _logic_enum_violations(fid: Any, logic: dict[str, Any]) -> list[dict[str, str]]:
    """axis/kind/oracle_provenance in their enums; signals a list of known tokens."""
    found: list[dict[str, str]] = []
    for field, valid in (("axis", VALID_LOGIC_AXES), ("kind", VALID_LOGIC_KINDS),
                         ("oracle_provenance", VALID_ORACLE_PROVENANCE)):
        if logic.get(field) not in valid:
            found.append(_violation(fid, f"logic.{field}", f"invalid {field}: {logic.get(field)!r}"))
    signals = logic.get("signals")
    if signals is not None and not (
            isinstance(signals, list)
            and all(isinstance(s, str) and s in VALID_LOGIC_SIGNALS for s in signals)):
        found.append(_violation(
            fid, "logic.signals", f"must be a list of {sorted(VALID_LOGIC_SIGNALS)}: {signals!r}"))
    return found


def _check_logic(finding: dict[str, Any], fid: Any) -> list[dict[str, str]]:
    """Optional per-finding `logic` block (F3.9 validação de regras e lógica).

    Absent → valid. The rule that matters: a `rule_violation` needs a rule_ref AND
    an external oracle (config/doc) — "violates rule X" is never inferred from the
    code under assessment. A `logic_gap` is derivable from code alone, so it must
    say so (oracle_provenance none).
    """
    logic = finding.get("logic")
    if logic is None:
        return []
    if not isinstance(logic, dict):
        return [_violation(fid, "logic", "when present, logic must be an object")]
    found = _logic_enum_violations(fid, logic)
    kind, oracle = logic.get("kind"), logic.get("oracle_provenance")
    if kind == "rule_violation":
        ref = logic.get("rule_ref")
        if not (isinstance(ref, str) and ref.strip()):
            found.append(_violation(fid, "logic.rule_ref", "rule_violation requires a non-empty rule_ref"))
        if oracle not in EXTERNAL_ORACLES:
            found.append(_violation(
                fid, "logic.oracle_provenance", f"rule_violation requires a config/doc oracle: {oracle!r}"))
    if kind == "logic_gap" and oracle != "none":
        found.append(_violation(fid, "logic.oracle_provenance", f"logic_gap requires 'none': {oracle!r}"))
    return found


def _check_finding(finding: dict[str, Any]) -> list[dict[str, str]]:
    """Return all violations for a single finding."""
    found: list[dict[str, str]] = []
    fid = finding.get("id", "<missing-id>")
    for field in REQUIRED_FIELDS:
        if field not in finding or finding[field] in (None, ""):
            found.append(_violation(fid, field, "missing or empty required field"))
    severity = finding.get("severity")
    if severity is not None and severity not in VALID_SEVERITIES:
        found.append(_violation(fid, "severity", f"invalid severity: {severity}"))
    found.extend(_check_line(finding, fid))
    found.extend(_check_file_target(finding, fid))
    found.extend(_check_verification(finding, fid))
    found.extend(_check_confirmation_proof(finding, fid))
    found.extend(_check_refutation(finding, fid))
    found.extend(_check_refuted_status(finding, fid))
    found.extend(_check_severity_reference(finding, fid))
    found.extend(_check_replication_steps(finding, fid))
    found.extend(_check_finding_type(finding, fid))
    found.extend(_check_residual_severity(finding, fid))
    found.extend(_check_cvss(finding, fid))
    found.extend(_check_dependency(finding, fid))
    found.extend(_check_logic(finding, fid))
    return found


def finding_violations(finding: dict[str, Any]) -> list[dict[str, str]]:
    """Public entry point: all STRUCTURAL violations for a single finding."""
    viols = _check_finding(finding)
    viols.extend(_exploitability_violations(finding))
    return viols


def validate(findings: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Collect all violations across findings, including duplicate ids."""
    violations: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for finding in findings:
        if not isinstance(finding, dict):
            violations.append(_violation("<non-object>", "finding", "not an object"))
            continue
        violations.extend(finding_violations(finding))
        fid = finding.get("id")
        if fid is not None:
            if fid in seen_ids:
                violations.append(_violation(fid, "id", "duplicate id"))
            seen_ids.add(fid)
    return violations


def main() -> None:
    """Entry point: validate findings.json, print result, set exit code."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: validate_report_schema.py <findings_json_path>\n")
        sys.exit(1)
    path = Path(sys.argv[1]).resolve()
    if not path.is_file():
        sys.stderr.write(f"error: not a file: {path}\n")
        sys.exit(1)
    findings = _load_findings(path)
    violations = validate(findings)
    valid = not violations
    sys.stdout.write(json.dumps({"valid": valid, "violations": violations}, indent=2) + "\n")
    sys.exit(0 if valid else 1)


if __name__ == "__main__":
    main()

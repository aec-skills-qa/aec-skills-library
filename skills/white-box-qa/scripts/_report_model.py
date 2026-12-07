#!/usr/bin/env python3
"""Build inspectable content models for the White-Box QA PDFs (ReportLab pipeline).

Two profiles over the raw data from _report_data.collect():

- ``build_managerial_model`` — executive summary for PO/SM. Carries NO code or
  evidence: the dict structurally omits ``evidence``/``repro``/``recommendation``/
  ``file``/``line``/``location``/``finding_cards``. Governance is structural, not
  conditional — the managerial report cannot leak evidence because the model
  never holds it.
- ``build_technical_model`` — full report for the dev team: finding cards with
  ``file:line`` (CA-53), already-redacted evidence, repro and fix.

Pure functions, no I/O, no ReportLab. Severity/verdict logic ported verbatim
from the retired _pdf_profiles.py so the heuristics stay identical.
"""

import self_assess
import validate_rules_catalog
from _report_blocks import (
    environment, evidence_index, input_artifacts, recommendations,
    residual_risks, security_checklist)
from _report_governance import build_governance
from _report_render_common import NOT_ASSESSED

SEVERITY_ORDER = ("critical", "high", "medium", "low", "info")
NOTE = ("Avaliação Assistida — não garante cobertura exaustiva nem auditoria "
        "certificada. Escopo = plan.md aprovado.")
_VERDICT_COLOR = {
    "NO-GO": "verdict_nogo",
    "GO com ressalvas": "verdict_caveat",
    "GO": "verdict_go",
}


def _sev(finding: dict) -> str:
    """Return the finding severity lowercased, defaulting to ``info``."""
    value = str(finding.get("severity", "info")).lower()
    return value if value in SEVERITY_ORDER else "info"


def _effective_sev(finding: dict) -> str:
    """Severity used for *decisions* — residual when the finding is mitigated.

    Only the go/no-go verdict and the recommendation bucketing consume this.
    ``_counts``/``_severity_dist`` deliberately keep using the raw ``_sev`` so a
    finding mitigated by an F2 assumption still shows up at its real severity in
    the distribution: the assumption changes what the team must *act on*, never
    what the evidence *proved* (validate_report_schema enforces the pairing).
    """
    residual = str(finding.get("residual_severity", "")).lower()
    return residual if residual in SEVERITY_ORDER else _sev(finding)


def _verdict_counts(findings: list[dict]) -> dict[str, int]:
    """Tally by effective severity — the basis of the go/no-go verdict."""
    counts = {s: 0 for s in SEVERITY_ORDER}
    for finding in findings:
        counts[_effective_sev(finding)] += 1
    return counts


# Verification statuses a finding must reach to be summarized in the managerial
# report (an unverified hypothesis is never surfaced as a managerial risk).
_VERIFIED_STATUSES = ("confirmed", "partially_verified")


def _vstatus(finding: dict) -> str:
    """Verification status lowercased; absent/unknown -> ``unverified`` (CA: a
    finding with no declared verification is treated as the weakest claim)."""
    return str(finding.get("verification_status", "unverified")).lower()


def _confidence(finding: dict) -> str:
    """Confidence level lowercased, or ``n/a`` when absent/invalid."""
    value = str(finding.get("confidence", "")).lower()
    return value if value in ("high", "medium", "low") else "n/a"


def _is_verified(finding: dict) -> bool:
    """Whether the finding was confirmed or partially verified (managerial-eligible)."""
    return _vstatus(finding) in _VERIFIED_STATUSES


def _counts(findings: list[dict]) -> dict[str, int]:
    """Tally findings per severity bucket (every bucket present)."""
    counts = {s: 0 for s in SEVERITY_ORDER}
    for finding in findings:
        counts[_sev(finding)] += 1
    return counts


def _verdict(counts: dict[str, int]) -> tuple[str, str]:
    """Go/no-go heuristic: critical -> NO-GO, high -> caveats, else GO.

    Returns ``(label, color_key)``.
    """
    if counts["critical"]:
        label = "NO-GO"
    elif counts["high"]:
        label = "GO com ressalvas"
    else:
        label = "GO"
    return label, _VERDICT_COLOR[label]


def _ranked(findings: list[dict]) -> list[dict]:
    """Sort findings by severity (most severe first)."""
    return sorted(findings, key=lambda f: SEVERITY_ORDER.index(_sev(f)))


def _location(file: object, line: object) -> str:
    """Compose ``file:line`` — never a fake ``:None`` (CA-53).

    Real line unknown (``line`` is None or absent) -> ``file`` alone. No file at
    all -> ``n/a``.
    """
    if not file:
        return "n/a"
    return f"{file}:{line}" if line is not None else str(file)


def _coverage_display(data: dict) -> dict:
    """Build the coverage block: canonical %, else observed %, else n/a."""
    canonical = data.get("coverage_pct")
    observed = data.get("observed_coverage") or {}
    obs = observed.get("coverage_pct") if isinstance(observed, dict) else None
    limitation = data.get("limitation")
    if canonical is not None:
        return {"canonical_pct": canonical, "observed_pct": obs,
                "display": f"{canonical}%", "is_observed": False, "limitation": limitation}
    if obs is not None:
        return {"canonical_pct": None, "observed_pct": obs,
                "display": f"{obs}% obs.", "is_observed": True, "limitation": limitation}
    return {"canonical_pct": None, "observed_pct": None,
            "display": "n/a", "is_observed": False, "limitation": limitation}


def _severity_dist(counts: dict[str, int]) -> list[dict]:
    """One inspectable row per severity bucket (always 5, order preserved)."""
    return [{"severity": s, "count": counts[s], "color_key": s}
            for s in SEVERITY_ORDER]


def _cover(title: str, data: dict) -> dict:
    """Common cover block for both profiles."""
    return {"title": title, "project": data.get("project", "Projeto"),
            "timestamp": data.get("timestamp", "n/a"), "note": NOTE}


def _run_meta(data: dict) -> dict:
    """Run metadata feeding the derivable cover fields (id/date/period)."""
    return {"project": data.get("project"), "timestamp": data.get("timestamp")}


# ── SP-2B: indicadores, SLA, 4 métricas, inventário, rastreabilidade ──────────

# Severity model (§7.2): criteria, SLA and CVSS v3.1 score ranges. Static.
_SEVERITY_MODEL = {
    "critical": {"criteria": "Exploração imediata; impacto total em confidencialidade, integridade ou disponibilidade",
                 "sla": "Imediato — bloqueia release", "reference": "CVSS v3.1: 9.0–10.0"},
    "high":     {"criteria": "Risco significativo; exploração provável sem mitigação compensatória",
                 "sla": "Próxima sprint", "reference": "CVSS v3.1: 7.0–8.9"},
    "medium":   {"criteria": "Risco limitado; condições específicas necessárias para exploração",
                 "sla": "Backlog priorizado", "reference": "CVSS v3.1: 4.0–6.9"},
    "low":      {"criteria": "Impacto mínimo; improvável exploração de forma isolada",
                 "sla": "Backlog", "reference": "CVSS v3.1: 0.1–3.9"},
    "info":     {"criteria": "Observação informativa; sem risco direto identificado",
                 "sla": "Opcional / informativo", "reference": "CVSS v3.1: 0.0 / N/A"},
}

# What a finding *is*, orthogonal to how severe it is (§7.4). Without this the
# taxonomy leaked into the prose of `impact` ("Nenhum — ...", "Positivo — ...")
# and read to the dev team as a formal classification that was never defined.
_FINDING_TYPE_MODEL = {
    "risk": "Problema a corrigir ou aceitar formalmente.",
    "informational": "Observação de contexto; sem risco direto identificado.",
    "positive": "Boa prática já implementada; registrada para manter e replicar.",
}

# The four coverage-family metrics (§9.1): (key, label, threshold field).
_COVERAGE_METRICS = (
    ("lines", "Linhas", "lines_pct"),
    ("branches", "Branches", "branches_pct"),
    ("functions", "Funções", "functions_pct"),
    ("mutation", "Mutação", "mutation_pct"),
)


def _number(value: object) -> "int | float | None":
    """Coerce to a real number or None. bool is rejected (a metric is never a
    flag); a string/other type from a malformed artifact degrades to None so the
    comparison below can never raise (collect() surfaces raws verbatim)."""
    if isinstance(value, bool) or value is None:
        return None
    return value if isinstance(value, (int, float)) else None


def _metric_status(value: object, meta: object) -> str:
    """'ok' when value meets the meta threshold, 'abaixo' below, 'n/a' when either
    side is absent or non-numeric. Never raises — bad data is n/a, not a failure."""
    value = _number(value)
    meta = _number(meta)
    if value is None or meta is None:
        return "n/a"
    return "ok" if value >= meta else "abaixo"


def _metric_values(data: dict) -> dict:
    """The four raw coverage-family values, mutation pulled from its block."""
    mutation = data.get("mutation")
    return {
        "lines": data.get("coverage_pct"),
        "branches": data.get("branches_pct"),
        "functions": data.get("functions_pct"),
        "mutation": mutation.get("score_pct") if isinstance(mutation, dict) else None,
    }


def _coverage_metrics(data: dict) -> list[dict]:
    """One row per coverage metric: value vs configured meta + OK/abaixo status."""
    thresholds = data.get("thresholds") or {}
    values = _metric_values(data)
    rows = []
    for key, label, field in _COVERAGE_METRICS:
        value = _number(values[key])
        meta = _number(thresholds.get(field))
        rows.append({"key": key, "label": label, "value": value,
                     "meta": meta, "status": _metric_status(value, meta)})
    return rows


def _indicators(data: dict, counts: dict[str, int]) -> list[dict]:
    """Key indicators (§4.3): the four coverage metrics plus tests-failing and
    crit+high findings, each carrying its target meta and OK/abaixo status."""
    indicators = list(_coverage_metrics(data))
    test_results = data.get("test_results")
    failed = test_results.get("failed") if isinstance(test_results, dict) else None
    indicators.append({
        "key": "tests", "label": "Testes falhando", "value": failed, "meta": 0,
        "status": "n/a" if failed is None else ("ok" if failed == 0 else "abaixo"),
    })
    crit_high = counts["critical"] + counts["high"]
    indicators.append({
        "key": "crit_high_findings", "label": "Achados crít.+altos",
        "value": crit_high, "meta": 0,
        "status": "ok" if crit_high == 0 else "abaixo",
    })
    return indicators


def _sla_model() -> list[dict]:
    """Severity → criteria/SLA/reference table (always 5 rows, order preserved)."""
    return [{"severity": s, "criteria": _SEVERITY_MODEL[s]["criteria"],
             "sla": _SEVERITY_MODEL[s]["sla"], "reference": _SEVERITY_MODEL[s]["reference"],
             "color_key": s} for s in SEVERITY_ORDER]


def _finding_type_model() -> list[dict]:
    """Finding-type legend (§7.4) — always 3 rows, order preserved."""
    return [{"finding_type": t, "meaning": _FINDING_TYPE_MODEL[t]}
            for t in ("risk", "informational", "positive")]


def _test_counts(data: dict) -> "dict | None":
    """The five execution counts from test_results.json, or None when absent."""
    test_results = data.get("test_results")
    if not isinstance(test_results, dict):
        return None
    return {field: test_results.get(field)
            for field in ("planned", "executed", "passed", "failed", "blocked")}


def _inventory(data: dict) -> list[dict]:
    """Component inventory (technical only — carries source paths)."""
    return [{"name": c.get("name", "?"), "type": c.get("type", "n/a"),
             "language": c.get("language", "n/a"), "path": c.get("path", "n/a"),
             "changed": bool(c.get("changed")),
             "responsible": c.get("responsible") or "n/a",
             "notes": c.get("notes") or ""}
            for c in data.get("components", []) if isinstance(c, dict)]


def _traceability(data: dict) -> list[dict]:
    """Partial test×file traceability from the test catalog (technical only).

    The artifacts link a test to the file that DEFINES it (catalog ``suite``),
    not the file under test — hence 'partial' (CA: rastreab. parcial teste×arquivo).
    """
    test_results = data.get("test_results")
    catalog = test_results.get("catalog", []) if isinstance(test_results, dict) else []
    return [{"test": c.get("id") or c.get("name", "?"), "name": c.get("name", ""),
             "file": c.get("suite") or "n/a", "result": c.get("status", "n/a")}
            for c in catalog if isinstance(c, dict)]


def _finding_card(finding: dict) -> dict:
    """Map one finding to a technical card (evidence already redacted upstream)."""
    sev = _sev(finding)
    return {
        "id": str(finding.get("id", "?")),
        "severity": sev,
        "color_key": sev,
        "impact": finding.get("impact", "") or "",
        "location": _location(finding.get("file"), finding.get("line")),
        "evidence": finding.get("evidence", "") or "",
        # The schema field is `replication_steps`; the card used to read a
        # `repro` key that no finding ever carried, so the scenario never
        # reached the PDF — the exact gap the dev team reported.
        "replication_steps": finding.get("replication_steps"),
        "recommendation": finding.get("recommendation"),
        "finding_type": finding.get("finding_type") or "risk",
        "residual_severity": finding.get("residual_severity"),
        "mitigated_by_assumption": finding.get("mitigated_by_assumption"),
        "cwe": finding.get("cwe"),
        "cvss_score": finding.get("cvss_score"),
        "cvss_vector": finding.get("cvss_vector"),
        "false_positive_risk": finding.get("false_positive_risk", "n/a"),
        "verification_status": _vstatus(finding),
        "confidence": _confidence(finding),
        "verification_method": finding.get("verification_method") or "",
        "why_not_fully_verified": finding.get("why_not_fully_verified") or "",
        # severity_reference: embasamento da severidade (ISO/CVE/CWE/norma/regra de negócio).
        # None = sem lastro identificado; o render exibe o fallback "severidade a confirmar".
        "severity_reference": finding.get("severity_reference"),
        "severity_unconfirmed": finding.get("severity_reference") is None,
    }


# Command shapes that mean "the project's own tests actually ran". Deliberately
# broad: a false negative here would print a scary banner on a healthy run.
_TEST_MARKERS = ("test", "pytest", "jest", "karma", "spec", "vitest")


def _ran_the_tests(data: dict) -> bool:
    """Did any of the project's own test commands actually execute?"""
    for entry in data.get("exec_entries") or []:
        command = str(entry.get("command") or "").lower()
        if entry.get("status") != "executed":
            continue
        if any(marker in command for marker in _TEST_MARKERS):
            return True
    return False


# The two F4 reviewers whose pass is the diagnosis itself. If neither ran, no
# security or code-risk review happened — the report must not read as complete.
# Seen in a real run: a capable model on a harness that couldn't dispatch the
# named subagent silently produced no F4 entries, and the report never said so.
_CORE_REVIEWERS = ("security-auditor", "wbqa-code-reviewer")


def _reviewers_missing(data: dict) -> list:
    """Core F4 reviewers with no 'executed' entry in the ledger, in order."""
    ran = set()
    for entry in data.get("exec_entries") or []:
        if entry.get("status") != "executed":
            continue
        command = str(entry.get("command") or "").lower()
        ran.update(name for name in _CORE_REVIEWERS if name in command)
    return [name for name in _CORE_REVIEWERS if name not in ran]


def _cloudflare_reason(data: dict) -> str:
    """Motivo do banner: a F4.1 não rodou, ou rodou e terminou incompleta."""
    ran = any(e.get("command") == "aec-security-audit" and e.get("status", "executed") == "executed"
              for e in data.get("exec_entries") or [])
    if not ran:
        return "a auditoria aec-security-audit (F4.1) não rodou"
    run = data.get("cloudflare_run") or {}
    return f"a F4.1 terminou incompleta ({run.get('incomplete_reason') or 'sem run-metadata.json completo'})"


def _commands_failed_to_start(data: dict) -> list:
    """Approved (plan_commands.json) commands whose LAST run never started: failed_to_start or exit 127."""
    planned = set(data.get("planned_commands") or [])
    last = {}
    for entry in data.get("exec_entries") or []:
        if entry.get("command") in planned:
            last[entry["command"]] = entry
    return [command for command, entry in last.items()
            if entry.get("status") == "failed_to_start" or entry.get("exit_code") == 127]


def _cloudflare_audit_missing(data: dict) -> bool:
    """True quando a F4.1 (aec-security-audit) não terminou completa e ninguém a desligou com --no-cloudflare."""
    complete = (data.get("cloudflare_run") or {}).get("run_status") == "complete"
    for entry in data.get("exec_entries") or []:
        if "aec-security-audit" not in str(entry.get("command") or ""):
            continue
        if entry.get("status", "executed") == "executed" and complete:
            return False
        if "--no-cloudflare" in str(entry.get("limitation") or ""):
            return False
    return True


def _exploit_unvalidated(data: dict) -> bool:
    """True when --exploit was requested but no exploit-runner executed, and at
    least one finding still rests on unproven 'likely' exploitability.

    A run that asked to validate exploitability and did not is degraded: the
    'likely' findings were never fired in a sandbox, so the report must say so.
    """
    if not data.get("exploit_requested"):
        return False
    ran = any(entry.get("status") == "executed"
              and "wbqa-exploit-runner" in str(entry.get("command") or "")
              for entry in data.get("exec_entries") or [])
    likely = any(f.get("exploitability") == "likely" for f in data.get("findings") or [])
    return likely and not ran


def assessment_degradation(data: dict, score: int | None = None) -> dict:
    """Whether this run measured anything, and what it did not.

    The failure this exists to stop, seen in a real run: the confirmation prompt for
    the state-changing commands was skipped, so ``npm test --code-coverage`` never
    ran. No test of the project was executed, no line of it was covered — and the
    report still printed **"Status: GO com ressalvas"** in the executive summary,
    derived from three dependency-audit findings.

    A PO reads that line as the verdict. A verdict on code whose tests never ran is
    not a caveat to be buried in a limitations footnote at the end; it is the single
    most important fact about the document, and it belongs at the top of it.

    The verdict itself is NOT rewritten — it stays derived from findings.json, one
    rule, as it always was. What changes is that the reader is told what the number
    is worth.
    """
    ran_tests = _ran_the_tests(data)
    has_coverage = data.get("coverage_pct") is not None
    missing_reviewers = _reviewers_missing(data)
    exploit_unvalidated = _exploit_unvalidated(data)
    cloudflare_missing = _cloudflare_audit_missing(data)
    not_started = _commands_failed_to_start(data)
    no_production = self_assess.coverage_without_production(data)
    reasons = []
    if not ran_tests:
        reasons.append("nenhum teste do projeto foi executado")
    if not has_coverage:
        reasons.append("a cobertura não foi medida")
    if no_production:
        reasons.append("a cobertura não inclui código de produção")
    reasons.extend(f"o comando `{command}` não iniciou" for command in not_started)
    if missing_reviewers:
        reasons.append("a análise de diagnóstico da F4 não rodou ("
                       + ", ".join(missing_reviewers) + ")")
    if cloudflare_missing:
        reasons.append(_cloudflare_reason(data))
    if exploit_unvalidated:
        reasons.append("a exploitabilidade dos achados não foi validada em runtime")

    remediations = []
    if not ran_tests or not has_coverage:
        remediations.append("Autorize os comandos de teste (`authorized_commands` "
                            "no wbqa.config.json)")
    if no_production:
        remediations.append("rode a suíte que exercita o código de produção "
                            "(todos os projetos do runner)")
    if not_started:
        remediations.append("instale ou resolva o executável dos comandos que não iniciaram")
    if missing_reviewers:
        remediations.append("garanta que a F4 execute security-auditor e "
                            "wbqa-code-reviewer (por dispatch ou inline)")
    if cloudflare_missing:
        remediations.append("execute a F4.1 (aec-security-audit) ou desligue-a com --no-cloudflare")
    if exploit_unvalidated:
        remediations.append("rode com --exploit e Docker para validar os PoCs "
                            "em sandbox")
    if score is not None and score < 60:
        reasons.append(f"a confiança da avaliação ficou baixa ({score}/100)")
        remediations.append("veja o scorecard da F7 e reforce as dimensões fracas")
    banner = None
    if reasons:
        banner = ("AVALIAÇÃO PARCIAL — " + "; ".join(reasons) + ". "
                  "O veredito abaixo deriva apenas do que foi efetivamente "
                  "executado e dos achados registrados: o comportamento do "
                  "código NÃO foi verificado integralmente nesta execução. "
                  + "; ".join(remediations)
                  + ", e rode de novo antes de decidir sobre o release.")
    return {"degraded": bool(reasons), "reasons": reasons, "banner": banner}


def _dependency_posture(data: dict) -> dict:
    """Postura de dependências para a §19 (a partir do artefato da F3.8).

    `online` diz se a lista de dependências saiu da máquina (tiers t1/t2) — é o
    banner de disclosure que o leitor precisa para calibrar a confiança na
    cobertura de vulnerabilidades desta run.

    `outdated_assessed` (I2): a F3.8 detecta VULNERABILIDADES em toda run, mas
    "defasada" só é checada quando um resolver de `latest` foi injetado — o CLI
    não tem um hoje (ver dependency_audit.audit). Quando False, "defasada" vira
    "não avaliada" em vez de um 0 enganoso (o run nunca checou).
    """
    posture = data.get("dependency_audit") or {}
    tier = posture.get("tier", "")
    summary = posture.get("summary") or {"total": 0, "vulnerable": 0, "outdated": 0}
    outdated_assessed = bool(summary.get("outdated_assessed"))
    rows = [{
        "ecosystem": r.get("ecosystem", "?"), "name": r.get("name", "?"),
        "installed": r.get("installed_version", "?"),
        "latest": (r.get("latest") or "—") if outdated_assessed else NOT_ASSESSED,
        "status": "vulnerável" if r.get("vulns") else
                  ("defasada" if r.get("latest") and r.get("latest") != r.get("installed_version") else "ok"),
        "vulns": ", ".join(r.get("vulns") or []) or "—",
        "tier": tier,
    } for r in posture.get("table") or []]
    return {"summary": summary, "rows": rows, "tier": tier,
            "outdated_assessed": outdated_assessed,
            "online": tier in ("t1-native", "t2-osv-api")}


_LOGIC_AXIS_LABELS = {
    "L1": "Tabela de decisão", "L2": "Transição de estado", "L3": "Valor fronteira",
    "L4": "Partição de equivalência", "L5": "Invariante", "L6": "Condição composta",
    "L7": "Regra duplicada", "L8": "Numérico/temporal",
}


def _logic_findings_by_severity(data: dict) -> dict:
    """Contagem dos achados da F3.9 (source wbqa-logic) por severidade."""
    counts: dict = {}
    for finding in data.get("findings") or []:
        if isinstance(finding, dict) and finding.get("source") == "wbqa-logic":
            severity = finding.get("severity", "?")
            counts[severity] = counts.get(severity, 0) + 1
    return counts


def _logic_axes(axis_counts: dict) -> list:
    """Sempre as oito linhas L1–L8; eixo sem registro sai zerado, nunca omitido."""
    rows = []
    for axis, label in _LOGIC_AXIS_LABELS.items():
        entry = axis_counts.get(axis) if isinstance(axis_counts.get(axis), dict) else {}
        rows.append({"axis": axis, "label": label, "candidates": entry.get("candidates", 0),
                     "confirmed": entry.get("confirmed", 0), "discarded": entry.get("discarded", 0)})
    return rows


def _catalog_counts(catalog: dict) -> tuple[int, dict]:
    """rules_total/rules_by_source computed FROM the catalog (validate_rules_catalog.main
    does the same count) — never trust logic_validation.json's self-declared copy, which
    is free-form text the subagent wrote and can disagree with the catalog it describes."""
    rules = [r for r in catalog.get("rules") or [] if isinstance(r, dict)]
    by_source = {kind: sum(1 for r in rules if r.get("source_kind") == kind)
                 for kind in sorted(validate_rules_catalog.VALID_SOURCE_KINDS)}
    return len(rules), by_source


def _logic_posture(data: dict) -> dict:
    """Postura de regras e lógica para a §20 (artefatos da F3.9).

    `assessed` False → a F3.9 não produziu artefato nesta run: a seção mostra
    NOT_ASSESSED em vez de zeros (zero regra ≠ fase não executada).
    `external_oracle` False é o aviso que o leitor precisa: sem regra escrita pelo
    time (config/doc), a análise só enxerga inconsistência interna e lacunas.
    """
    validation = data.get("logic_validation")
    by_severity = _logic_findings_by_severity(data)
    if not isinstance(validation, dict):
        return {"assessed": False, "external_oracle": False, "rules_total": 0, "rules_by_source": {},
                "axes": [], "rules": [], "untested_files": [], "findings_by_severity": by_severity}
    catalog = data.get("rules_catalog") if isinstance(data.get("rules_catalog"), dict) else {}
    rules = [{"id": r.get("id", "?"), "statement": r.get("statement", "?"),
              "source": f"{r.get('source_kind', '?')}: {r.get('source_path', '?')}"}
             for r in catalog.get("rules") or [] if isinstance(r, dict)]
    rules_total, rules_by_source = _catalog_counts(catalog)
    external_oracle = (rules_by_source.get("config", 0) + rules_by_source.get("doc", 0)) > 0
    axis_counts = validation.get("axis_counts") if isinstance(validation.get("axis_counts"), dict) else {}
    return {"assessed": True, "external_oracle": external_oracle,
            "rules_total": rules_total, "rules_by_source": rules_by_source,
            "axes": _logic_axes(axis_counts), "rules": rules,
            "untested_files": validation.get("untested_files") or [],
            "findings_by_severity": by_severity}


def build_managerial_model(data: dict) -> dict:
    """Executive model for PO/SM — structurally free of code/evidence."""
    findings = data.get("findings", [])
    counts = _counts(findings)
    total = sum(counts.values())
    coverage = _coverage_display(data)
    verdict_label, verdict_key = _verdict(_verdict_counts(findings))
    # Managerial summary carries only confirmed/partially-verified findings,
    # each tagged with its confidence — an unverified hypothesis is not a
    # managerial risk (verification contract).
    top_risks = [{"label": f.get("impact") or f.get("category", "risco"),
                  "severity": _sev(f), "color_key": _sev(f),
                  "confidence": _confidence(f), "verification_status": _vstatus(f),
                  # Propaga flag de embasamento ao PDF gerencial (sufixo "severidade a confirmar").
                  "severity_unconfirmed": f.get("severity_reference") is None}
                 for f in _ranked(findings) if _is_verified(f)][:5]
    return {
        "profile": "managerial",
        "cover": _cover("White-Box QA — Sumário Gerencial", data),
        "governance": build_governance(data.get("governance"), _run_meta(data)),
        "kpis": [
            {"value": str(total), "label": "Achados", "color_key": "brand"},
            {"value": coverage["display"], "label": "Cobertura", "color_key": "brand"},
            {"value": verdict_label, "label": "Veredito", "color_key": verdict_key},
        ],
        "verdict": {"label": verdict_label, "color_key": verdict_key,
                    "callout_text": f"RECOMENDAÇÃO: {verdict_label}"},
        "severity_dist": _severity_dist(counts),
        "coverage": coverage,
        "coverage_metrics": _coverage_metrics(data),
        "indicators": _indicators(data, counts),
        "sla": _sla_model(),
        "finding_types": _finding_type_model(),
        "test_counts": _test_counts(data),
        "top_risks": top_risks,
        "residual_risks": residual_risks(data.get("limitations", []), findings),
        "exec_summary": data.get("exec_summary", "n/a"),
        "limitations": data.get("limitations", []),
        "coverage_limitation": data.get("limitation"),
        # Vem ANTES do veredito na renderização: um "GO" sobre código cujos testes
        # nunca rodaram precisa ser lido junto com o aviso, nunca sozinho.
        "confidence": self_assess.assess(data),
        "degradation": assessment_degradation(data, score=self_assess.score(data)),
        "dependency_posture": _dependency_posture(data),
        "logic_posture": _logic_posture(data),
    }


def build_technical_model(data: dict) -> dict:
    """Full technical model for the dev team — cards with file:line + evidence."""
    findings = data.get("findings", [])
    counts = _counts(findings)
    coverage = _coverage_display(data)
    verdict_label, verdict_key = _verdict(_verdict_counts(findings))
    return {
        "profile": "technical",
        "cover": _cover("White-Box QA — Relatório Técnico", data),
        "governance": build_governance(data.get("governance"), _run_meta(data)),
        "verdict": {"label": verdict_label, "color_key": verdict_key,
                    "callout_text": f"RECOMENDAÇÃO: {verdict_label}"},
        # Lido junto com o veredito, nunca depois dele: um "GO" sobre código cujos
        # testes nunca rodaram vale o que o aviso diz que vale.
        "confidence": self_assess.assess(data),
        "degradation": assessment_degradation(data, score=self_assess.score(data)),
        "coverage": coverage,
        "scope": data.get("scope", "n/a"),
        "kpis": [{"value": str(counts[s]), "label": s.capitalize(),
                  "color_key": s} for s in SEVERITY_ORDER],
        "finding_cards": [_finding_card(f) for f in _ranked(findings)],
        "exec_summary": data.get("exec_summary", "n/a"),
        "severity_dist": _severity_dist(counts),
        "coverage_metrics": _coverage_metrics(data),
        "indicators": _indicators(data, counts),
        "sla": _sla_model(),
        "finding_types": _finding_type_model(),
        "test_counts": _test_counts(data),
        "inventory": _inventory(data),
        "traceability": _traceability(data),
        "input_artifacts": input_artifacts(data.get("present_artifacts", [])),
        "environment": environment(data),
        "security_checklist": security_checklist(findings),
        "evidence_index": evidence_index(data.get("present_artifacts", []),
                                         data.get("redaction_report", {})),
        "recommendations": recommendations(findings),
        "residual_risks": residual_risks(data.get("limitations", []), findings),
        "limitations": data.get("limitations", []),
        "coverage_limitation": data.get("limitation"),
        "dependency_posture": _dependency_posture(data),
        "logic_posture": _logic_posture(data),
    }

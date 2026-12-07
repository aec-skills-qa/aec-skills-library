#!/usr/bin/env python3
"""Derived content blocks for the full White-Box QA report (SP-3B data layer).

Pure functions over the raw figures from _report_data.collect(). They shape the
artifact data behind the report sections SP-2B did not cover: input artifacts
(§6.1), environment/tools/commands (§8), the security checklist (§13.1), the
evidence index (§14.1), recommendations (§15.1) and residual risks (§16.1).
No I/O, no ReportLab. Every block degrades to an empty list / honest placeholder
when its source is absent — never raises.

Governance stays structural: the managerial model takes only the code-free block
(``residual_risks``); everything carrying a path/command/evidence (``environment``,
``evidence_index``, ``recommendations``, ``security_checklist``, ``input_artifacts``)
is technical-only.
"""

SEVERITY_ORDER = ("critical", "high", "medium", "low", "info")

# Canonical evidence artifacts, in report order, with a human label (§6.1/§14.1).
CANONICAL_ARTIFACTS = (
    ("metadata.json", "Metadados do projeto"),
    ("plan.md", "Plano aprovado (F2)"),
    ("findings.json", "Achados"),
    ("coverage.json", "Cobertura"),
    ("mutation.json", "Mutação"),
    ("test_results.json", "Resultados de teste"),
    ("components.json", "Inventário de componentes"),
    ("exec_log.jsonl", "Log de execução"),
    ("redaction_report.json", "Relatório de sanitização"),
    ("dependency_audit.json", "Postura de dependências"),
    ("rules_catalog.json", "Catálogo de regras de negócio"),
    ("logic_validation.json", "Validação de regras e lógica"),
)

# Severity → remediation urgency (§15.1 priority). Static, language-stable.
_PRIORITY = {"critical": "Imediata", "high": "Alta", "medium": "Média",
             "low": "Baixa", "info": "Opcional"}

# White-box security controls (§13.1): (key, control, question, category needles).
_SECURITY_CONTROLS = (
    ("input_validation", "Validação de entrada",
     "Entradas externas são validadas/sanitizadas?", ("valid", "input", "sanitiz")),
    ("authn_authz", "AuthN / AuthZ",
     "Autenticação e autorização são aplicadas?", ("auth", "access", "permission")),
    ("secrets", "Segredos",
     "Sem segredos/credenciais hardcoded?", ("secret", "credential", "token", "senha", "key")),
    ("injection", "Injeção",
     "Protegido contra injeção (SQL/comando/XSS)?", ("inject", "sql", "xss", "command")),
    ("pii_logging", "PII em log",
     "Dados sensíveis não são registrados em log?", ("pii", "log", "sensitive")),
)


def _sev(finding: dict) -> str:
    """Return the finding severity lowercased, defaulting to ``info``."""
    value = str(finding.get("severity", "info")).lower()
    return value if value in SEVERITY_ORDER else "info"


def input_artifacts(present: list) -> list:
    """§6.1 — one row per canonical artifact with its presence flag."""
    have = set(present or [])
    return [{"artifact": name, "label": label, "present": name in have}
            for name, label in CANONICAL_ARTIFACTS]


def _tool_rows(installed: list) -> list:
    """Map installed_tools[] to {name, ecosystem, version} rows (§8.2)."""
    return [{"name": t.get("name", "?"), "ecosystem": t.get("ecosystem", "n/a"),
             "version": t.get("version", "n/a")}
            for t in installed if isinstance(t, dict)]


def _command_rows(exec_entries: list) -> list:
    """Map exec_log entries to {etapa, comando, status} rows (§8.3)."""
    return [{"etapa": e.get("phase", "n/a"), "comando": e.get("command", ""),
             "status": e.get("status", "executed")}
            for e in exec_entries if isinstance(e, dict)]


def environment(data: dict) -> dict:
    """§8 — stack, installed tools and executed commands (technical only)."""
    return {"stack": data.get("stack", "n/a"),
            "tools": _tool_rows(data.get("installed_tools", [])),
            "commands": _command_rows(data.get("exec_entries", []))}


def _control_hits(findings: list, needles: tuple) -> int:
    """Count findings whose category/cwe text matches any control needle."""
    hits = 0
    for finding in findings:
        text = f"{finding.get('category', '')} {finding.get('cwe', '')}".lower()
        if any(needle in text for needle in needles):
            hits += 1
    return hits


def security_checklist(findings: list) -> list:
    """§13.1 — control rows; 'atenção' when a related finding exists (technical)."""
    rows = []
    for key, control, question, needles in _SECURITY_CONTROLS:
        hits = _control_hits(findings, needles)
        rows.append({"key": key, "control": control, "question": question,
                     "status": "atenção" if hits else "sem achado", "hits": hits})
    return rows


def _sanitized_flag(redaction: dict) -> str:
    """Map the global redaction verdict to a per-row sanitized label (§14.1)."""
    if not redaction:
        return "n/a"
    return "sim" if redaction.get("safe_to_export") else "não"


def evidence_index(present: list, redaction: dict) -> list:
    """§14.1 — one indexed row per present canonical artifact (technical)."""
    have = set(present or [])
    flag = _sanitized_flag(redaction)
    rows = []
    for idx, (name, label) in enumerate(
            (c for c in CANONICAL_ARTIFACTS if c[0] in have), start=1):
        rows.append({"id": f"E-{idx}", "type": label,
                     "source": f"evidence/{name}", "sanitized": flag})
    return rows


# Below this severity a recommendation is no longer about risk — it is about
# keeping the codebase consistent with the team's other projects. The dev team
# triages those differently ("só pra seguir o padrão"), so the report must not
# present them in the same list as things that actually need fixing.
_ACTIONABLE = ("critical", "high", "medium")


def _effective_sev(finding: dict) -> str:
    """Residual severity when the finding is mitigated by an F2 assumption.

    Mirrors ``_report_model._effective_sev``: a critical client-side control on
    a project whose backend really enforces authorization is a standardization
    item, not an action item.
    """
    residual = str(finding.get("residual_severity", "")).lower()
    return residual if residual in SEVERITY_ORDER else _sev(finding)


def recommendations(findings: list) -> dict:
    """§15 — recommendations split into actionable risk vs standardization.

    Same rows as before ({id, recommendation, priority, status}), partitioned by
    effective severity so the reader can tell "fix this" from "align this with
    the other projects" without re-triaging the whole list by hand.
    """
    ranked = sorted(findings, key=lambda f: SEVERITY_ORDER.index(_effective_sev(f)))
    buckets: dict = {"actionable": [], "standardization": []}
    for f in ranked:
        sev = _effective_sev(f)
        row = {"id": str(f.get("id", "?")),
               "recommendation": f.get("recommendation") or "{{Recomendação}}",
               "priority": _PRIORITY[sev],
               "status": f.get("status", "aberto")}
        key = "actionable" if sev in _ACTIONABLE else "standardization"
        buckets[key].append(row)
    return buckets


def _limitation_risks(limitations: list) -> list:
    """Scope/coverage limitations as accepted residual-risk rows (code-free)."""
    return [{"id": f"L-{i}", "risk": text,
             "cause": "Limitação de escopo/cobertura", "severity": "info",
             "mitigation": "{{Mitigação}}", "accepted": True}
            for i, text in enumerate(limitations or [], start=1)]


def residual_risks(limitations: list, findings: list) -> list:
    """§16.1 — code-free risk rows from limitations + accepted findings (shared).

    Carries no file/line/evidence/recommendation, so it is safe in BOTH models;
    ``mitigation`` is a placeholder the technical render fills from the
    recommendations block (SP-3C).
    """
    rows = _limitation_risks(limitations)
    rows.extend(
        {"id": str(f.get("id", "?")),
         "risk": f.get("impact") or f.get("category", "risco"),
         "cause": f.get("category", "n/a"), "severity": _sev(f),
         "mitigation": "{{Mitigação}}", "accepted": True}
        for f in findings if str(f.get("status", "")).lower() == "aceito")
    return rows

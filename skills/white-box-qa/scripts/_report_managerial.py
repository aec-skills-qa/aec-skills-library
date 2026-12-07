#!/usr/bin/env python3
"""The 3 managerial report sections (SP-3C assembly).

Builders over the managerial content model (build_managerial_model), which is
structurally free of code/evidence — these sections render only decision,
business risk and a code-free remediation plan. §1 Panorama (KPI cards + meta
bars + severity bars + key message), §2 Conclusões e risco de negócio, §3
Decisão, plano e aceite (verdict, severity-derived plan, DoD, signatures).

No I/O, no data logic — only flowable assembly. build_sections() concatenates
the 3 in order; MANAGERIAL_TITLES feeds the cover/TOC labels.
"""

from reportlab.platypus import Spacer

import _report_flowables as fl
from _report_render_common import (NOT_ASSESSED, NOT_INFORMED, bullets, note,
                                   section, severity_bars, subhead, table)

USABLE = fl.USABLE

# Managerial signoff names are filled at sign time, not auto-generated; shown as
# an explicit "to define" rather than a raw {{placeholder}} (CA: PDF publicável).
_TO_DEFINE = "A definir"

MANAGERIAL_TITLES = ["1 Panorama em 30 Segundos",
                     "2 Conclusões e Risco de Negócio",
                     "3 Decisão, Plano e Aceite"]

# Severity → remediation effort tier (code-free; mirrors the P/M/G legend).
_REMEDIATION = (("critical", "Imediata (P)"), ("high", "Alta (M)"),
                ("medium", "Média (G)"), ("low", "Backlog"))
_DOD = (
    "Sem achados críticos ou altos em aberto.",
    "Metas de cobertura atingidas ou exceção formal registrada.",
    "Plano de remediação priorizado e com responsáveis definidos.",
)
_MGMT_SIGNOFF = (
    {"role": "QA", "name": _TO_DEFINE, "decision": "", "date": "", "signature": ""},
    {"role": "Scrum Master", "name": _TO_DEFINE, "decision": "", "date": "", "signature": ""},
    {"role": "Product Owner", "name": _TO_DEFINE, "decision": "", "date": "", "signature": ""},
    {"role": "Gestor", "name": _TO_DEFINE, "decision": "", "date": "", "signature": ""},
)


def _dist(model: dict) -> dict:
    """Severity → count map from the severity distribution block."""
    return {d["severity"]: d["count"] for d in model["severity_dist"]}


def _passing(model: dict) -> str:
    """Passing-tests percentage from test_counts, or 'n/a' when unavailable."""
    counts = model["test_counts"]
    if not counts:
        return "n/a"
    executed, passed = counts.get("executed"), counts.get("passed")
    if not isinstance(executed, (int, float)) or not executed:
        return "n/a"
    if not isinstance(passed, (int, float)):
        return "n/a"
    return f"{passed / executed * 100:.0f}%"


def _panorama_kpis(model: dict) -> list:
    """The six one-glance KPI cards (decision, blockers, coverage, etc.)."""
    dist = _dist(model)
    verdict = model["verdict"]
    total = sum(dist.values())
    return [
        {"value": verdict["label"], "label": "Decisão", "color_key": verdict["color_key"]},
        {"value": str(dist.get("critical", 0) + dist.get("high", 0)),
         "label": "Crít+Alto", "color_key": "critical"},
        {"value": model["coverage"]["display"], "label": "Cobertura", "color_key": "brand"},
        {"value": str(total), "label": "Achados", "color_key": "brand"},
        {"value": _passing(model), "label": "Testes OK", "color_key": "brand"},
        {"value": NOT_INFORMED, "label": "Esforço", "color_key": "brand"},
    ]


def _key_message(model: dict) -> str:
    """The headline callout text (code-free)."""
    dist = _dist(model)
    blockers = dist.get("critical", 0) + dist.get("high", 0)
    return (f"<b>Mensagem-chave:</b> decisão recomendada "
            f"{fl.ptxt(model['verdict']['label'])}; {blockers} achado(s) "
            f"crítico(s)/alto(s) a tratar.")


def _degradation_callout(model: dict) -> list:
    """The partial-assessment warning for the PO/SM report, above the decision.

    This is the report a product owner reads to make a go/no-go call. If the tests
    never ran, the one thing they must not do is read the verdict as if they had.
    The banner goes above the decision callout, in the critical color.
    """
    degradation = model.get("degradation") or {}
    if not degradation.get("degraded"):
        return []
    return [fl.CalloutBox(degradation["banner"], fl.color_for("critical")),
            Spacer(1, 6)]


def m01_panorama(model: dict) -> list:
    """§1 Panorama em 30s — KPI cards, key message, meta bars, severity bars."""
    flows = section(MANAGERIAL_TITLES[0])
    flows.append(fl.KpiStrip(_panorama_kpis(model), accent="top"))
    flows.append(Spacer(1, 8))
    flows += _degradation_callout(model)
    flows.append(fl.CalloutBox(_key_message(model),
                               fl.color_for(model["verdict"]["color_key"])))
    flows += subhead("1.2 Indicadores de qualidade")
    all_none = all(m["value"] is None for m in model["coverage_metrics"])
    if all_none:
        limitation = model.get("coverage_limitation") or "Dados de cobertura não disponíveis."
        flows.append(note(f"Cobertura não disponível: {limitation}"))
    else:
        for metric in model["coverage_metrics"]:
            flows.append(fl.GoalBar(metric["label"], metric["value"], metric["meta"]))
    flows += subhead("1.3 Achados por severidade")
    flows += severity_bars(model)
    return flows


def _risk_label(risk: dict) -> str:
    """Compose the risk label for §2.2, adding a confirmation caveat when
    severity has no backing reference (severity_unconfirmed is True)."""
    label = risk.get("label", "risco")
    if risk.get("severity_unconfirmed"):
        label = f"{label} (severidade a confirmar)"
    return label


def _dependency_summary_rows(model: dict) -> list:
    """Resumo de postura de dependências (spec §8) — só o total/vulneráveis/
    defasadas, sem a tabela por-pacote (isso é técnico, §19)."""
    summary = (model.get("dependency_posture") or {}).get("summary") or {}
    outdated = str(summary.get("outdated", 0)) if summary.get("outdated_assessed") \
        else NOT_ASSESSED
    return [
        ["Dependências analisadas", str(summary.get("total", 0))],
        ["Vulneráveis", str(summary.get("vulnerable", 0))],
        ["Defasadas", outdated],
    ]


def _logic_summary_rows(model: dict) -> list:
    """Resumo gerencial da F3.9 — regras catalogadas, achados de lógica e oráculo."""
    lp = model.get("logic_posture") or {}
    if not lp.get("assessed"):
        return [["Validação de regras e lógica", NOT_ASSESSED]]
    severities = lp.get("findings_by_severity") or {}
    findings = ", ".join(f"{sev}: {n}" for sev, n in sorted(severities.items())) or "nenhum"
    oracle = "sim" if lp.get("external_oracle") else "não — análise limitada a inconsistências internas"
    return [
        ["Regras de negócio catalogadas", str(lp.get("rules_total", 0))],
        ["Achados de lógica", findings],
        ["Oráculo externo (regra escrita pelo time)", oracle],
    ]


def m02_conclusions(model: dict) -> list:
    """§2 Conclusões e risco de negócio — top risks + code-free residual risks.

    §2.2 is a paginable table (not per-risk bars): a long risk label wraps inside
    its cell instead of overflowing the left margin, and the list stays legible
    when there are many risks. Only confirmed/partially-verified risks appear,
    each with its confidence.
    """
    flows = section(MANAGERIAL_TITLES[1])
    flows += subhead("2.1 Principais conclusões")
    flows.append(note("Conclusões de negócio: Não informado pelo responsável"))
    flows += subhead("2.2 Principais riscos")
    risk_rows = [[risk["severity"].capitalize(), risk.get("confidence", "n/a"),
                  _risk_label(risk)] for risk in model["top_risks"]]
    risk_rows = risk_rows or [["—", "—",
                               "Nenhum risco confirmado ou parcialmente verificado"]]
    flows.append(table(["Severidade", "Confiança", "Risco"],
                       risk_rows, [90, 90, USABLE - 180]))
    flows += subhead("2.3 Riscos residuais")
    res_rows = [[r["id"], r["risk"], r["severity"], "sim" if r["accepted"] else "não"]
                for r in model["residual_risks"]]
    res_rows = res_rows or [["—", "Não aplicável", "—", "—"]]
    flows.append(table(["ID", "Risco", "Sev.", "Aceite"],
                       res_rows, [50, USABLE - 280, 90, 140]))
    flows += subhead("2.4 Postura de dependências")
    flows.append(table(["Indicador", "Valor"],
                       _dependency_summary_rows(model), [USABLE - 140, 140]))
    flows += subhead("2.5 Regras e lógica de negócio")
    flows.append(table(["Indicador", "Valor"], _logic_summary_rows(model), [USABLE - 140, 140]))
    return flows


def m03_decision(model: dict) -> list:
    """§3 Decisão, plano e aceite — verdict, severity-derived plan, DoD, signoff."""
    flows = section(MANAGERIAL_TITLES[2])
    verdict = model["verdict"]
    flows += subhead("3.1 Recomendação executiva")
    flows.append(fl.CalloutBox(verdict["callout_text"], fl.color_for(verdict["color_key"])))
    flows += subhead("3.2 Plano de remediação (P/M/G)")
    dist = _dist(model)
    rows = [[label, str(dist.get(sev, 0))] for sev, label in _REMEDIATION]
    flows.append(table(["Prioridade", "Achados"], rows, [200, USABLE - 200]))
    flows += subhead("3.3 Critérios de encerramento (DoD)")
    flows += bullets(_DOD)
    flows += subhead("3.4 Parecer e aceite")
    flows.append(fl.signoff_table(list(_MGMT_SIGNOFF)))
    return flows


SECTIONS = (m01_panorama, m02_conclusions, m03_decision)


def build_sections(model: dict) -> list:
    """Concatenate the 3 managerial sections in order."""
    flows = []
    for builder in SECTIONS:
        flows += builder(model)
    return flows

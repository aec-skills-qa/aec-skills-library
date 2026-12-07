#!/usr/bin/env python3
"""The 20 technical report sections, in template order (SP-3C assembly).

Each ``sNN_*`` builder turns the already-built technical content model
(_report_model.build_technical_model) into a flat list of ReportLab flowables:
one numbered SectionDivider plus the section's tables/bars/cards. Real artifact
data is consumed from the model blocks (SP-2B/SP-3B); prose-bound or
runtime-only fields render an honest editable placeholder. Static guidance
(techniques, classification rules, glossary) lives here as language-stable text.

No I/O, no data logic — only flowable assembly. build_sections() concatenates
the 20 in order; SECTION_TITLES feeds the §2 table of contents.
"""

from reportlab.platypus import Spacer

import _report_flowables as fl
from _report_render_common import (NO_DATA, NOT_ASSESSED, NOT_EXECUTED,
                                   NOT_INFORMED, bullets, cell, final_text,
                                   line, note, rows_or_empty, section,
                                   severity_bars, subhead, table)

USABLE = fl.USABLE

SECTION_TITLES = [
    "1 Controle do Documento", "2 Índice", "3 Como Usar Este Relatório",
    "4 Sumário Executivo", "5 Escopo, Objetivos e Premissas",
    "6 Referências Técnicas e Base Analisada", "7 Metodologia",
    "8 Ambiente, Ferramentas e Configuração", "9 Cobertura de Código",
    "10 Casos de Teste", "11 Execução e Resultados", "12 Achados Técnicos",
    "13 Segurança Caixa-Branca", "14 Evidências",
    "15 Recomendações e Plano de Correção",
    "16 Riscos Residuais, Limitações e Exceções", "17 Conclusão e Aceite",
    "18 Anexos", "19 Postura de Dependências", "20 Regras e Lógica de Negócio",
]

# ── Static, language-stable content (no artifact source) ──────────────────────
_HOW_TO_USE = (
    "Cada achado deve ter evidência sanitizada e passo de reprodução.",
    "A decisão GO/COND/NO-GO deve ser explícita e justificada.",
)
_QUALITY_CRITERIA = (
    ("Rastreabilidade", "Todo achado liga a arquivo/evidência?"),
    ("Reprodutibilidade", "Há passos para reproduzir?"),
    ("Cobertura", "As metas de cobertura foram avaliadas?"),
    ("Sanitização", "Segredos/PII foram redigidos?"),
    ("Decisão clara", "O veredito está explícito?"),
)
_TECHNIQUES = (
    ("Análise estática / linter", "Detectar defeitos sem executar o código"),
    ("SAST", "Identificar vulnerabilidades no código-fonte"),
    ("Cobertura", "Medir linhas/branches/funções exercitadas"),
    ("Mutation testing", "Avaliar a força da suíte de testes"),
    ("Revisão manual", "Validar caminhos críticos e lógica de negócio"),
)
_CLASS_RULES = (
    "Severidade reflete impacto técnico e exposição.",
    "Falso-positivo provável é sinalizado, não descartado em silêncio.",
    "Achado sem evidência não entra no relatório.",
)
_ASSERTS_GUIDANCE = (
    "Asserts verificam comportamento observável, não implementação.",
    "Cada caso tem entrada, ação e resultado esperado explícitos.",
)
_CLOSURE_CRITERIA = (
    "Achados críticos e altos corrigidos ou formalmente aceitos.",
    "Metas de cobertura atingidas ou exceção registrada.",
)
_GLOSSARY = (
    ("Branch coverage", "Percentual de ramos de decisão exercitados"),
    ("Mutation score", "Percentual de mutantes mortos pela suíte"),
    ("CWE", "Common Weakness Enumeration — taxonomia de fraquezas"),
    ("Falso-positivo", "Achado reportado que não é defeito real"),
)
_SIGNOFF_ROWS = (
    {"role": "QA", "name": NOT_INFORMED, "decision": "", "date": "", "signature": ""},
    {"role": "Scrum Master", "name": NOT_INFORMED, "decision": "", "date": "", "signature": ""},
    {"role": "Product Owner", "name": NOT_INFORMED, "decision": "", "date": "", "signature": ""},
    {"role": "Gestor", "name": NOT_INFORMED, "decision": "", "date": "", "signature": ""},
)


# ── Section-local table builders ──────────────────────────────────────────────
def _inventory_table(model: dict):
    """§6.2 component inventory table (placeholder row when empty)."""
    rows = [[c["name"], c["type"], c["language"], c["path"],
             "sim" if c["changed"] else "não"] for c in model["inventory"]]
    return table(["Componente", "Tipo", "Linguagem", "Caminho", "Alt?"],
                 rows_or_empty(rows, 5), [110, 70, 80, USABLE - 300, 40])


def _traceability_table(model: dict):
    """§6.3/§10.1 partial test×file traceability table (placeholder when empty)."""
    rows = [[t["test"], t["name"], t["file"], t["result"]]
            for t in model["traceability"]]
    return table(["Teste", "Nome", "Arquivo", "Resultado"],
                 rows_or_empty(rows, 4), [80, USABLE - 330, 150, 100])


def _gov(model: dict) -> dict:
    """Governance values keyed by field key (for cross-section reuse)."""
    return {f["key"]: f["value"] for f in model["governance"]["fields"]}


# ── §1–§19 builders ───────────────────────────────────────────────────────────
def s01_doc_control(model: dict) -> list:
    """§1 Controle do Documento — governance fields + version/approval (no gaps)."""
    flows = section(SECTION_TITLES[0])
    rows = [[f["label"], final_text(f["value"], NOT_INFORMED)]
            for f in model["governance"]["fields"]]
    flows.append(table(["Campo", "Valor"], rows, [170, USABLE - 170]))
    gov = _gov(model)
    report_date = final_text(gov.get("report_date"), "")
    versao = (f"1.0 — {report_date} — geração automática WBQA" if report_date
              else "1.0 — geração automática WBQA")
    flows += subhead("1.2 Histórico de versões")
    flows.append(note(f"Histórico de versões: {versao}"))
    flows += subhead("1.3 Distribuição e aprovações")
    flows.append(note(f"Distribuição e aprovações: {final_text(gov.get('approvers'), NOT_INFORMED)}"))
    return flows


def s02_toc(model: dict) -> list:
    """§2 Índice — table of contents over the 18 section titles."""
    return section(SECTION_TITLES[1]) + [fl.toc(SECTION_TITLES)]


def s03_how_to_use(model: dict) -> list:
    """§3 Como Usar — publish checklist + minimum-quality criteria table."""
    flows = section(SECTION_TITLES[2])
    flows += bullets(_HOW_TO_USE)
    flows += subhead("3.2 Critérios mínimos de qualidade")
    rows = [[crit, question, NOT_ASSESSED] for crit, question in _QUALITY_CRITERIA]
    flows.append(table(["Critério", "Pergunta de validação", "Status"],
                       rows, [120, 250, USABLE - 370]))
    return flows


def _exec_kpis(model: dict) -> list:
    """The three executive KPI cards (coverage, total findings, decision)."""
    total = sum(d["count"] for d in model["severity_dist"])
    verdict = model["verdict"]
    return [{"value": model["coverage"]["display"], "label": "Cobertura",
             "color_key": "brand"},
            {"value": str(total), "label": "Achados", "color_key": "brand"},
            {"value": verdict["label"], "label": "Decisão",
             "color_key": verdict["color_key"]}]


def _indicators_table(model: dict):
    """§4.3 key-indicator table (value vs meta + status)."""
    rows = [[i["label"], cell(i["value"]), cell(i["meta"]), i["status"]]
            for i in model["indicators"]]
    return table(["Indicador", "Valor", "Meta", "Status"],
                 rows, [180, 90, 90, USABLE - 360])


def _degradation_callout(model: dict) -> list:
    """The partial-assessment warning, drawn ABOVE the verdict.

    It goes above on purpose. A run whose tests never executed still prints a
    verdict — derived, correctly, from the findings that *were* collected. But a
    reader who sees "GO com ressalvas" first and finds the caveat three pages later
    has already made the decision. The warning must be impossible to read the
    verdict without.
    """
    degradation = model.get("degradation") or {}
    if not degradation.get("degraded"):
        return []
    return [fl.CalloutBox(degradation["banner"], fl.color_for("critical")),
            Spacer(1, 6)]


def s04_exec_summary(model: dict) -> list:
    """§4 Sumário Executivo — KPI strip, verdict callout, indicators, severity."""
    flows = section(SECTION_TITLES[3])
    flows.append(fl.KpiStrip(_exec_kpis(model), accent="top"))
    flows.append(Spacer(1, 8))
    flows += _degradation_callout(model)
    verdict = model["verdict"]
    flows.append(fl.CalloutBox(verdict["callout_text"], fl.color_for(verdict["color_key"])))
    flows += subhead("4.3 Indicadores-chave")
    flows.append(_indicators_table(model))
    flows += subhead("4.6 Distribuição por severidade")
    flows += severity_bars(model)
    return flows


def s05_scope(model: dict) -> list:
    """§5 Escopo — approved scope + reused objective + honest assumptions."""
    flows = section(SECTION_TITLES[4])
    flows.append(line(f"Escopo (plan.md aprovado): {model.get('scope', 'n/a')}"))
    gov = _gov(model)
    flows += subhead("5.1 Objetivos")
    flows.append(note(f"Objetivos: {final_text(gov.get('assessment_objective'), NO_DATA)}"))
    flows += subhead("5.4 Premissas e dependências")
    flows.append(note(f"Premissas e dependências: {NO_DATA}"))
    return flows


def s06_references(model: dict) -> list:
    """§6 Referências Técnicas — input artifacts, inventory, traceability."""
    flows = section(SECTION_TITLES[5])
    flows += subhead("6.1 Artefatos de entrada")
    rows = [[a["artifact"], a["label"], "sim" if a["present"] else "não"]
            for a in model["input_artifacts"]]
    flows.append(table(["Artefato", "Descrição", "Presente"],
                       rows, [150, 240, USABLE - 390]))
    flows += subhead("6.2 Inventário de componentes")
    flows.append(_inventory_table(model))
    flows += subhead("6.3 Rastreabilidade (parcial teste×arquivo)")
    flows.append(_traceability_table(model))
    return flows


def s07_methodology(model: dict) -> list:
    """§7 Metodologia — techniques, severity→SLA, classification rules."""
    flows = section(SECTION_TITLES[6])
    flows += subhead("7.1 Técnicas aplicadas")
    flows.append(table(["Técnica", "Objetivo"], list(_TECHNIQUES), [190, USABLE - 190]))
    flows += subhead("7.2 Modelo de severidade e SLA")
    rows = [[s["severity"].capitalize(), s["criteria"], s["sla"], s["reference"]]
            for s in model["sla"]]
    flows.append(table(["Severidade", "Critérios", "SLA sugerido", "Referência"],
                       rows, [70, USABLE - 330, 110, 150]))
    flows += subhead("7.3 Regras de classificação")
    flows += bullets(_CLASS_RULES)
    flows += subhead("7.4 Tipos de achado")
    flows.append(table(["Tipo", "Significado"],
                       [[t["finding_type"], t["meaning"]]
                        for t in model["finding_types"]],
                       [120, USABLE - 120]))
    return flows


def s08_environment(model: dict) -> list:
    """§8 Ambiente — stack, installed tools, executed commands."""
    env = model["environment"]
    flows = section(SECTION_TITLES[7])
    flows.append(line(f"Stack: {env['stack']}"))
    flows += subhead("8.2 Ferramentas")
    trows = [[t["name"], t["ecosystem"], t["version"]] for t in env["tools"]]
    flows.append(table(["Ferramenta", "Ecossistema", "Versão"],
                       rows_or_empty(trows, 3), [180, 140, USABLE - 320]))
    flows += subhead("8.3 Comandos de execução")
    crows = [[c["etapa"], c["comando"], c["status"]] for c in env["commands"]]
    flows.append(table(["Etapa", "Comando", "Status"],
                       rows_or_empty(crows, 3), [70, USABLE - 200, 130]))
    return flows


def s09_coverage(model: dict) -> list:
    """§9 Cobertura — meta goal bars, per-metric table, critical-gap placeholder."""
    flows = section(SECTION_TITLES[8])
    all_none = all(m["value"] is None for m in model["coverage_metrics"])
    if all_none:
        limitation = model.get("coverage_limitation") or "Dados de cobertura não disponíveis para este projeto."
        flows.append(note(f"Cobertura não disponível: {limitation} — Configure o runner de testes "
                          "para emitir relatório estruturado (lcov.info ou coverage-summary.json)."))
    else:
        for metric in model["coverage_metrics"]:
            flows.append(fl.GoalBar(metric["label"], metric["value"], metric["meta"]))
    flows += subhead("9.1 Resumo por métrica")
    rows = [[m["label"], cell(m["value"]), cell(m["meta"]), m["status"]]
            for m in model["coverage_metrics"]]
    flows.append(table(["Métrica", "Resultado", "Meta", "Status"],
                       rows, [150, 100, 100, USABLE - 350]))
    flows.append(note("Cobertura de ramo não equivale a cobertura de condição ou de condição "
                      "múltipla, e cobertura estrutural não detecta requisito ausente — a "
                      "validação das regras de negócio está na §20."))
    flows += subhead("9.4 Lacunas críticas")
    flows.append(note(f"Lacunas críticas: {NO_DATA}"))
    return flows


def s10_test_cases(model: dict) -> list:
    """§10 Casos de Teste — catalog (traceability) + asserts guidance."""
    flows = section(SECTION_TITLES[9])
    flows += subhead("10.1 Catálogo")
    flows.append(_traceability_table(model))
    flows += subhead("10.3 Qualidade dos asserts")
    flows += bullets(_ASSERTS_GUIDANCE)
    return flows


def s11_execution(model: dict) -> list:
    """§11 Execução — the five test-execution counts (placeholder when absent)."""
    flows = section(SECTION_TITLES[10])
    counts = model["test_counts"]
    if counts:
        rows = [["Planejados", cell(counts["planned"])],
                ["Executados", cell(counts["executed"])],
                ["Passaram", cell(counts["passed"])],
                ["Falharam", cell(counts["failed"])],
                ["Bloqueados", cell(counts["blocked"])]]
    else:
        rows = [["Resultados de execução", NOT_EXECUTED]]
    flows.append(table(["Grupo", "Quantidade"], rows, [180, USABLE - 180]))
    return flows


def s12_findings(model: dict) -> list:
    """§12 Achados Técnicos — one finding card per finding (with CWE line)."""
    flows = section(SECTION_TITLES[11])
    cards = model["finding_cards"]
    if not cards:
        flows.append(note("Nenhum achado técnico registrado."))
        return flows
    for card in cards:
        flows.append(fl.finding_card(card))
        flows.append(Spacer(1, 6))
    return flows


def s13_security(model: dict) -> list:
    """§13 Segurança — white-box control checklist + data-flow placeholder."""
    flows = section(SECTION_TITLES[12])
    flows += subhead("13.1 Checklist")
    rows = [[r["control"], r["question"], r["status"]]
            for r in model["security_checklist"]]
    flows.append(table(["Controle", "Pergunta", "Status"],
                       rows, [130, 250, USABLE - 380]))
    flows += subhead("13.2 Fluxo de dados sensíveis")
    flows.append(note(f"Fluxo de dados sensíveis: {NOT_ASSESSED}"))
    return flows


def s14_evidence(model: dict) -> list:
    """§14 Evidências — indexed evidence artifacts with sanitization flag."""
    flows = section(SECTION_TITLES[13])
    rows = [[r["id"], r["type"], r["source"], r["sanitized"]]
            for r in model["evidence_index"]]
    flows.append(table(["ID", "Tipo", "Origem", "Sanitizada"],
                       rows_or_empty(rows, 4), [50, 150, USABLE - 330, 130]))
    return flows


def _recommendation_table(bucket: list) -> list:
    """One recommendation table (shared shape for both §15 buckets)."""
    rows = [[r["id"], final_text(r["recommendation"], NOT_INFORMED),
             r["priority"], r["status"]] for r in bucket]
    return [table(["ID", "Recomendação", "Prioridade", "Status"],
                  rows_or_empty(rows, 4), [50, USABLE - 280, 110, 120])]


def s15_recommendations(model: dict) -> list:
    """§15 Recomendações — actionable risk vs standardization + closure criteria.

    Split so the reader is not forced to re-triage a flat list: what must be
    fixed, and what only aligns this project with the team's other projects.
    """
    recs = model["recommendations"]
    flows = section(SECTION_TITLES[14])
    flows += subhead("15.1 Acionável (risco)")
    flows += _recommendation_table(recs["actionable"])
    flows += subhead("15.2 Padronização/consistência")
    flows += _recommendation_table(recs["standardization"])
    flows += subhead("15.3 Critérios de encerramento")
    flows += bullets(_CLOSURE_CRITERIA)
    return flows


def s16_residual(model: dict) -> list:
    """§16 Riscos Residuais — code-free residual risks + limitations."""
    flows = section(SECTION_TITLES[15])
    rows = [[r["id"], r["risk"], r["cause"], r["severity"],
             final_text(r["mitigation"], NO_DATA)]
            for r in model["residual_risks"]]
    flows.append(table(["ID", "Risco", "Causa", "Sev.", "Mitigação"],
                       rows_or_empty(rows, 5), [50, USABLE - 360, 140, 60, 110]))
    flows += subhead("16.2 Limitações")
    limits = [note(f"limitação: {text}") for text in model["limitations"]]
    flows += limits or [note(f"Limitações: {NO_DATA}")]
    return flows


def s17_conclusion(model: dict) -> list:
    """§17 Conclusão e Aceite — verdict callout + signatures table."""
    flows = section(SECTION_TITLES[16])
    verdict = model["verdict"]
    flows.append(fl.CalloutBox(verdict["callout_text"], fl.color_for(verdict["color_key"])))
    flows.append(note(f"Conclusão técnica: {NO_DATA}"))
    flows += subhead("17.3 Assinaturas")
    flows.append(fl.signoff_table(list(_SIGNOFF_ROWS)))
    return flows


def s18_appendices(model: dict) -> list:
    """§18 Anexos — static glossary (empty supplementary matrices are omitted)."""
    flows = section(SECTION_TITLES[17])
    flows += subhead("A. Glossário")
    flows.append(table(["Termo", "Definição"], list(_GLOSSARY), [150, USABLE - 150]))
    return flows


def s19_dependencies(model: dict) -> list:
    """§19 Postura de Dependências — resumo + tabela (F3.8)."""
    flows = section(SECTION_TITLES[18])
    dp = model["dependency_posture"]
    s = dp["summary"]
    outdated_cell = cell(s.get("outdated", 0)) if dp["outdated_assessed"] else NOT_ASSESSED
    flows += subhead("19.1 Resumo")
    flows.append(table(
        ["Dependências", "Vulneráveis", "Defasadas", "Fonte"],
        [[cell(s.get("total", 0)), cell(s.get("vulnerable", 0)),
          outdated_cell, dp["tier"] or NOT_ASSESSED]],
        [140, 110, 110, USABLE - 360]))
    if dp["online"]:
        flows.append(note("Disclosure: a lista de dependências foi enviada a "
                          "fontes externas (osv.dev / GitHub Advisory) nesta run."))
    flows += subhead("19.2 Inventário")
    rows = [[r["ecosystem"], r["name"], r["installed"], r["latest"],
             r["status"], r["vulns"]] for r in dp["rows"]]
    flows.append(table(
        ["Ecossistema", "Pacote", "Versão", "Latest", "Status", "CVE/GHSA"],
        rows_or_empty(rows, 6), [90, 130, 70, 70, 80, USABLE - 440]))
    return flows


def s20_logic(model: dict) -> list:
    """§20 Regras e Lógica de Negócio — oráculo, eixos L1–L8, catálogo (F3.9)."""
    flows = section(SECTION_TITLES[19])
    lp = model["logic_posture"]
    if not lp["assessed"]:
        flows.append(note(f"Validação de regras e lógica: {NOT_ASSESSED} — a F3.9 não "
                          "produziu logic_validation.json nesta run."))
        return flows
    src = lp["rules_by_source"]
    flows += subhead("20.1 Resumo")
    flows.append(table(
        ["Regras", "config", "doc", "test", "code", "Oráculo externo"],
        [[cell(lp["rules_total"]), cell(src.get("config", 0)), cell(src.get("doc", 0)),
          cell(src.get("test", 0)), cell(src.get("code", 0)),
          "sim" if lp["external_oracle"] else "não"]],
        [70, 60, 60, 60, 60, USABLE - 310]))
    if not lp["external_oracle"]:
        flows.append(note("Sem regra de negócio escrita pelo time (config/doc): a análise se "
                          "limita a inconsistências internas e lacunas lógicas — nenhuma "
                          "violação de regra pôde ser afirmada."))
    flows += subhead("20.2 Contagem por eixo")
    flows.append(table(
        ["Eixo", "Técnica", "Candidatos", "Confirmados", "Descartados"],
        [[a["axis"], a["label"], cell(a["candidates"]), cell(a["confirmed"]), cell(a["discarded"])]
         for a in lp["axes"]],
        [50, USABLE - 290, 80, 80, 80]))
    flows += subhead("20.3 Catálogo de regras")
    flows.append(table(["ID", "Regra", "Fonte"],
                       rows_or_empty([[r["id"], r["statement"], r["source"]] for r in lp["rules"]], 3),
                       [60, USABLE - 220, 160]))
    flows += subhead("20.4 Arquivos críticos sem teste relacionado")
    flows.append(table(["Arquivo"], rows_or_empty([[f] for f in lp["untested_files"]], 1), [USABLE]))
    return flows


SECTIONS = (
    s01_doc_control, s02_toc, s03_how_to_use, s04_exec_summary, s05_scope,
    s06_references, s07_methodology, s08_environment, s09_coverage,
    s10_test_cases, s11_execution, s12_findings, s13_security, s14_evidence,
    s15_recommendations, s16_residual, s17_conclusion, s18_appendices,
    s19_dependencies, s20_logic,
)


def build_sections(model: dict) -> list:
    """Concatenate the 19 technical sections in template order."""
    flows = []
    for builder in SECTIONS:
        flows += builder(model)
    return flows

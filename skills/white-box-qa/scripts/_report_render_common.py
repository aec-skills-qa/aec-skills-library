#!/usr/bin/env python3
"""Shared render helpers for the full White-Box QA report (SP-3C).

Small flowable factories the §-section builders reuse: a numbered section
divider, a bold sub-heading, plain/note lines, bullet lists, the zebra table
shortcut, and the shared cover story (badge + metadata + Objetivo + optional
decision/risk seals). Keeping these here lets _report_sections.py (technical) and
_report_managerial.py (managerial) stay small and free of duplicated styling.

No I/O, no data logic — only ReportLab flowable assembly over an already-built
content model from _report_model.py.
"""

from reportlab.platypus import NextPageTemplate, PageBreak, Paragraph, Spacer

import _report_flowables as fl

LINE = fl.ParagraphStyle("wbqaLine", fontSize=9.5, leading=13,
                         textColor=fl.TEXT_SECONDARY, fontName="Helvetica")
NOTE = fl.ParagraphStyle("wbqaNote", fontSize=8, leading=11,
                         textColor=fl.TEXT_MUTED, fontName="Helvetica-Oblique")
SUBHEAD = fl.ParagraphStyle("wbqaSub", fontSize=9.5, leading=13,
                            textColor=fl.TEXT_PRIMARY, fontName="Helvetica-Bold")

# Honest final text for an unfilled value. The PDF is a published deliverable, so
# a raw {{...}} never survives: a missing value degrades to one of these, by the
# NATURE of the gap (CA: PDF publicável, zero placeholder).
NOT_INFORMED = "Não informado"        # not collected
NOT_APPLICABLE = "Não aplicável"       # out of scope
NOT_EXECUTED = "Não executado"         # step did not run
NO_DATA = "Sem dados coletados"        # no evidence gathered
NOT_ASSESSED = "Não avaliado neste ciclo"  # not evaluated this cycle


def is_raw_placeholder(value: object) -> bool:
    """Whether ``value`` is a raw ``{{...}}`` editable gap (never published)."""
    return isinstance(value, str) and value.strip().startswith("{{")


def final_text(value: object, default: str = NOT_INFORMED) -> str:
    """Published-safe text: a raw placeholder / blank / non-string -> ``default``.

    Keeps any real answered value (trimmed) and guarantees the output is never an
    editable gap. Applies to BOTH profiles now (the technical PDF is also final).
    """
    if not isinstance(value, str) or not value.strip() or is_raw_placeholder(value):
        return default
    return value.strip()


# Back-compat alias: the managerial cover still calls mgmt_text.
mgmt_text = final_text

# Cover metadata slots drawn from the governance block, in template order. The
# cover is a MANDATORY part of the report — it shows the full canonical contract
# (id, who/what/how-sensitive, decision context, derived date/period). Required
# fields are gated by build_pdf_report; the rest are derived or "Não aplicável".
_COVER_META = ("report_id", "product_squad", "qa_responsible", "classification",
               "sprint_release", "target_environment", "assessment_objective",
               "expected_decision", "approvers", "period", "report_date")

# Verdict color_key → (overall-risk label, risk color_key) for the cover seal.
_RISK_SEAL = {"verdict_go": ("BAIXO", "low"),
              "verdict_caveat": ("MÉDIO", "medium"),
              "verdict_nogo": ("ALTO", "critical")}


def section(title: str) -> list:
    """A numbered top-level section: its divider plus a small gap."""
    return [fl.SectionDivider(title), Spacer(1, 4)]


def subhead(text: str) -> list:
    """A bold subsection heading (does not inflate the section-divider count)."""
    return [Spacer(1, 3), Paragraph(fl.ptxt(text), SUBHEAD), Spacer(1, 2)]


def line(text: str) -> Paragraph:
    """A plain body line with dynamic text escaped."""
    return Paragraph(fl.ptxt(text), LINE)


def note(text: str) -> Paragraph:
    """A muted oblique note line."""
    return Paragraph(fl.ptxt(text), NOTE)


def bullets(items: list) -> list:
    """One body line per bullet (empty list → empty)."""
    return [Paragraph("• " + fl.ptxt(item), LINE) for item in items]


def table(header: list, rows: list, col_widths: list):
    """Zebra table from a header row and body rows (header always shown)."""
    return fl.zebra_table([header, *rows], col_widths)


def cell(value: object) -> str:
    """Render a possibly-None figure as text ('n/a' for None)."""
    return "n/a" if value is None else str(value)


def rows_or_empty(rows: list, ncols: int) -> list:
    """Body rows, or a single honest 'no data' row when there is no data."""
    return rows or [[NO_DATA] + [""] * (ncols - 1)]


def severity_bars(model: dict) -> list:
    """One SeverityBar per severity bucket (shared by §4 and managerial §1)."""
    total = sum(d["count"] for d in model["severity_dist"])
    return [fl.SeverityBar(d["severity"].capitalize(), d["count"], total,
                           d["color_key"]) for d in model["severity_dist"]]


def _cover_meta_rows(model: dict) -> list:
    """The cover metadata rows pulled from the governance fields.

    The cover (capa) of BOTH reports must never show a raw ``{{Label}}`` gap:
    any residual placeholder degrades to "Não informado". In a produced report
    this is only a safety net — build_pdf_report blocks on a missing required
    field and the derivable fields (id/date/period) are auto-filled — so a real
    cover carries collected/derived/"Não aplicável" values, never a placeholder.
    """
    fields = {f["key"]: f["value"] for f in model["governance"]["fields"]}
    labels = {f["key"]: f["label"] for f in model["governance"]["fields"]}
    rows = []
    for key in _COVER_META:
        if key not in fields:
            continue
        rows.append([labels[key], mgmt_text(fields[key])])
    return rows


def _seals(model: dict) -> tuple:
    """Decision + overall-risk seal dicts derived from the model verdict."""
    verdict = model["verdict"]
    decision = {"label": "Decisão recomendada", "value": verdict["label"],
                "color_key": verdict["color_key"]}
    risk_label, risk_key = _RISK_SEAL.get(verdict["color_key"], ("n/a", "brand"))
    risk = {"label": "Risco geral", "value": risk_label, "color_key": risk_key}
    return decision, risk


def document_control_story(model: dict, badge: str, with_seals: bool) -> list:
    """Page-1 cover frame anchor + Page-2 'Controle do Documento' (the document-control metadata table).

    The graphic cover (page 1) is painted by the 'cover' PageTemplate's onPage,
    so the story carries no flowable for it beyond a 1pt anchor that forces page 1
    to materialize; it then switches to the 'body' template and renders the old
    cover-table as page 2 = Controle do Documento, before the content (page 3+).
    """
    cover = model["cover"]
    decision, risk = _seals(model) if with_seals else (None, None)
    block = fl.cover_block(
        title=cover["title"], badge=badge, metadata_rows=_cover_meta_rows(model),
        objetivo=cover.get("note", ""), decision=decision, risk=risk)
    return [Spacer(1, 1), NextPageTemplate("body"), PageBreak(),
            fl.SectionDivider("Controle do Documento"), Spacer(1, 4),
            *block, PageBreak()]

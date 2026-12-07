#!/usr/bin/env python3
"""Render a White-Box QA content model into the full PDF via ReportLab (SP-3C/PR-B).

Assembles the two reports from the inspectable content model (_report_model):
technical = graphic cover (page 1) + Controle do Documento (page 2) + the 18
template sections (page 3+); managerial = graphic cover (with decision/risk
seals on page 2) + the 3 executive sections. A BaseDocTemplate carries two
PageTemplates: 'cover' (full-bleed, no header/footer, paints the graphic cover)
and 'body' (normal frame with the page header/footer).

Usage (as a library):
    from render_report import render_pdf
    pdf_bytes = render_pdf(model, output_path)
"""

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate

import _report_cover as cover_mod
import _report_flowables as fl
import _report_fonts
import _report_managerial as mgmt
import _report_sections as sections
from _report_render_common import document_control_story

_TECH_BADGE = "WHITE-BOX TEST REPORT"
_MGMT_BADGE = "RESUMO GERENCIAL"


def technical_story(model: dict) -> list:
    """Cover/control anchor + the 18 technical sections, in template order."""
    return document_control_story(model, _TECH_BADGE, with_seals=False) + \
        sections.build_sections(model)


def managerial_story(model: dict) -> list:
    """Cover/control anchor (with seals) + the 3 managerial sections."""
    return document_control_story(model, _MGMT_BADGE, with_seals=True) + \
        mgmt.build_sections(model)


_STORIES = {"managerial": managerial_story, "technical": technical_story}


def render_pdf(model: dict, output_path: Path) -> bytes:
    """Build the PDF for ``model`` at output_path and return its bytes."""
    # Embed the fonts before building so the PDF renders identically on any viewer;
    # best-effort — degrades to the built-in standard-14 when no TTF is found.
    _report_fonts.ensure_embedded_fonts()
    profile = model.get("profile")
    builder = _STORIES.get(profile)
    if builder is None:
        raise ValueError(f"unknown report profile: {profile!r}")
    cover = model["cover"]
    output_path = Path(output_path)
    doc = BaseDocTemplate(
        str(output_path), pagesize=A4, leftMargin=fl.MARGIN, rightMargin=fl.MARGIN,
        topMargin=fl.MARGIN + 12, bottomMargin=fl.MARGIN)

    ctx = cover_mod.cover_context(model, profile)

    def _paint_cover(canvas, _doc):
        cover_mod.draw_cover(canvas, _doc, ctx)

    def _paint_body(canvas, _doc):
        fl.header_footer(canvas, _doc, cover["project"], cover["timestamp"])

    cover_frame = Frame(0, 0, fl.PAGE_W, fl.PAGE_H, id="cover",
                        leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    body_frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body")
    doc.addPageTemplates([
        PageTemplate(id="cover", frames=[cover_frame], onPage=_paint_cover),
        PageTemplate(id="body", frames=[body_frame], onPage=_paint_body),
    ])
    doc.build(builder(model))
    return output_path.read_bytes()

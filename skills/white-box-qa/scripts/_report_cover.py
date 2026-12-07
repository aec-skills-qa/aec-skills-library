#!/usr/bin/env python3
"""Full-bleed page-1 graphic cover for the White-Box QA PDFs (PR-B).

cover_context() turns the content model into a flat draw-context; draw_cover()
paints it on the page-1 canvas (navy full-bleed, cyan left bar, decorative
circles, badge pill, per-profile title, subtitle, real metadata, an "Objetivo do
documento" box and a footer). Every value is drawn as REAL TEXT (drawString) so
pypdf can extract it — the quality gate detects the cover by its title text, not
by graphics. No flowables, no I/O.
"""

from reportlab.pdfbase.pdfmetrics import stringWidth

import _report_theme as theme
from _report_flowables import MARGIN, PAGE_H, PAGE_W
from _report_render_common import NOT_INFORMED, final_text

# Governance fields shown on the cover, in order (skipped when absent).
_COVER_FIELDS = ("report_id", "product_squad", "qa_responsible",
                 "classification", "period", "report_date")

_BAR_W = 16          # cyan left bar width
_X = MARGIN + 22     # text left edge (clears the bar)


def cover_context(model: dict, profile: str) -> dict:
    """Flat, render-ready cover context derived from the content model."""
    fields = {f["key"]: f["value"] for f in model["governance"]["fields"]}
    labels = {f["key"]: f["label"] for f in model["governance"]["fields"]}
    cover = model["cover"]
    rows = [(labels[k], final_text(fields[k], NOT_INFORMED))
            for k in _COVER_FIELDS if k in fields]
    return {
        "title": theme.TITLE_BY_PROFILE.get(profile, theme.TITLE_TECHNICAL),
        "subtitle": cover.get("project", "Projeto"),
        "objetivo": final_text(cover.get("note", ""), NOT_INFORMED),
        "report_id": final_text(fields.get("report_id"), NOT_INFORMED),
        "classification": final_text(fields.get("classification"), NOT_INFORMED),
        "timestamp": cover.get("timestamp", "n/a"),
        "metadata_rows": rows,
    }


def _wrap(text: str, font: str, size: float, max_w: float) -> list:
    """Greedy word-wrap to ``max_w`` points (never raises on long words)."""
    words, lines, cur = str(text).split(), [], ""
    for word in words:
        trial = f"{cur} {word}".strip()
        if cur and stringWidth(trial, font, size) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines or [""]


def _paint_background(canvas) -> None:
    """Navy full-bleed, cyan left bar, two decorative circles (top-right)."""
    canvas.setFillColor(theme.NAVY)
    canvas.rect(0, 0, PAGE_W, PAGE_H, fill=1, stroke=0)
    canvas.setFillColor(theme.CYAN)
    canvas.rect(0, 0, _BAR_W, PAGE_H, fill=1, stroke=0)
    canvas.setFillColor(theme.BLUE)
    canvas.circle(PAGE_W - 40, PAGE_H - 50, 70, fill=1, stroke=0)
    canvas.setFillColor(theme.CYAN)
    canvas.circle(PAGE_W - 10, PAGE_H - 110, 36, fill=1, stroke=0)


def _draw_badge(canvas, top_y: float) -> None:
    """A cyan pill with a white uppercase label near the top."""
    label = "WHITE-BOX QA"
    w = 18 + stringWidth(label, theme.FONT_BOLD, theme.LABEL_SIZE)
    canvas.setFillColor(theme.CYAN)
    canvas.roundRect(_X, top_y, w, 16, 8, fill=1, stroke=0)
    canvas.setFillColor(theme.NAVY)
    canvas.setFont(theme.FONT_BOLD, theme.LABEL_SIZE)
    canvas.drawString(_X + 9, top_y + 5, label)


def _draw_title(canvas, title: str, y: float) -> float:
    """Wrapped white title; returns the y below the last line."""
    canvas.setFillColor(theme.WHITE)
    canvas.setFont(theme.FONT_BOLD, theme.TITLE_SIZE)
    max_w = PAGE_W - _X - MARGIN
    for line in _wrap(title, theme.FONT_BOLD, theme.TITLE_SIZE, max_w):
        canvas.drawString(_X, y, line)
        y -= theme.TITLE_SIZE + 4
    return y


def _draw_objetivo(canvas, objetivo: str, y: float) -> float:
    """The 'Objetivo do documento' heading + wrapped text (gate marker)."""
    canvas.setFillColor(theme.CYAN)
    canvas.setFont(theme.FONT_BOLD, theme.SUBTITLE_SIZE)
    canvas.drawString(_X, y, "Objetivo do documento")
    y -= theme.SUBTITLE_SIZE + 6
    canvas.setFillColor(theme.WHITE)
    canvas.setFont(theme.FONT_REG, theme.VALUE_SIZE)
    for line in _wrap(objetivo, theme.FONT_REG, theme.VALUE_SIZE, PAGE_W - _X - MARGIN):
        canvas.drawString(_X, y, line)
        y -= theme.VALUE_SIZE + 3
    return y


def _draw_metadata(canvas, rows: list, y: float) -> float:
    """One 'label: value' line per governance row."""
    for label, value in rows:
        canvas.setFillColor(theme.CYAN)
        canvas.setFont(theme.FONT_BOLD, theme.LABEL_SIZE)
        canvas.drawString(_X, y, f"{label}:")
        canvas.setFillColor(theme.WHITE)
        canvas.setFont(theme.FONT_REG, theme.VALUE_SIZE)
        canvas.drawString(_X + 150, y, str(value))
        y -= theme.VALUE_SIZE + 6
    return y


def draw_cover(canvas, _doc, ctx: dict) -> None:
    """Paint the full-bleed graphic cover (page 1) from ``ctx``."""
    canvas.saveState()
    _paint_background(canvas)
    _draw_badge(canvas, PAGE_H - 70)
    y = _draw_title(canvas, ctx["title"], PAGE_H - 150)
    canvas.setFillColor(theme.WHITE)
    canvas.setFont(theme.FONT_REG, theme.SUBTITLE_SIZE)
    canvas.drawString(_X, y - 6, ctx["subtitle"])
    y = _draw_objetivo(canvas, ctx["objetivo"], y - 40)
    _draw_metadata(canvas, ctx["metadata_rows"], y - 24)
    canvas.setFillColor(theme.CYAN)
    canvas.setFont(theme.FONT_REG, theme.LABEL_SIZE)
    footer = f"{ctx['classification']} · {ctx['report_id']} · {ctx['timestamp']}"
    canvas.drawString(_X, MARGIN, footer)
    canvas.restoreState()

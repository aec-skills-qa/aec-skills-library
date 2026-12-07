#!/usr/bin/env python3
"""ReportLab components for the White-Box QA PDFs, ported from the k6 report.

A light-theme palette plus a small set of Flowables (KPI strip, callout box,
section divider, severity bar) and a finding-card table builder + page
header/footer. These consume the content model from _report_model.py and are
the visual layer of the ReportLab pipeline. No I/O, no data logic.

Design language adapted (not copied) from REPO_AEC/.../perf/k6/
generate_pdf_dashboard.py: HBar -> SeverityBar, CalloutBox and SectionDivider
ported, palette mapped to QA severity semantics.
"""

from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Flowable, Paragraph, Spacer, Table, TableStyle


def ptxt(value: object) -> str:
    """Escape dynamic text before it enters a Paragraph.

    ReportLab's Paragraph parses a mini-XML markup, so raw ``<``/``>``/``&`` in a
    finding's evidence/impact/repro/etc. would break the render or be mistaken
    for tags. Static markup (e.g. ``<b>``) is added by callers around ptxt()
    output, never from data.
    """
    return escape(str(value if value is not None else ""))

# ── Palette (light theme for print) ───────────────────────────────────────────
HEADER_BG = HexColor("#1B2A4A")
TEXT_PRIMARY = HexColor("#1A1A2E")
TEXT_SECONDARY = HexColor("#4A5568")
TEXT_MUTED = HexColor("#8896A6")
GRAY_100 = HexColor("#F3F4F6")
GRAY_200 = HexColor("#E5E7EB")
GRAY_400 = HexColor("#9CA3AF")
BAR_BG = HexColor("#E2E8F0")
CARD_BG = HexColor("#F9FAFB")
TEAL = HexColor("#0D9488")
STATUS_OK = HexColor("#16A34A")
STATUS_BELOW = HexColor("#DC2626")

SEVERITY_COLORS = {
    "critical": HexColor("#DC2626"),
    "high": HexColor("#EA580C"),
    "medium": HexColor("#D97706"),
    "low": HexColor("#16A34A"),
    "info": HexColor("#2563EB"),
    "brand": HexColor("#1B2A4A"),
    "verdict_go": HexColor("#16A34A"),
    "verdict_caveat": HexColor("#D97706"),
    "verdict_nogo": HexColor("#DC2626"),
}

PAGE_W, PAGE_H = A4
MARGIN = 36
USABLE = PAGE_W - 2 * MARGIN

_BODY = ParagraphStyle("wbqaBody", fontSize=8.5, leading=12,
                       textColor=TEXT_SECONDARY, fontName="Helvetica")
_MONO = ParagraphStyle("wbqaMono", fontSize=8, leading=11,
                       textColor=TEXT_PRIMARY, fontName="Courier")
_HEAD = ParagraphStyle("wbqaHead", fontSize=10.5, leading=14,
                       textColor=TEXT_PRIMARY, fontName="Helvetica-Bold")


def color_for(color_key: str):
    """Resolve a model color_key to a palette color (brand as fallback)."""
    return SEVERITY_COLORS.get(color_key, SEVERITY_COLORS["brand"])


def _num(value: object) -> "float | None":
    """Coerce to a real number or None (bool rejected) — never raises on bad data."""
    if isinstance(value, bool) or value is None:
        return None
    return float(value) if isinstance(value, (int, float)) else None


class KpiStrip(Flowable):
    """A row of KPI cards, each with a colored left accent, value and label."""

    def __init__(self, cards: list[dict], width: float = USABLE, height: int = 46,
                 accent: str = "left"):
        super().__init__()
        self.cards = cards
        self._width = width
        self._height = height
        self.accent = accent

    def wrap(self, available_w, available_h):
        self._width = min(self._width, available_w)
        return self._width, self._height

    def draw(self):
        canvas = self.canv
        count = max(len(self.cards), 1)
        card_w = self._width / count
        for index, card in enumerate(self.cards):
            self._draw_card(canvas, index * card_w, card_w, card)

    def _draw_accent(self, canvas, x, card_w, color):
        """Colored accent — a left bar (default) or a top border (kpi_card)."""
        canvas.setFillColor(color)
        if self.accent == "top":
            canvas.roundRect(x + 3, self._height - 5, card_w - 6, 3, 1, fill=1, stroke=0)
        else:
            canvas.roundRect(x + 3, 2, 4, self._height - 4, 2, fill=1, stroke=0)

    def _draw_card(self, canvas, x, card_w, card):
        """Render one KPI card at x with its colored accent."""
        color = color_for(card.get("color_key", "brand"))
        canvas.setFillColor(CARD_BG)
        canvas.roundRect(x + 3, 2, card_w - 6, self._height - 4, 3, fill=1, stroke=0)
        self._draw_accent(canvas, x, card_w, color)
        canvas.setFillColor(color)
        canvas.setFont("Helvetica-Bold", 18)
        canvas.drawCentredString(x + card_w / 2, self._height - 24, str(card.get("value", "")))
        canvas.setFillColor(TEXT_MUTED)
        canvas.setFont("Helvetica-Bold", 7)
        canvas.drawCentredString(x + card_w / 2, 8, str(card.get("label", "")).upper())


class CalloutBox(Flowable):
    """Highlighted box with a left accent bar (k6 CalloutBox)."""

    def __init__(self, text: str, accent, bg=None, width: float = USABLE):
        super().__init__()
        self._accent = accent
        self._bg = bg or GRAY_100
        self._width = width
        self._para = Paragraph(text, ParagraphStyle(
            "wbqaCallout", fontSize=8.5, leading=12.5,
            textColor=TEXT_PRIMARY, fontName="Helvetica"))
        self._para_h = 0

    def wrap(self, available_w, available_h):
        self._width = min(self._width, available_w)
        _, self._para_h = self._para.wrap(self._width - 22, available_h)
        return self._width, self._para_h + 16

    def draw(self):
        height = self._para_h + 16
        self.canv.setFillColor(self._bg)
        self.canv.roundRect(0, 0, self._width, height, 4, fill=1, stroke=0)
        self.canv.setFillColor(self._accent)
        self.canv.roundRect(0, 0, 4, height, 2, fill=1, stroke=0)
        self._para.drawOn(self.canv, 14, 8)


class SectionDivider(Flowable):
    """A bold section label over a thin rule (k6 SectionDivider + header)."""

    def __init__(self, label: str = "", width: float = USABLE):
        super().__init__()
        self._label = label
        self._width = width

    def wrap(self, available_w, available_h):
        self._width = min(self._width, available_w)
        return self._width, 22

    def draw(self):
        canvas = self.canv
        if self._label:
            canvas.setFillColor(TEXT_PRIMARY)
            canvas.setFont("Helvetica-Bold", 11)
            canvas.drawString(0, 8, self._label)
        canvas.setStrokeColor(GRAY_200)
        canvas.setLineWidth(0.5)
        canvas.line(0, 3, self._width, 3)


class SeverityBar(Flowable):
    """Horizontal bar (k6 HBar): label, track, colored fill and count."""

    def __init__(self, label: str, count: int, total: int, color_key: str,
                 width: float = USABLE, height: int = 16, label_w: int = 90):
        super().__init__()
        self.label = label
        self.count = count
        self.pct = (count / total * 100) if total else 0.0
        self.color = color_for(color_key)
        self._width = width
        self._height = height
        self.label_w = label_w

    def wrap(self, available_w, available_h):
        self._width = min(self._width, available_w)
        return self._width, self._height + 2

    def draw(self):
        canvas = self.canv
        bar_w = self._width - self.label_w - 50
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(TEXT_SECONDARY)
        canvas.drawRightString(self.label_w - 10, (self._height - 7) / 2 + 1, self.label)
        canvas.setFillColor(BAR_BG)
        canvas.roundRect(self.label_w, 1, bar_w, self._height - 2, 3, fill=1, stroke=0)
        canvas.setFillColor(self.color)
        canvas.roundRect(self.label_w, 1, max(bar_w * self.pct / 100, 2),
                         self._height - 2, 3, fill=1, stroke=0)
        canvas.setFont("Helvetica-Bold", 7.5)
        canvas.setFillColor(TEXT_PRIMARY)
        canvas.drawString(self.label_w + bar_w + 8, (self._height - 7) / 2 + 1, str(self.count))


class GoalBar(Flowable):
    """Progress bar with a vertical meta marker (coverage §9.2 / managerial §1.2).

    ``value`` and ``meta`` are percentages (0–100). A missing value renders an
    empty track (no fill), a missing meta drops the marker — bad/absent data
    degrades visually, it never raises.
    """

    def __init__(self, label: str, value, meta, width: float = USABLE,
                 height: int = 18, label_w: int = 110):
        super().__init__()
        self.label = label
        self.value = _num(value)
        self.meta = _num(meta)
        self._width = width
        self._height = height
        self.label_w = label_w

    def wrap(self, available_w, available_h):
        self._width = min(self._width, available_w)
        return self._width, self._height + 4

    def _fill_color(self):
        """Green at/above meta, red below, brand when there is no meta."""
        if self.meta is None or self.value is None:
            return SEVERITY_COLORS["brand"]
        return STATUS_OK if self.value >= self.meta else STATUS_BELOW

    def draw(self):
        canvas = self.canv
        bar_w = self._width - self.label_w - 44
        mid = (self._height - 7) / 2 + 1
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(TEXT_SECONDARY)
        canvas.drawRightString(self.label_w - 8, mid, self.label)
        canvas.setFillColor(BAR_BG)
        canvas.roundRect(self.label_w, 1, bar_w, self._height - 2, 3, fill=1, stroke=0)
        if self.value is not None:
            fill = max(min(self.value, 100), 0) / 100
            canvas.setFillColor(self._fill_color())
            canvas.roundRect(self.label_w, 1, max(bar_w * fill, 2),
                             self._height - 2, 3, fill=1, stroke=0)
        if self.meta is not None:
            mx = self.label_w + bar_w * max(min(self.meta, 100), 0) / 100
            canvas.setStrokeColor(TEXT_PRIMARY)
            canvas.setLineWidth(1)
            canvas.line(mx, 0, mx, self._height)
        canvas.setFont("Helvetica-Bold", 7.5)
        canvas.setFillColor(TEXT_PRIMARY)
        text = "n/a" if self.value is None else f"{self.value:g}%"
        canvas.drawString(self.label_w + bar_w + 6, mid, text)


# ── Table builders (zebra base, cover, toc, signoff) ──────────────────────────

_TH = ParagraphStyle("wbqaTH", fontSize=8, leading=11,
                     textColor=white, fontName="Helvetica-Bold")
_TD = ParagraphStyle("wbqaTD", fontSize=8, leading=11,
                     textColor=TEXT_SECONDARY, fontName="Helvetica")
_OBJ = ParagraphStyle("wbqaObj", fontSize=8.5, leading=12.5,
                      textColor=TEXT_PRIMARY, fontName="Helvetica")
_COVER_TITLE = ParagraphStyle("wbqaCoverTitle", fontSize=22, leading=26,
                              fontName="Helvetica-Bold")

_SIGNOFF_COLS = (("role", "Papel"), ("name", "Nome"), ("decision", "Decisão"),
                 ("date", "Data"), ("signature", "Assinatura"))


def zebra_table(rows: list[list], col_widths: list, header: bool = True) -> Table:
    """Generic zebra-striped table (gray header, alternating body) — the ~45-table
    base. Cell text is escaped, so dynamic values can carry ``<``/``>``/``&``."""
    data = [[Paragraph(ptxt(cell), _TH if (header and r == 0) else _TD)
             for cell in row] for r, row in enumerate(rows)]
    style = [
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, GRAY_200),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    body_start = 1 if header else 0
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), HEADER_BG))
    style.append(("ROWBACKGROUNDS", (0, body_start), (-1, -1), [white, GRAY_100]))
    table = Table(data, colWidths=col_widths)
    table.setStyle(TableStyle(style))
    return table


class _BadgePill(Flowable):
    """A rounded brand pill with white uppercase label (cover badge)."""

    def __init__(self, text: str, fill=HEADER_BG):
        super().__init__()
        self._text = text.upper()
        self._fill = fill
        self._w = 0

    def wrap(self, available_w, available_h):
        from reportlab.pdfbase.pdfmetrics import stringWidth
        self._w = 18 + stringWidth(self._text, "Helvetica-Bold", 8)
        return min(self._w, available_w), 18

    def draw(self):
        self.canv.setFillColor(self._fill)
        self.canv.roundRect(0, 0, self._w, 16, 8, fill=1, stroke=0)
        self.canv.setFillColor(white)
        self.canv.setFont("Helvetica-Bold", 8)
        self.canv.drawString(9, 5, self._text)


def _seal_row(decision: "dict | None", risk: "dict | None") -> "Table | None":
    """Two side-by-side colored seal boxes (decision + overall risk) or None."""
    seals = [s for s in (decision, risk) if s]
    if not seals:
        return None
    cells, style = [], [
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]
    for col, seal in enumerate(seals):
        cells.append(Paragraph(
            f"<b>{ptxt(seal.get('label', ''))}:</b> {ptxt(seal.get('value', ''))}", _OBJ))
        style.append(("BACKGROUND", (col, 0), (col, 0), GRAY_100))
        style.append(("LINEBEFORE", (col, 0), (col, 0), 4,
                      color_for(seal.get("color_key", "brand"))))
    table = Table([cells], colWidths=[USABLE / len(seals)] * len(seals))
    table.setStyle(TableStyle(style))
    return table


def _cover_title(title: str) -> Paragraph:
    """Bicolor title (brand + teal accent on the last word)."""
    words = str(title).split()
    if len(words) > 1:
        head, tail = " ".join(words[:-1]), words[-1]
        markup = (f'<font color="#1B2A4A">{ptxt(head)} </font>'
                  f'<font color="#0D9488">{ptxt(tail)}</font>')
    else:
        markup = f'<font color="#1B2A4A">{ptxt(title)}</font>'
    return Paragraph(markup, _COVER_TITLE)


def cover_block(title: str, badge: str, metadata_rows: list, objetivo: str,
                decision: "dict | None" = None, risk: "dict | None" = None) -> list:
    """Cover: badge pill, bicolor title, Objetivo callout, metadata table, seals."""
    flows = [_BadgePill(badge), Spacer(1, 10), _cover_title(title), Spacer(1, 12),
             CalloutBox(f"<b>Objetivo:</b> {ptxt(objetivo)}", TEAL), Spacer(1, 12),
             zebra_table([["Campo", "Valor"], *metadata_rows], [150, USABLE - 150]),
             Spacer(1, 12)]
    seal = _seal_row(decision, risk)
    if seal is not None:
        flows.append(seal)
    return flows


def toc(entries: list) -> Table:
    """Table of contents — one zebra row per section title (empty-safe)."""
    rows = [["#", "Seção"]] + [[str(i), e] for i, e in enumerate(entries, 1)]
    if not entries:
        rows.append(["—", "(sem seções)"])
    return zebra_table(rows, [30, USABLE - 30])


def signoff_table(rows: list[dict]) -> Table:
    """Signatures table (papel/nome/decisão/data/assinatura); header-only if empty."""
    header = [label for _key, label in _SIGNOFF_COLS]
    body = [[row.get(key, "") for key, _label in _SIGNOFF_COLS] for row in rows]
    col = USABLE / len(_SIGNOFF_COLS)
    return zebra_table([header, *body], [col] * len(_SIGNOFF_COLS))


def _card_rows(card: dict) -> list:
    """Build the (label, value) Paragraph rows of a finding card."""
    sev = ptxt(card.get("severity", "info").upper())
    ftype = card.get("finding_type", "risk")
    tag = "" if ftype == "risk" else f" [{ptxt(ftype.upper())}]"
    rows = [[Paragraph(f"[{sev}]{tag} {ptxt(card.get('id', '?'))} — {ptxt(card.get('impact', ''))}", _HEAD)],
            [Paragraph(ptxt(card.get("location", "n/a")), _MONO)]]
    if card.get("cwe"):
        rows.append([Paragraph(f"<b>CWE/Regra:</b> {ptxt(card['cwe'])}", _BODY)])
    cvss_score, cvss_vector = card.get("cvss_score"), card.get("cvss_vector")
    if cvss_score is not None or cvss_vector:
        parts = [p for p in (str(cvss_score) if cvss_score is not None else None,
                              cvss_vector) if p]
        rows.append([Paragraph(f"<b>CVSS:</b> {ptxt(' — '.join(parts))}", _BODY)])
    # Scenario first: the reader needs to know how the finding is reached before
    # being handed the raw evidence for it.
    for label, key in (("cenário", "replication_steps"), ("evidência", "evidence"),
                       ("correção", "recommendation")):
        if card.get(key):
            rows.append([Paragraph(f"<b>{label}:</b> {ptxt(card[key])}", _BODY)])
    if card.get("mitigated_by_assumption"):
        rows.append([Paragraph(
            f"<b>severidade residual:</b> {ptxt(str(card.get('residual_severity', 'n/a')))} "
            f"— mitigado por premissa declarada, não verificada: "
            f"{ptxt(card['mitigated_by_assumption'])}", _BODY)])
    rows.append([Paragraph(
        f"<b>verificação:</b> {ptxt(card.get('verification_status', 'n/a'))} · "
        f"confiança: {ptxt(card.get('confidence', 'n/a'))}", _BODY)])
    if card.get("verification_method"):
        rows.append([Paragraph(f"<b>como verificado:</b> {ptxt(card['verification_method'])}", _BODY)])
    if card.get("why_not_fully_verified"):
        rows.append([Paragraph(f"<b>por que não confirmado:</b> {ptxt(card['why_not_fully_verified'])}", _BODY)])
    ref = card.get("severity_reference")
    ref_text = ref if ref else "não identificado — severidade a confirmar"
    rows.append([Paragraph(f"<b>embasamento de severidade:</b> {ptxt(ref_text)}", _BODY)])
    rows.append([Paragraph(f"risco FP: {ptxt(card.get('false_positive_risk', 'n/a'))}", _BODY)])
    return rows


def finding_card(card: dict) -> Table:
    """A finding rendered as a one-column table with a colored left border."""
    color = color_for(card.get("color_key", "info"))
    table = Table(_card_rows(card), colWidths=[USABLE])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), CARD_BG),
        ("LINEBEFORE", (0, 0), (0, -1), 4, color),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return table


def header_footer(canvas, doc, project: str, timestamp: str) -> None:
    """Draw the page header band and footer (project, Avaliação Assistida, page)."""
    canvas.saveState()
    canvas.setFillColor(HEADER_BG)
    canvas.rect(0, PAGE_H - 36, PAGE_W, 36, fill=1, stroke=0)
    canvas.setFillColor(white)
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(MARGIN, PAGE_H - 24, f"{project} · Avaliação Assistida")
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(PAGE_W - MARGIN, PAGE_H - 24, timestamp)
    canvas.setStrokeColor(GRAY_200)
    canvas.setLineWidth(0.5)
    canvas.line(MARGIN, 30, PAGE_W - MARGIN, 30)
    canvas.setFillColor(GRAY_400)
    canvas.setFont("Helvetica", 6.5)
    canvas.drawCentredString(PAGE_W / 2, 18, f"pág {canvas.getPageNumber()}")
    canvas.restoreState()

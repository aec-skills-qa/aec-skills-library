#!/usr/bin/env python3
"""Single source of the graphic-cover theme for the White-Box QA PDFs (PR-B).

Palette, fonts and per-profile titles for the full-bleed page-1 cover drawn by
_report_cover.py. Keeping the theme here (not inline in the painter) lets the
cover share one palette and stay focused on layout. No flowables, no I/O.
"""

from reportlab.lib.colors import HexColor, white

# Cover palette (dark theme — distinct from the light print body in
# _report_flowables.py, which targets the page-3+ content).
NAVY = HexColor("#0B1B30")    # full-bleed background
CYAN = HexColor("#1BB6D0")    # left vertical bar + accents
BLUE = HexColor("#1E5FBF")    # secondary accent (badge / circles)
WHITE = white

# Per-profile cover title. These exact strings are the textual contract the PDF
# quality gate (validate_pdf_output.py) asserts on page 1 — do not reword without
# updating the gate's markers.
TITLE_TECHNICAL = "REPORT DE TESTE CAIXA BRANCA"
TITLE_MANAGERIAL = "SUMÁRIO GERENCIAL — TESTE CAIXA BRANCA"
TITLE_BY_PROFILE = {"technical": TITLE_TECHNICAL, "managerial": TITLE_MANAGERIAL}

# Cover typography.
FONT_BOLD = "Helvetica-Bold"
FONT_REG = "Helvetica"
TITLE_SIZE = 26
SUBTITLE_SIZE = 12
LABEL_SIZE = 8
VALUE_SIZE = 10

#!/usr/bin/env python3
"""Embed the report fonts so the PDF renders identically on any viewer.

The report body and cover call ``setFont("Helvetica"/"Courier"/...)`` — the
standard-14 core fonts, which ReportLab does **not** embed. A non-embedded PDF
relies on the viewer substituting a metrically-similar font; on a viewer or
printer without a good WinAnsi Helvetica some glyphs (accented capitals, em/en
dashes) render wrong even though the underlying text is correct. Registering a
real TTF under those same standard-14 names makes every existing ``setFont`` call
embed a font subset, with zero changes to the ~20 call sites.

Metric safety: Arial (Windows) and Liberation Sans (Linux) are metric-compatible
with Helvetica, so the layout math in ``_report_cover.py`` (``stringWidth``) is
unchanged. DejaVu is a last-resort fallback — it embeds but has different metrics,
so it can shift wrapping slightly.

Cross-platform by graceful degradation: when no TTF is found the standard-14 stay
in place and the PDF renders exactly as before — embedding is an enhancement,
never a hard dependency, so the skill keeps running on a host without these fonts.

# ponytail: system Arial/Liberation/Courier via a candidate list; bundling a libre
# face (Liberation) in the skill would make embedding universal instead of
# best-effort — the upgrade path if a bare host ever ships a non-portable PDF.
"""

from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# Standard-14 name → candidate TTF filenames, most metric-compatible first
# (Arial/Liberation match Helvetica widths; DejaVu is the embed-anyway fallback).
_FACES: dict[str, tuple[str, ...]] = {
    "Helvetica": ("arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"),
    "Helvetica-Bold": ("arialbd.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"),
    "Helvetica-Oblique": ("ariali.ttf", "LiberationSans-Italic.ttf", "DejaVuSans-Oblique.ttf"),
    "Helvetica-BoldOblique": ("arialbi.ttf", "LiberationSans-BoldItalic.ttf",
                              "DejaVuSans-BoldOblique.ttf"),
    "Courier": ("cour.ttf", "LiberationMono-Regular.ttf", "DejaVuSansMono.ttf"),
    "Courier-Bold": ("courbd.ttf", "LiberationMono-Bold.ttf", "DejaVuSansMono-Bold.ttf"),
}

# Where to look, in order. Windows first (the primary dev/run host), then the
# common Linux/macOS truetype roots including the Liberation/DejaVu subdirs.
_FONT_DIRS: tuple[Path, ...] = (
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts"),
    Path("/Library/Fonts"),
    Path("/System/Library/Fonts/Supplemental"),
)


def _find(candidates: tuple[str, ...], dirs: tuple[Path, ...]) -> Path | None:
    """First existing TTF among candidate filenames across the search dirs."""
    for directory in dirs:
        for filename in candidates:
            path = directory / filename
            if path.is_file():
                return path
    return None


def ensure_embedded_fonts(font_dirs=None) -> list[str]:
    """Register a TTF under each standard-14 name the report uses so it embeds.

    Best-effort and idempotent: a face whose TTF is not found stays the built-in
    (non-embedded) standard font, and a TTF that fails to parse is skipped rather
    than raising — a bookkeeping problem must never cost the whole report. Returns
    the names actually embedded (empty when no fonts were found).
    """
    dirs = tuple(Path(d) for d in font_dirs) if font_dirs is not None else _FONT_DIRS
    embedded: list[str] = []
    for name, candidates in _FACES.items():
        path = _find(candidates, dirs)
        if path is None:
            continue
        try:
            pdfmetrics.registerFont(TTFont(name, str(path)))
            embedded.append(name)
        except Exception:  # a corrupt/unsupported TTF degrades to the built-in font
            continue
    return embedded

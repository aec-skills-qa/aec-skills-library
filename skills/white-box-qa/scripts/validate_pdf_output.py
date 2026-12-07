#!/usr/bin/env python3
"""Post-render PDF quality gate for White-Box QA F6 (PR-B).

A rendered PDF is only PUBLISHABLE if it survives this gate. Validates each
requested profile's PDF by deterministic textual extraction (pypdf, a controlled
dependency via ensure_pypdf): real %PDF header, minimum pages, graphic-cover
markers (per-profile title + "Objetivo do documento"), the control page, ZERO
placeholder on any page, and — for the managerial PDF — no technical leak
(denylist) plus the executive allowlist. It also detects a stale / out-of-pipeline
overwrite by recomputing each PDF's sha256 and comparing it to
artifacts_manifest.json. Persists report_quality.json; pypdf absent/uninstallable
fails the gate (never a tolerated limitation). PNG visual smoke is optional.

The extractor and the pypdf-ensure step are injected so tests use named fakes
(no pypdf, no network); the defaults are the real pypdf-backed functions.

Usage: python validate_pdf_output.py <evidence_dir>
Exit: 0 = passed, 2 = failed, 1 = usage error.
"""

import hashlib
import json
import os
import sys
from pathlib import Path

import _report_theme as theme
from _evidence_paths import validate_evidence_dir
from ensure_pypdf import ensure_pypdf

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PROFILE_PDF = {
    "technical": "report-technical.pdf",
    "managerial": "report-management.pdf",
}

MIN_PAGES = 3
PLACEHOLDER_MARKERS = ("{{", "{{--}}", "}}")
COMMON_COVER_MARKERS = ("Objetivo do documento",)
CONTROL_MARKER = "Controle do Documento"
MGMT_DENYLIST = (".jsx", "src/", "HASH_KEY", "jwt.sign")
MGMT_ALLOWLIST = (
    "SUMÁRIO GERENCIAL",
    "Decisão recomendada",
    "Risco geral",
    "Principais riscos",
    "Recomendação executiva",
)
SECRET_MARKERS = ("BEGIN RSA PRIVATE KEY", "BEGIN PRIVATE KEY", "AKIA")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _collapse_ws(text: str) -> str:
    """Collapse any run of whitespace (including newlines) to a single space.

    Used for phrase checks only — lets multi-word markers match even when
    pypdf extracts a long title that wrapped across two lines on the cover.
    Token/placeholder/secret checks stay on the raw text so normalization
    cannot mask them.
    """
    return " ".join(text.split())


def _reportlab_home() -> Path:
    """Controlled dir for pypdf (shared with ReportLab's), overridable in tests."""
    override = os.environ.get("WBQA_REPORTLAB_HOME")
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent / ".runtime" / "site-packages"


def extract_pages_text(pdf_path) -> list:
    """One extracted-text string per page, via pypdf (real default extractor)."""
    from pypdf import PdfReader  # noqa: PLC0415 — lazy import after ensure
    reader = PdfReader(str(pdf_path))
    return [(page.extract_text() or "") for page in reader.pages]


def _manifest_hashes(evidence_dir: Path) -> dict:
    """Return artifact-relpath → sha256 mapping from artifacts_manifest.json."""
    try:
        data = json.loads(
            (evidence_dir / "artifacts_manifest.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return {}
    return {e.get("artifact"): e.get("sha256") for e in data.get("artifacts", [])}


def _check_one(
    evidence_dir: Path, profile: str, name: str, pages: list, manifest: dict
) -> tuple:
    """Return (flags, issues) for one profile's PDF given its extracted pages."""
    issues: list = []
    flags: dict = {"pages": len(pages)}
    path = evidence_dir / name

    # --- %PDF header and non-empty file ---
    head = path.read_bytes()[:4] if path.is_file() else b""
    if head != b"%PDF":
        issues.append(f"{name}: PDF inválido/vazio (sem header %PDF)")
        return flags, issues

    # --- Minimum page count ---
    if len(pages) < MIN_PAGES:
        issues.append(
            f"{name}: páginas insuficientes ({len(pages)} < {MIN_PAGES})"
        )

    blob = "\n".join(pages)
    low = blob.lower()
    # Normalized versions for phrase checks only (collapses newlines from
    # PDF text extraction of wrapped long titles/markers).
    norm_blob = _collapse_ws(blob)
    cover_text = pages[0] if pages else ""
    norm_cover = _collapse_ws(cover_text)

    # --- Zero-placeholder check (any page) — raw text, never normalized ---
    for marker in PLACEHOLDER_MARKERS:
        if marker in blob:
            issues.append(f"{name}: placeholder bruto '{marker}' presente")
    if "preencher" in low:
        issues.append(f"{name}: placeholder 'preencher' presente")
    flags["raw_placeholders"] = sum(blob.count(m) for m in PLACEHOLDER_MARKERS)

    # --- Graphic-cover markers (page 1) — phrase check uses norm_cover ---
    title = theme.TITLE_BY_PROFILE[profile]
    has_cover = title in norm_cover and all(m in norm_cover for m in COMMON_COVER_MARKERS)
    flags["has_graphic_cover"] = has_cover
    if not has_cover:
        issues.append(f"{name}: capa gráfica ausente (título/marcadores não detectados)")

    # --- Control page — phrase check uses norm_blob ---
    flags["has_control_page"] = CONTROL_MARKER in norm_blob
    if CONTROL_MARKER not in norm_blob:
        issues.append(f"{name}: página de controle ausente")

    # --- Secret markers — raw text, never normalized ---
    for secret in SECRET_MARKERS:
        if secret in blob:
            issues.append(f"{name}: marcador secreto detectado: {secret!r}")

    # --- Managerial-specific: denylist (raw) + allowlist (phrase, normalized) ---
    if profile == "managerial":
        leaks = [d for d in MGMT_DENYLIST if d in blob]
        flags["technical_leak"] = bool(leaks)
        if leaks:
            issues.append(f"{name}: vazamento técnico (denylist): {leaks}")
        missing = [s for s in MGMT_ALLOWLIST if s not in norm_blob]
        flags["executive_allowlist_ok"] = not missing
        if missing:
            issues.append(f"{name}: allowlist executiva ausente: {missing}")

    # --- Stale / out-of-pipeline overwrite detection ---
    recomputed = hashlib.sha256(path.read_bytes()).hexdigest()
    expected = manifest.get(name)
    flags["stale"] = expected is not None and expected != recomputed
    if flags["stale"]:
        issues.append(f"{name}: hash diverge do manifest (stale/overwrite)")

    return flags, issues


# ---------------------------------------------------------------------------
# Public gate function
# ---------------------------------------------------------------------------

def validate_pdf_output(
    evidence_dir,
    profiles,
    extract=extract_pages_text,
    ensure=ensure_pypdf,
) -> dict:
    """Validate the requested profiles' PDFs; persist report_quality.json.

    Returns:
        dict with keys: passed (bool), technical (dict), management (dict),
        issues (list[str]), pypdf (dict).
    """
    evidence_dir = Path(evidence_dir)
    result: dict = {
        "passed": False,
        "technical": {},
        "management": {},
        "issues": [],
    }

    # --- Controlled pypdf install / availability check ---
    ensured = ensure(_reportlab_home())
    # Surface the outcome so the orchestrator can audit it in exec_log.jsonl;
    # it also lands in report_quality.json — no hidden install inside F6.
    result["pypdf"] = ensured
    if ensured.get("status") not in ("already_present", "installed"):
        result["issues"].append(
            f"pypdf obrigatório e indisponível ({ensured.get('details', '')}); "
            "sem extração textual não há como garantir PDF publicável"
        )
        _persist(evidence_dir, result)
        return result

    # Fix 1: empty profiles list means no PDFs to validate — that is not a
    # publishable success. Append a sentinel issue so passed is always False
    # when there is nothing to validate.
    if not profiles:
        result["issues"].append("nenhum PDF encontrado para validar")
        _persist(evidence_dir, result)
        return result

    manifest = _manifest_hashes(evidence_dir)

    for profile in profiles:
        name = PROFILE_PDF[profile]
        path = evidence_dir / name
        # Fix 2: any extraction exception becomes an issue, never an uncaught
        # raise, so _persist is always reached and report_quality.json is
        # always written even for corrupt PDFs.
        try:
            pages = extract(path) if path.is_file() else []
            flags, issues = _check_one(evidence_dir, profile, name, pages, manifest)
        except Exception as exc:  # noqa: BLE001
            flags = {"pages": 0}
            issues = [f"{name}: extração falhou: {exc}"]
        key = "technical" if profile == "technical" else "management"
        result[key] = flags
        result["issues"].extend(issues)

    result["passed"] = not result["issues"]
    _persist(evidence_dir, result)
    return result


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def _persist(evidence_dir: Path, result: dict) -> None:
    """Write report_quality.json with mandatory textual_validation + optional visual_smoke."""
    payload = {
        "passed": result["passed"],
        "textual_validation": "passed" if result["passed"] else "failed",
        "visual_smoke": {"status": "skipped", "reason": "rasterizer unavailable"},
        "pypdf": result.get("pypdf", {}),
        "technical": result["technical"],
        "management": result["management"],
        "issues": result["issues"],
    }
    (evidence_dir / "report_quality.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main() -> None:
    """CLI: validate all profiles present in the evidence dir.

    Exit codes: 0 = passed, 2 = failed, 1 = usage error.
    """
    args = sys.argv[1:]
    if not args:
        sys.stderr.write("usage: validate_pdf_output.py <evidence_dir>\n")
        sys.exit(1)
    evidence_dir = validate_evidence_dir(args[0])
    if evidence_dir is None:
        sys.stderr.write(
            f"error: not an evidence/<ts>/ directory: {args[0]}\n"
        )
        sys.exit(1)
    profiles = [
        p for p, name in PROFILE_PDF.items() if (evidence_dir / name).is_file()
    ]
    out = validate_pdf_output(evidence_dir, profiles)
    sys.stdout.write(
        json.dumps({"passed": out["passed"], "issues": out["issues"]}) + "\n"
    )
    sys.exit(0 if out["passed"] else 2)


if __name__ == "__main__":
    main()

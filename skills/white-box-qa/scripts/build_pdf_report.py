#!/usr/bin/env python3
"""Orchestrate the White-Box QA PDFs in F6 via ReportLab.

Reads the evidence dir, gates on safe_to_export (a false flag or a missing
redaction report blocks BOTH PDFs as a policy decision) and on required
governance (incomplete governance blocks both PDFs — collect it via
the question channel, in the main loop), then renders report-technical.pdf and
report-management.pdf from the content model (_report_data -> _report_model ->
render_report). PDFs are MANDATORY for a successful F6: when ReportLab is absent
it is AUTO-INSTALLED into a controlled skill dir (never the analyzed project,
never global — see ensure_reportlab.py); if that install fails the run FAILS
(never masked as success), and a PDF that is missing/empty/not %PDF fails too.
Stale PDFs are deleted before any attempt so a blocked/failed run never leaves a
false positive. The auto-install attempt is recorded in exec_log.jsonl.

Exit codes: 0 = PDFs generated, or a policy block (safe_to_export false /
governance incomplete — no PDFs by design); 1 = usage error (bad evidence path /
bad --profile); 2 = generation failure (ReportLab auto-install failed or an
invalid PDF). The JSON summary on stdout always carries generated/blocked/failed
plus reason|error.

Replaces the retired build_pdf_spec.py + Deno generate-scratch.ts path. The
shared pdf-generator (Deno) skill is untouched — other agents still use it.

Usage: python3 build_pdf_report.py <evidence_dir> [--profile both|technical|managerial]
"""

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from _evidence_paths import validate_evidence_dir
from _report_data import collect
from _report_governance import derive_cover_fields, missing_required
from _report_model import build_managerial_model, build_technical_model
from ensure_reportlab import ensure_reportlab
from validate_pdf_output import validate_pdf_output
from write_manifest import write_manifest

BUILDERS = {
    "technical": ("report-technical.pdf", build_technical_model),
    "managerial": ("report-management.pdf", build_managerial_model),
}


def _emit(payload: dict, code: int = 0) -> None:
    """Print the JSON summary and exit with ``code`` (0 ok/policy-block, 2 failure)."""
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.exit(code)


def _read_json(path: Path):
    """Return parsed JSON or None if the file is absent/unreadable/invalid."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _reportlab_available() -> bool:
    """Whether ReportLab can be imported right now (no install attempted here)."""
    return importlib.util.find_spec("reportlab") is not None


def _reportlab_home() -> Path:
    """Controlled dir for the ReportLab auto-install — never the analyzed project.

    Overridable via ``WBQA_REPORTLAB_HOME`` (used by tests); defaults to a
    gitignored ``.runtime/site-packages`` under the skill, so the install lands
    in the skill's own space, isolated from the project under assessment.
    """
    override = os.environ.get("WBQA_REPORTLAB_HOME")
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent / ".runtime" / "site-packages"


def _now() -> str:
    """UTC ISO-8601 timestamp for the exec_log dispatch entry."""
    return datetime.now(timezone.utc).isoformat()


def _run_meta(metadata: object) -> dict:
    """Run metadata feeding the derivable cover fields (id/date/period).

    ``project`` is the analyzed project's directory name and ``timestamp`` is the
    run id, both already in ``metadata.json`` — derivation never invents either.
    """
    metadata = metadata if isinstance(metadata, dict) else {}
    project = Path(str(metadata.get("project_path", ""))).name or "Projeto"
    return {"project": project, "timestamp": metadata.get("timestamp", "")}


def _log_install(evidence_dir: Path, started: str, finished: str, outcome: dict,
                 command: str = "install-reportlab") -> None:
    """Append a controlled auto-install attempt to exec_log.jsonl (append-only).

    Records ``command`` under phase F6 (``install-reportlab`` or ``install-pypdf``).
    The pip process ran in every non-``already_present`` outcome, so status is
    ``executed`` with the real ``exit_code`` — the ledger never hides a failure.
    """
    if outcome.get("status") == "already_present":
        return
    entry = {
        "phase": "F6",
        "command": command,
        "started_at": started,
        "finished_at": finished,
        "status": "executed",
        "exit_code": outcome.get("exit_code", 1),
        "details": outcome.get("target") or outcome.get("details", ""),
    }
    line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
    with (evidence_dir / "exec_log.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def _valid_pdf(path: Path) -> bool:
    """Whether a rendered PDF is real: it exists, is non-empty, and starts %PDF."""
    try:
        with path.open("rb") as handle:
            head = handle.read(4)
    except OSError:
        return False
    return path.stat().st_size > 0 and head == b"%PDF"


def _profiles(args: list[str]) -> list[str]:
    """Parse --profile, validating the value; exit 1 on a bad/missing argument.

    A sanctioned F6 CLI must reject an unknown profile instead of silently
    falling back to both — invalid input is a usage error, not a default.
    """
    if "--profile" not in args:
        return list(BUILDERS)
    idx = args.index("--profile")
    if idx + 1 >= len(args):
        sys.stderr.write("error: --profile requires both|technical|managerial\n")
        sys.exit(1)
    choice = args[idx + 1]
    if choice == "both":
        return list(BUILDERS)
    if choice in BUILDERS:
        return [choice]
    sys.stderr.write(f"error: invalid --profile: {choice} (use both|technical|managerial)\n")
    sys.exit(1)


def _gate_profiles(profiles: tuple, governance: dict) -> tuple[list, dict]:
    """Split the requested profiles into buildable and blocked, **per profile**.

    The gate used to run once, for all profiles at once, and refuse everything if
    anything was missing. That meant a blank ``sprint_release`` — a field the PO
    fills — destroyed the *technical* PDF too, which does not contain it and which
    the developer needs. Losing the whole deliverable over someone else's blank
    field is not a safety property, it is a bug.

    Now each profile is gated against its own requirements: the technical report
    needs the always-required cover fields, the managerial one additionally needs the
    decision context. What can be built, is built; what cannot, says why.

    Returns ``(buildable_profiles, {profile: [missing fields]})``.
    """
    buildable, blocked = [], {}
    for profile in profiles:
        missing = missing_required(governance, (profile,))
        if missing:
            blocked[profile] = missing
        else:
            buildable.append(profile)
    return buildable, blocked


def _governance_help(blocked: dict) -> str:
    """The block message, written for the human who has to unblock it.

    The old text named ``set_governance.py`` — a script the reader has never heard
    of and cannot run. A block message that does not say how to unblock is just an
    error.
    """
    faltando = sorted({field for fields in blocked.values() for field in fields})
    exemplo = ", ".join(f'"{f}": "..."' for f in faltando[:3])
    return (
        "capa obrigatória incompleta: " + ", ".join(faltando) + ".\n"
        "Como resolver — declare os campos no `wbqa.config.json`, na raiz do projeto "
        "avaliado (versionável, e a próxima rodada não repergunta nada):\n"
        '  { "governance": { ' + exemplo + " } }\n"
        "Ou responda às perguntas da capa quando a skill perguntar, no loop principal."
    )


def _remove_derived_pdfs(evidence_dir: Path) -> None:
    """Delete any prior report PDFs so a blocked run never leaves stale output."""
    for name, _ in BUILDERS.values():
        (evidence_dir / name).unlink(missing_ok=True)


def _render_all(evidence_dir: Path, profiles: list[str]) -> list[str]:
    """Render every requested profile's PDF into the evidence dir."""
    from render_report import render_pdf
    data = collect(evidence_dir)
    generated = []
    for profile in profiles:
        name, builder = BUILDERS[profile]
        render_pdf(builder(data), evidence_dir / name)
        generated.append(name)
    return generated


def main() -> None:
    """Entry point: validate dir, gate on safe_to_export, render + verify PDFs.

    PDFs are mandatory: ReportLab absent, a render error, or an invalid PDF marks
    the run failed (exit 2). A safe_to_export policy block is a clean exit 0 with
    no PDFs by design. Stale PDFs are removed before any attempt.
    """
    args = sys.argv[1:]
    if not args:
        sys.stderr.write("usage: build_pdf_report.py <evidence_dir> [--profile both|technical|managerial]\n")
        sys.exit(1)
    evidence_dir = validate_evidence_dir(args[0])
    if evidence_dir is None:
        sys.stderr.write(f"error: not an evidence/<ts>/ directory: {args[0]}\n")
        sys.exit(1)
    profiles = _profiles(args)
    # Clear stale PDFs before any gate or render so a blocked/failed run can never
    # leave a prior run's output behind as a false positive.
    _remove_derived_pdfs(evidence_dir)
    redaction = _read_json(evidence_dir / "redaction_report.json")
    if not isinstance(redaction, dict) or redaction.get("safe_to_export") is not True:
        _emit({"generated": [], "blocked": True, "failed": False,
               "reason": "safe_to_export not true or redaction_report missing"})
    metadata = _read_json(evidence_dir / "metadata.json")
    governance = metadata.get("governance") if isinstance(metadata, dict) else None
    # Auto-fill the derivable cover fields (id/date/period) before the gate, then
    # require the rest for the profiles actually being built.
    governance = derive_cover_fields(governance, _run_meta(metadata))
    profiles, blocked = _gate_profiles(profiles, governance)
    if not profiles:
        _emit({"generated": [], "blocked": True, "failed": False,
               "blocked_profiles": blocked,
               "reason": _governance_help(blocked)})
    if not _reportlab_available():
        started = _now()
        outcome = ensure_reportlab(_reportlab_home())
        _log_install(evidence_dir, started, _now(), outcome)
        if outcome.get("status") != "installed" or not _reportlab_available():
            _emit({"generated": [], "blocked": False, "failed": True,
                   "error": "ReportLab é obrigatório e a instalação automática falhou; "
                            f"verifique conectividade/pip e reexecute ({outcome.get('details', '')})"},
                  code=2)
    try:
        generated = _render_all(evidence_dir, profiles)
    except Exception as exc:  # any render error becomes a clean failed payload, not a traceback
        _remove_derived_pdfs(evidence_dir)
        _emit({"generated": [], "blocked": False, "failed": True,
               "error": f"falha ao renderizar PDF obrigatório: {exc}"}, code=2)
    invalid = [name for name in generated if not _valid_pdf(evidence_dir / name)]
    if invalid:
        _remove_derived_pdfs(evidence_dir)
        _emit({"generated": [], "blocked": False, "failed": True,
               "error": f"PDF obrigatório inválido/vazio: {', '.join(invalid)}"}, code=2)
    write_manifest(evidence_dir)
    started = _now()
    try:
        quality = validate_pdf_output(evidence_dir, profiles)
    except Exception as exc:  # e.g. corrupt %PDF triggers pypdf internal error
        _remove_derived_pdfs(evidence_dir)
        # Re-write the manifest so it never lists a PDF that was just removed after
        # the gate raised — consistent terminal state, same as a normal gate failure.
        write_manifest(evidence_dir)
        _emit({"generated": [], "blocked": False, "failed": True,
               "error": f"gate de qualidade do PDF falhou com exceção: {exc}"}, code=2)
    # Audit the controlled pypdf install in the same ledger as the ReportLab one.
    _log_install(evidence_dir, started, _now(), quality.get("pypdf", {}),
                 command="install-pypdf")
    if not quality.get("passed"):
        _remove_derived_pdfs(evidence_dir)
        # Re-write the manifest so it never lists a PDF that was just removed: a
        # failed gate must leave consistent evidence, not a stale "generated" entry.
        write_manifest(evidence_dir)
        _emit({"generated": [], "blocked": False, "failed": True,
               "error": "gate de qualidade do PDF falhou (F6): "
                        + "; ".join(quality.get("issues", []))}, code=2)
    # A partially blocked run is NOT a clean success. The technical PDF exists, the
    # managerial one does not, and the caller has to know which and why — otherwise
    # "concluído" reads as "os dois PDFs saíram", which would be false.
    payload = {"generated": generated, "blocked": bool(blocked), "failed": False}
    if blocked:
        payload["blocked_profiles"] = blocked
        payload["reason"] = _governance_help(blocked)
    _emit(payload)


if __name__ == "__main__":
    main()

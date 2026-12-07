#!/usr/bin/env python3
"""Collect raw report data from a White-Box QA evidence dir (ReportLab pipeline).

Reads the canonical artifacts (findings.json, coverage.json, metadata.json,
redaction_report.json, exec_log.jsonl) plus the v2 artifacts (mutation.json,
test_results.json, components.json, thresholds.json) and returns a single flat
dict of raw figures. This is the data layer feeding _report_model.py — it does NO
rendering and imports no ReportLab. Each v2 artifact degrades to a null/empty
default when absent, malformed, or off-shape; the exec_log status semantics
(CA-52) stay identical to the retired build_pdf_spec.py.

Usage (as a library):
    from _report_data import collect
    data = collect(evidence_dir)
"""

import json
from pathlib import Path

from thresholds import load_thresholds


def _read_json(path: Path):
    """Return parsed JSON or None if the file is absent/unreadable/invalid."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# Canonical evidence artifacts whose presence the report indexes (§6.1/§14.1).
_CANONICAL_FILES = (
    "metadata.json", "plan.md", "findings.json", "coverage.json",
    "mutation.json", "test_results.json", "components.json",
    "exec_log.jsonl", "redaction_report.json", "dependency_audit.json",
    "rules_catalog.json", "logic_validation.json",
)

# exec_log fields surfaced verbatim for the environment/execution sections (§8.3).
_EXEC_FIELDS = ("phase", "command", "status", "exit_code", "limitation")


def _present_artifacts(evidence_dir: Path) -> list:
    """List the canonical artifacts that actually exist in the evidence dir."""
    return [name for name in _CANONICAL_FILES if (evidence_dir / name).is_file()]


def _exec_entries(evidence_dir: Path) -> list:
    """Parse exec_log.jsonl into compact {phase, command, status, exit_code} rows."""
    log = evidence_dir / "exec_log.jsonl"
    if not log.is_file():
        return []
    entries = []
    for raw in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip():
            continue
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append({field: entry.get(field) for field in _EXEC_FIELDS})
    return entries


def _exec_summary(evidence_dir: Path) -> str:
    """Summarize exec_log.jsonl as '<ok> ok, <fail> com falha[, <n> ignorado]'.

    status=skipped (CA-52) is its own bucket so a not-executed command with
    exit_code=null is never miscounted as a failure.
    """
    log = evidence_dir / "exec_log.jsonl"
    if not log.is_file():
        return "n/a"
    ok = fail = skipped = 0
    for raw in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip():
            continue
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        status = entry.get("status", "executed")
        if status == "skipped":
            skipped += 1
        elif status == "executed" and entry.get("exit_code", 0) == 0:
            ok += 1
        else:
            fail += 1
    summary = f"{ok} ok, {fail} com falha"
    return summary + f", {skipped} ignorado" if skipped else summary


def _unanchored_limitation(dependency_audit) -> list:
    """F3.8 deps with no manifest line stay out of findings; say how many."""
    posture = (dependency_audit or {}).get("posture") or dependency_audit or {}
    count = (posture.get("summary") or {}).get("unanchored") or 0
    if not count:
        return []
    return [f"{count} dependência(s) vulnerável(is) ou defasada(s) sem linha no manifesto "
            "ficaram fora dos achados (ver dependency_audit.json)"]


def _coverage_files(coverage: dict, project_path) -> list:
    """Covered file paths, relative to the project root when they sit under it."""
    root = str(project_path or "").replace("\\", "/").rstrip("/")
    paths = []
    for entry in coverage.get("files") or []:
        path = entry.get("path") if isinstance(entry, dict) else None
        if not path:
            continue
        path = path.replace("\\", "/")
        if root and path.lower().startswith(root.lower() + "/"):
            path = path[len(root) + 1:]
        paths.append(path)
    return paths


def _planned_commands(evidence_dir: Path) -> list:
    """Commands approved at the F2 gate (plan_commands.json), [] when absent."""
    plan = _read_json(evidence_dir / "plan_commands.json")
    if not isinstance(plan, list):
        return []
    return [row["command"] for row in plan if isinstance(row, dict) and row.get("command")]


def collect(evidence_dir: Path) -> dict:
    """Gather the raw report figures from the evidence dir's canonical files."""
    redaction = _read_json(evidence_dir / "redaction_report.json")
    payload = _read_json(evidence_dir / "findings.json")
    findings = payload.get("findings", []) if isinstance(payload, dict) else []
    coverage = coverage if isinstance(coverage := _read_json(evidence_dir / "coverage.json"), dict) else {}
    meta = meta if isinstance(meta := _read_json(evidence_dir / "metadata.json"), dict) else {}
    governance = meta.get("governance") if isinstance(meta.get("governance"), dict) else {}
    mutation = mut if isinstance(mut := _read_json(evidence_dir / "mutation.json"), dict) else None
    test_results = tr if isinstance(tr := _read_json(evidence_dir / "test_results.json"), dict) else None
    components = comp if isinstance(comp := _read_json(evidence_dir / "components.json"), list) else []
    dependency_audit = da if isinstance(da := _read_json(evidence_dir / "dependency_audit.json"), dict) else None
    logic_validation = lv if isinstance(lv := _read_json(evidence_dir / "logic_validation.json"), dict) else None
    rules_catalog = rc if isinstance(rc := _read_json(evidence_dir / "rules_catalog.json"), dict) else None
    installed_tools = it if isinstance(it := meta.get("installed_tools"), list) else []
    return {
        "findings": findings,
        "generated_at": (redaction or {}).get("generated_at", "n/a"),
        "project": Path(meta.get("project_path", "")).name or "Projeto",
        "timestamp": meta.get("timestamp", "n/a"),
        "coverage_pct": coverage.get("coverage_pct"),
        "branches_pct": coverage.get("branches_pct"),
        "functions_pct": coverage.get("functions_pct"),
        "observed_coverage": coverage.get("observed_stdout"),
        "limitation": coverage.get("limitation"),
        "mutation": mutation,
        "test_results": test_results,
        "components": components,
        "dependency_audit": dependency_audit,
        "logic_validation": logic_validation,
        "rules_catalog": rules_catalog,
        "governance": governance,
        "installed_tools": installed_tools,
        "stack": meta.get("stack", "n/a"),
        "scope": meta.get("scope", "n/a"),
        "redaction_report": redaction if isinstance(redaction, dict) else {},
        "present_artifacts": _present_artifacts(evidence_dir),
        "exec_entries": _exec_entries(evidence_dir),
        "coverage_files": _coverage_files(coverage, meta.get("project_path")),
        "planned_commands": _planned_commands(evidence_dir),
        "cloudflare_run": cloudflare_run if isinstance(cloudflare_run := _read_json(
            evidence_dir / "chat-session-resources" / "aec-security-audit" / "run-metadata.json"),
            dict) else None,
        "thresholds": load_thresholds(evidence_dir),
        "exec_summary": _exec_summary(evidence_dir),
        "limitations": [f["limitation"] for f in findings
                        if isinstance(f, dict) and f.get("limitation")]
                       + [e["limitation"] for e in _exec_entries(evidence_dir)
                          if e.get("command") == "aec-security-audit"
                          and e.get("status") == "executed" and e.get("limitation")]
                       + _unanchored_limitation(dependency_audit),
    }

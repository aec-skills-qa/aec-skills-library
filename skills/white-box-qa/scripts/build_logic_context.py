#!/usr/bin/env python3
"""Assemble logic_context.json — what the F3.9 logic validator analyzes, and why.

The validator must not re-derive what earlier phases measured. This script crosses
their artifacts deterministically: hotspots rank the targets, critical paths
promote them, uncovered branches and surviving mutants say where a wrong rule would
go unnoticed, the test census names the tests that should pin the rule, and prior
findings keep the validator from re-raising them.

Usage:
    python3 build_logic_context.py <evidence_dir> <project_root> \
        [--config=<wbqa.config.json>] [--top=25]

Prints JSON on stdout, exit 0. Bad arguments → exit 1. A missing or unreadable
artifact becomes a `limitation`, never an exception.
"""

import json
import sys
from pathlib import Path
from typing import Any, Optional

import _project_walk as walk
from coverage_findings import is_critical

DEFAULT_TOP = 25
INPUTS: dict[str, str] = {
    "coverage": "coverage.json", "hotspots": "hotspots.json", "mutation": "mutation.json",
    "test_census": "inventory/test_census.json", "findings": "findings.json",
    "rules_catalog": "rules_catalog.json",
}


def _read(path: Path) -> Optional[Any]:
    """Parsed JSON, or None when absent/unreadable."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _norm(path: Any) -> str:
    """Forward slashes, no leading './'."""
    text = str(path or "").replace("\\", "/")
    return text[2:] if text.startswith("./") else text


def _same_file(a: Any, b: Any) -> bool:
    """Suffix match on normalized paths (reports mix absolute paths and basenames)."""
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return False
    return a == b or a.endswith("/" + b) or b.endswith("/" + a)


def _critical_globs(config_path: Optional[Path]) -> list[str]:
    """critical_paths globs from wbqa.config.json ([] when absent/invalid)."""
    config = _read(config_path) if config_path else None
    globs = config.get("critical_paths") if isinstance(config, dict) else None
    return [g for g in globs if isinstance(g, str) and g.strip()] if isinstance(globs, list) else []


def _on_critical(file: Any, globs: list[str]) -> bool:
    """Delegates to coverage_findings.is_critical — the ``**`` vs ``*`` contract
    documented to the user (references/phases-F0-F2.md); ``fnmatch`` gets this
    wrong (its ``*`` crosses directory separators)."""
    return is_critical(_norm(file), globs)


def _target_from_hotspot(entry: dict, globs: list[str]) -> dict:
    return {
        "file": _norm(entry.get("file")), "function": entry.get("function") or entry.get("name"),
        "start_line": entry.get("start_line"), "end_line": entry.get("end_line"),
        "ccn": entry.get("ccn"), "risk": entry.get("risk"), "basis": entry.get("basis"),
        "uncovered_lines": entry.get("uncovered_lines") or [],
        "uncovered_branch_lines": entry.get("uncovered_branch_lines") or [],
        "on_critical_path": _on_critical(entry.get("file"), globs),
    }


def _hotspot_targets(hotspots: Any, globs: list[str], top: int) -> list[dict]:
    """Top-N hotspots by risk (None last); critical-path entries first, order kept."""
    entries = hotspots.get("hotspots") if isinstance(hotspots, dict) else None
    if not isinstance(entries, list):
        return []
    ranked = sorted((e for e in entries if isinstance(e, dict)),
                    key=lambda e: (e.get("risk") is None, -(e.get("risk") or 0)))
    critical = [e for e in ranked if _on_critical(e.get("file"), globs)]
    others = [e for e in ranked if not _on_critical(e.get("file"), globs)]
    return [_target_from_hotspot(e, globs) for e in (critical + others)[:top]]


def _critical_file_targets(project_root: Path, globs: list[str], top: int) -> list[dict]:
    """No hotspots (e.g. --no-exec): one file-level target per critical-path file.

    Walks the tree once (like _project_walk.any_match) instead of expanding each
    glob with Path.glob — on Python < 3.13 a pattern ending in ``**`` only matches
    directories, silently dropping every file this fallback exists to find.
    """
    files = sorted({
        rel for path in project_root.rglob("*") if path.is_file()
        for rel in [path.relative_to(project_root).as_posix()]
        if walk.SKIP_DIRS.isdisjoint(path.relative_to(project_root).parts)
        and is_critical(rel, globs)
    })
    return [{"file": f, "function": None, "start_line": None, "end_line": None, "ccn": None,
             "risk": None, "basis": None, "uncovered_lines": [], "uncovered_branch_lines": [],
             "on_critical_path": True} for f in files[:top]]


def _survivors(mutation: Any) -> list:
    """Survivor list from mutation.json (run_mutation's `report`, or a bare parse result)."""
    if not isinstance(mutation, dict):
        return []
    report = mutation.get("report") if isinstance(mutation.get("report"), dict) else mutation
    survivors = report.get("survivors")
    return survivors if isinstance(survivors, list) else []


def _survivors_for(target: dict, survivors: list) -> list[dict]:
    """Surviving mutants inside the target's file (and line range, when known)."""
    start, end = target["start_line"], target["end_line"]
    ranged = isinstance(start, int) and isinstance(end, int)
    out = []
    for item in survivors:
        if not isinstance(item, dict) or not _same_file(item.get("file"), target["file"]):
            continue
        line = item.get("line")
        if ranged and not (isinstance(line, int) and start <= line <= end):
            continue
        out.append({"line": line, "mutator": item.get("mutator")})
    return out


def _related_tests(target_file: str, census: Any) -> list[str]:
    """Test files whose name contains the target's stem (heuristic, case-insensitive)."""
    stem = Path(target_file).stem.lower()
    by_file = census.get("by_file") if isinstance(census, dict) else None
    if not stem or not isinstance(by_file, list):
        return []
    return sorted({_norm(e.get("path")) for e in by_file
                   if isinstance(e, dict) and stem in Path(_norm(e.get("path"))).name.lower()})


def _prior_findings(target_file: str, findings: Any) -> list[str]:
    """Ids of findings already recorded on the target's file."""
    items = findings.get("findings") if isinstance(findings, dict) else None
    return sorted({f["id"] for f in items or []
                   if isinstance(f, dict) and isinstance(f.get("id"), str)
                   and _same_file(f.get("file"), target_file)})


def build_context(evidence_dir: Path, project_root: Path, config_path: Optional[Path], top: int) -> dict:
    """The logic_context.json document (see the module docstring)."""
    loaded = {key: _read(evidence_dir / rel) for key, rel in INPUTS.items()}
    limitations = [f"{rel} ausente ou ilegível" for key, rel in INPUTS.items() if loaded[key] is None]
    globs = _critical_globs(config_path)
    targets = _hotspot_targets(loaded["hotspots"], globs, top)
    if not targets:
        targets = _critical_file_targets(project_root, globs, top)
        limitations.append("sem hotspots — alvos por critical_paths (nível de arquivo)")
    survivors = _survivors(loaded["mutation"])
    for target in targets:
        target["mutation_survivors"] = _survivors_for(target, survivors)
        target["related_tests"] = _related_tests(target["file"], loaded["test_census"])
        target["prior_findings"] = _prior_findings(target["file"], loaded["findings"])
    return {
        "inputs": {key: value is not None for key, value in loaded.items()},
        "targets": targets,
        "untested_files": sorted({t["file"] for t in targets
                                  if t["on_critical_path"] and not t["related_tests"]}),
        "limitations": limitations,
    }


def _flag(argv: list[str], name: str) -> Optional[str]:
    prefix = f"--{name}="
    return next((a[len(prefix):] for a in argv if a.startswith(prefix)), None)


def main() -> None:
    """CLI entry: print logic_context JSON; exit 1 only on bad arguments."""
    argv = sys.argv[1:]
    positional = [a for a in argv if not a.startswith("--")]
    if len(positional) != 2:
        sys.stderr.write("usage: build_logic_context.py <evidence_dir> <project_root> "
                         "[--config=<wbqa.config.json>] [--top=25]\n")
        sys.exit(1)
    top_raw = _flag(argv, "top") or str(DEFAULT_TOP)
    if not top_raw.isdigit() or int(top_raw) < 1:
        sys.stderr.write(f"error: --top must be a positive int: {top_raw!r}\n")
        sys.exit(1)
    config = _flag(argv, "config")
    context = build_context(Path(positional[0]), Path(positional[1]),
                            Path(config) if config else None, int(top_raw))
    sys.stdout.write(json.dumps(context, indent=2, ensure_ascii=False) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Detect the technology stack of a project for White-Box QA Assessment v1.

Emits a JSON descriptor on stdout (detected stacks, primary stack, runners,
linters, coverage files, SAST tools). Static tables live in
``_stack_detection_tables``; this module keeps the detection logic and CLI.

Usage:
    python3 detect_stack.py <project_path>

Exit codes:
    0 - detection succeeded (JSON on stdout)
    1 - project_path missing or not a directory (reason on stderr)
"""

import json
import sys
from pathlib import Path
from typing import Any

import _stack_detection_tables as tables
import _project_walk as walk


def _detect_stacks(project: Path) -> list[str]:
    """Return the list of stacks whose indicator files exist in project.

    Indicators may be exact names or globs, matched anywhere in the tree
    (skipping SKIP_DIRS) via the shared walk — so a subproject's pom.xml or a
    nested *.csproj counts, not only a root-level file.
    """
    detected: list[str] = []
    for stack, indicators in tables.STACK_INDICATORS.items():
        if walk.any_match(project, indicators):
            detected.append(stack)
    if "nodejs" in detected and (project / "tsconfig.json").exists():
        detected.append("typescript")
    return detected


def _package_deps(project: Path) -> set[str]:
    """Return dependency names from package.json (deps + devDeps).

    Returns an empty set when package.json is absent or unreadable — an
    unreadable manifest must never let us infer a framework that isn't there.
    """
    manifest = project / "package.json"
    if not manifest.exists():
        return set()
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    deps: set[str] = set()
    for key in ("dependencies", "devDependencies"):
        section = data.get(key)
        if isinstance(section, dict):
            deps.update(section)
    return deps


def _has_marker(project: Path, files: list[str], deps: set[str], markers: list[str]) -> bool:
    """True when any indicator file exists or any dependency marker is present."""
    if any((project / name).exists() for name in files):
        return True
    return any(marker in deps for marker in markers)


def _detect_by_markers(
    project: Path, deps: set[str], table: dict[str, tuple[list[str], list[str]]]
) -> list[str]:
    """Return table keys whose file/dependency markers match, preserving order."""
    return [n for n, (f, m) in table.items() if _has_marker(project, f, deps, m)]


def _select(table: dict[str, Any], stacks: list[str]) -> dict[str, Any]:
    """Project a stack->value table onto only the detected stacks."""
    return {stack: table[stack] for stack in stacks if stack in table}


def _bin_exists(bin_dir: Path, tool: str) -> bool:
    """True when node_modules/.bin holds the tool (POSIX symlink or Windows shim)."""
    return any((bin_dir / f"{tool}{ext}").exists() for ext in ("", ".cmd", ".ps1"))


def _node_tooling(project: Path, stacks: list[str], frameworks: list[str]) -> dict[str, Any] | None:
    """Probe local node verifier availability so F2 never plans a missing tool (B1/B2)."""
    if not (tables.NODE_STACKS & set(stacks)):
        return None
    node_modules = project / "node_modules"
    bin_dir = node_modules / ".bin"
    tools = list(tables.NODE_PREFLIGHT_BINS) + (["ng"] if "angular" in frameworks else [])
    local_bin = {tool: _bin_exists(bin_dir, tool) for tool in tools}
    missing_bins = [tool for tool, present in local_bin.items() if not present]
    if not node_modules.is_dir():
        limitation = tables.NODE_DEPS_MISSING
    elif missing_bins:
        limitation = tables.NODE_BINS_MISSING
    else:
        limitation = None
    return {"node_modules_present": node_modules.is_dir(), "local_bin": local_bin,
            "missing_bins": missing_bins, "limitation": limitation}


def _python_manifest_text(project: Path) -> str:
    """Concatenated lowercased text of Python dependency manifests (best effort).

    An unreadable manifest is skipped — it must never let us infer a tool that
    isn't there.
    """
    text = ""
    for name in tables.PYTHON_MANIFESTS:
        manifest = project / name
        if not manifest.exists():
            continue
        try:
            text += manifest.read_text(encoding="utf-8").lower()
        except OSError:
            continue
    return text


def _mutation_tools(project: Path, deps: set[str]) -> list[str]:
    """Detect mutation-testing tools already declared (JS deps + Python manifests)."""
    found = [dep for dep in tables.MUTATION_JS_DEPS if dep in deps]
    text = _python_manifest_text(project)
    found += [marker for marker in tables.MUTATION_PY_MARKERS if marker in text]
    return found


def build_report(project: Path) -> dict[str, Any]:
    """Assemble the full stack-detection report for the project."""
    stacks = _detect_stacks(project)
    primary = stacks[0] if stacks else None
    ci_files = [n for n in tables.CI_INDICATORS if (project / n).exists()]
    deps = _package_deps(project)
    frameworks = _detect_by_markers(project, deps, tables.FRAMEWORK_MARKERS)
    test_runners = _detect_by_markers(project, deps, tables.TEST_RUNNER_MARKERS)
    has_cov = bool(frameworks or test_runners)
    coverage_paths = list(tables.FRAMEWORK_COVERAGE_PATHS) if has_cov else []
    return {
        "detected_stacks": stacks,
        "primary_stack": primary,
        "runners": _select(tables.STACK_RUNNERS, stacks),
        "linters": _select(tables.STACK_LINTERS, stacks),
        "coverage_files": _select(tables.STACK_COVERAGE_FILES, stacks),
        "sast_tools": _select(tables.STACK_SAST_TOOLS, stacks),
        "has_docker": (project / "Dockerfile").exists(),
        "has_ci": bool(ci_files),
        "ci_files": ci_files,
        "unknown": not stacks,
        "frameworks": frameworks,
        "test_runners": test_runners,
        "coverage_paths": coverage_paths,
        "node_tooling": _node_tooling(project, stacks, frameworks),
        "mutation_tools": _mutation_tools(project, deps),
    }


def main() -> None:
    """Entry point: validate args, resolve project, build report, print JSON."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: detect_stack.py <project_path>\n")
        sys.exit(1)
    project = Path(sys.argv[1]).resolve()
    if not project.is_dir():
        sys.stderr.write(f"error: not a directory: {project}\n")
        sys.exit(1)
    report = build_report(project)
    sys.stdout.write(json.dumps(report, indent=2) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

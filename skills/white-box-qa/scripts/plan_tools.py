#!/usr/bin/env python3
"""Plan which missing tools F2 may propose installing for White-Box QA v2.

Read-only and side-effect-free: this NEVER installs anything. It consumes a
``detect_stack`` report and a list of target tools and emits, per tool, whether
it is already available and whether it is an install candidate. A tool is a
candidate only when it is (a) on the hardcoded ``CANDIDATE_INSTALL_TOOLS`` allowlist
and (b) not already available. Anything off the allowlist is never a candidate —
the actual install (install_tools.py, gated by F2) is a separate, ADR-gated step.

Usage:
    python3 plan_tools.py <stack_report.json> <tool> [<tool> ...]

Exit: 0 with {"install_candidates": [...]} on stdout; 1 on bad args/JSON.
"""

import json
import sys
from pathlib import Path

# tool name -> the local-only install command F2 would propose. Hardcoded and
# short by design; widening it is a security-relevant change.
CANDIDATE_INSTALL_TOOLS: dict[str, str] = {
    "@stryker-mutator/core": "npm i -D @stryker-mutator/core",
    "mutmut": "pip install mutmut",
    "pytest-cov": "pip install pytest-cov",
    "coverage": "pip install coverage",
    "semgrep": "pip install semgrep",
    "lizard": "pip install lizard",
}


def _available_tools(stack_report: dict) -> set[str]:
    """Set of tool names the report shows as already present (mutation + SAST)."""
    present: set[str] = set(stack_report.get("mutation_tools", []) or [])
    sast = stack_report.get("sast_tools", {})
    if isinstance(sast, dict):
        present.update(sast.values())
    return present


def _rationale(allowed: bool, available: bool) -> str:
    """Short human-readable reason for the candidate verdict."""
    if available:
        return "já disponível no projeto — não instalar"
    if not allowed:
        return "fora da allowlist de install — apenas reportar limitação"
    return "ausente e na allowlist — candidato a install gated (F2)"


def plan_install_candidates(stack_report: dict, targets: list[str]) -> list[dict]:
    """Map each target tool to its availability and install-candidate verdict."""
    available = _available_tools(stack_report)
    candidates = []
    for tool in targets:
        allowed = tool in CANDIDATE_INSTALL_TOOLS
        is_available = tool in available
        is_candidate = allowed and not is_available
        candidates.append({
            "tool": tool,
            "available": is_available,
            "install_candidate": is_candidate,
            "install_cmd": CANDIDATE_INSTALL_TOOLS[tool] if is_candidate else None,
            "rationale": _rationale(allowed, is_available),
        })
    return candidates


def main() -> None:
    """Entry point: load the stack report, plan candidates for the target tools."""
    args = sys.argv[1:]
    if len(args) < 2:
        sys.stderr.write("usage: plan_tools.py <stack_report.json> <tool> [<tool> ...]\n")
        sys.exit(1)
    try:
        report = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"error: cannot read stack report {args[0]}: {exc}\n")
        sys.exit(1)
    candidates = plan_install_candidates(report, args[1:])
    sys.stdout.write(json.dumps({"install_candidates": candidates}, indent=2) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

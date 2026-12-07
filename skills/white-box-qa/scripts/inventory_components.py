#!/usr/bin/env python3
"""Build a component inventory for White-Box QA v2 (SP-1/PR-3, CA-57).

Walks a project directory with Glob patterns, enriches each file with:
- language (by extension)
- changed (True if file appears in `git diff --name-only <base>..HEAD`)
- responsible (best-effort: `git log -1 --format=%ae -- <file>`)

Always read-only: NEVER writes, NEVER stages, NEVER commits.
subprocess calls are limited to:
  git -C <proj> diff --name-only <base>..HEAD
  git -C <proj> log -1 --format=%ae -- <file>

Usage:
    python3 inventory_components.py <project_path> [base_ref]
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Optional


# Extension → language label
_LANG_MAP: dict[str, str] = {
    ".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript",
    ".java": "Java", ".kt": "Kotlin", ".go": "Go",
    ".rb": "Ruby", ".rs": "Rust", ".cs": "C#",
    ".cpp": "C++", ".cc": "C++", ".c": "C",
    ".php": "PHP", ".swift": "Swift", ".scala": "Scala",
    ".sh": "Shell", ".bash": "Shell",
}

# File patterns that are worth inventorying
_GLOB_PATTERNS = [
    "**/*.py", "**/*.ts", "**/*.tsx", "**/*.js", "**/*.jsx",
    "**/*.java", "**/*.kt", "**/*.go", "**/*.rb", "**/*.rs",
    "**/*.cs", "**/*.cpp", "**/*.c", "**/*.php", "**/*.swift",
]

# Directories to always exclude (node_modules, caches, build artefacts)
_EXCLUDE_PARTS = {
    "node_modules", ".git", "__pycache__", ".pytest_cache",
    "dist", "build", ".tox", "venv", ".venv", "target",
}

# Safety: never use git write operations or destructive flags
_GIT_READ_ONLY_VERBS = frozenset(["diff", "log"])


def _language(path: Path) -> str:
    """Map file extension to language label; unknown → 'Other'."""
    return _LANG_MAP.get(path.suffix.lower(), "Other")


def _component_type(path: Path) -> str:
    """Heuristic type from path segments (test → test, otherwise source)."""
    parts_lower = {p.lower() for p in path.parts}
    if parts_lower & {"test", "tests", "__tests__", "spec", "specs"}:
        return "test"
    return "source"


def _is_excluded(path: Path, project_root: Path) -> bool:
    """True when any path part matches the exclusion set."""
    try:
        rel = path.relative_to(project_root)
    except ValueError:
        return True
    return bool(set(rel.parts) & _EXCLUDE_PARTS)


def _run_git(project: Path, args: list[str]) -> Optional[str]:
    """Run a git read-only command; return stdout or None on failure.

    Only diff and log are permitted (CA-57 read-only contract).
    """
    if args[0] not in _GIT_READ_ONLY_VERBS:
        return None
    try:
        result = subprocess.run(
            ["git", "-C", str(project)] + args,
            capture_output=True, text=True, timeout=15,
        )
        return result.stdout if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _changed_files(project: Path, base_ref: Optional[str]) -> Optional[set[str]]:
    """Return rel-paths of files changed since base_ref; None if git unavailable."""
    if base_ref is None:
        return None
    out = _run_git(project, ["diff", "--name-only", f"{base_ref}..HEAD"])
    if out is None:
        return None
    return {line.strip() for line in out.splitlines() if line.strip()}


def _responsible(project: Path, rel_path: str) -> Optional[str]:
    """Return the last-commit author email for the file; None on failure."""
    out = _run_git(project, ["log", "-1", "--format=%ae", "--", rel_path])
    if out is None:
        return None
    email = out.strip()
    return email if email else None


def _gather_files(project: Path) -> list[Path]:
    """Collect all inventoriable files, excluding noise directories."""
    seen: set[Path] = set()
    files: list[Path] = []
    for pattern in _GLOB_PATTERNS:
        for match in sorted(project.glob(pattern)):
            if match.is_file() and match not in seen and not _is_excluded(match, project):
                seen.add(match)
                files.append(match)
    return files


def build_inventory(project: Path, base_ref: Optional[str]) -> list[dict]:
    """Build the component inventory list.

    Each entry: {name, type, language, path, changed, responsible, notes}.
    """
    changed = _changed_files(project, base_ref)
    files = _gather_files(project)
    inventory: list[dict] = []
    for f in files:
        try:
            rel = str(f.relative_to(project)).replace("\\", "/")
        except ValueError:
            rel = str(f)
        is_changed = (rel in changed) if changed is not None else None
        responsible = _responsible(project, rel) if changed is not None else None
        inventory.append({
            "name": f.name,
            "type": _component_type(f),
            "language": _language(f),
            "path": rel,
            "changed": is_changed,
            "responsible": responsible,
            "notes": None,
        })
    return inventory


def main() -> None:
    """Entry point: walk project, emit components JSON, exit 0."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: inventory_components.py <project_path> [base_ref]\n")
        sys.exit(1)
    project = Path(sys.argv[1]).resolve()
    if not project.is_dir():
        sys.stderr.write(f"error: not a directory: {project}\n")
        sys.exit(1)
    base_ref = sys.argv[2] if len(sys.argv) >= 3 else None
    inventory = build_inventory(project, base_ref)
    sys.stdout.write(json.dumps(inventory, indent=2, ensure_ascii=False) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

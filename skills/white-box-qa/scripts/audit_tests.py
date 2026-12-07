#!/usr/bin/env python3
"""Assertion census over the project's test suite (PR-2).

The S9 sweep used to tell the agent to open "a sample of 3 to 5" test files and
judge whether they assert anything. A sample of 3 in a suite of 400 supports no
conclusion at all — and coverage is exactly the metric that a test file with no
assertions inflates: the code runs, the line counts as covered, and nothing is
checked.

This is mechanical work, so a script does it, over **100%** of the files:

- assertions per file (a file with zero is a finding, not a footnote)
- ``skip`` / ``xfail`` / ``@Disabled`` — tests that are shipped switched off
- **focused** tests (``.only`` / ``fdescribe``): these do not disable one test,
  they disable every *other* test in the suite. A single ``it.only`` left in a
  file can silently reduce a 400-test run to 1 passing test — and the pipeline
  stays green.

Read-only, no writes, always exits 0 unless the arguments are wrong.

Usage:
    python3 audit_tests.py <project_root> [--scope=<subdir>]
"""

import json
import re
import sys
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Optional

# Test-file shapes, mirroring the S9 globs. Kept deliberately broad: a false
# positive here costs one parsed file, a false negative hides a whole suite.
TEST_GLOBS: tuple = (
    "**/test_*.py", "**/*_test.py", "**/*_test.go", "**/*_spec.rb",
    "**/*.test.*", "**/*.spec.*", "**/*Test.java", "**/*Tests.java",
    "**/tests/**/*", "**/test/**/*", "**/__tests__/**/*", "**/spec/**/*",
)

# Never walked: vendored code is not this project's test suite, and evidence/ is
# our own output.
PRUNED_DIRS: frozenset = frozenset({
    "node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build",
    "target", "vendor", "evidence", ".tox", ".pytest_cache", "coverage",
})

# Source extensions worth parsing; anything else under tests/ (fixtures, JSON,
# snapshots, images) is not a test file and must not dilute the census.
SOURCE_SUFFIXES: frozenset = frozenset({
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".go", ".java", ".rb", ".rs", ".kt",
})

# What makes a file a TEST file: it declares at least one test. A file that sits
# under tests/ but declares nothing is a helper/fixture/factory — and a helper
# with no assertions is normal, not a finding. Without this rule the census
# accuses `test/helpers/fake-git-store.js` of "asserting nothing", which is true
# and irrelevant, and the reader stops trusting the whole section.
TEST_DECL_PATTERNS: tuple = (
    r"\bdef\s+test\w*\s*\(",                       # pytest / unittest
    r"(?<![.\w])(?:it|test|describe|context)\s*(?:\.\w+)?\s*\(",  # jest, mocha, jasmine; not regex.test(
    r"(?<![.\w])(?:it|describe|context)\s+['\"]",  # rspec: it 'x' do
    r"\bfunc\s+Test\w*\s*\(",                      # go
    r"@Test\b",                                    # junit
    r"#\[test\]",                                  # rust
)

ASSERTION_PATTERNS: tuple = (
    r"\bassert\b",                    # python, rust, java bare assert
    r"\bassert[A-Z_]\w*\s*\(",        # assertEquals, assert_equal, assertTrue
    r"\bexpect\s*\(",                 # jest, jasmine, chai, rspec
    r"\.should\b",                    # chai/should, rspec
    r"\bt\.(?:Error|Fatal|Errorf|Fatalf)\s*\(",  # go stdlib testing
    r"\brequire\.\w+\s*\(",           # go testify require
    r"\bassert\.\w+\s*\(",            # go testify assert / chai assert
)

SKIP_PATTERNS: tuple = (
    r"@pytest\.mark\.(?:skip|xfail)", r"@unittest\.skip", r"\bpytest\.skip\s*\(",
    r"\b(?:it|test|describe|context)\.skip\s*\(", r"\bx(?:it|describe|test)\s*\(",
    r"\bt\.Skip\s*\(", r"@Disabled\b", r"@Ignore\b", r"^\s*skip\b",
)

# Focused tests: these silently disable everything around them.
FOCUS_PATTERNS: tuple = (
    r"\b(?:it|test|describe|context)\.only\s*\(",
    r"\bf(?:it|describe)\s*\(",
)

_TEST_DECL_RE = re.compile("|".join(TEST_DECL_PATTERNS))
_ASSERTION_RE = re.compile("|".join(ASSERTION_PATTERNS))
_SKIP_RE = re.compile("|".join(SKIP_PATTERNS))
_FOCUS_RE = re.compile("|".join(FOCUS_PATTERNS))

# Comment prefixes stripped before matching. Crude on purpose: a full parser per
# language is not worth it here, and the failure mode is a slightly high
# assertion count, never a missed empty file.
_COMMENT_RE = re.compile(r"^\s*(?:#|//|\*|/\*)")


def _is_pruned(path: Path, root: Path) -> bool:
    """True when any path segment below root is a vendored/output directory."""
    return any(part in PRUNED_DIRS for part in path.relative_to(root).parts)


# TEST_GLOBS split once: directory globs (`**/tests/**/*`) and file-name globs (`**/*.spec.*`).
_TEST_DIRS = frozenset(g.split("/")[1] for g in TEST_GLOBS if g.endswith("/**/*"))
_TEST_NAME_GLOBS = tuple(g.removeprefix("**/") for g in TEST_GLOBS if not g.endswith("/**/*"))


def is_test_path(path: str) -> bool:
    """True when a (relative or absolute) path has a test-file shape from TEST_GLOBS."""
    posix = PurePosixPath(path.replace("\\", "/"))
    if any(part in _TEST_DIRS for part in posix.parts[:-1]):
        return True
    return any(fnmatchcase(posix.name, glob) for glob in _TEST_NAME_GLOBS)


def find_test_files(root: Path) -> list[Path]:
    """Every test-shaped source file under root, deduplicated and sorted."""
    found: set[Path] = set()
    for glob in TEST_GLOBS:
        for path in root.glob(glob):
            if not path.is_file() or path.suffix not in SOURCE_SUFFIXES:
                continue
            if _is_pruned(path, root):
                continue
            found.add(path)
    return sorted(found)


def _code_lines(text: str) -> list[tuple[int, str]]:
    """(line_number, line) for lines that are not obviously comments."""
    return [
        (n, line) for n, line in enumerate(text.splitlines(), start=1)
        if line.strip() and not _COMMENT_RE.match(line)
    ]


def _markers(lines: list[tuple[int, str]], pattern: re.Pattern, path: str) -> list[dict]:
    """Every match of pattern, with its file and line — evidence, not a count."""
    hits = []
    for number, line in lines:
        match = pattern.search(line)
        if match:
            hits.append({"file": path, "line": number, "marker": match.group(0).strip()})
    return hits


def audit_file(path: Path, root: Path) -> Optional[dict]:
    """Census one candidate file; None when unreadable (never raises).

    ``declares_test`` decides whether this counts as a test file at all — see
    ``TEST_DECL_PATTERNS``.
    """
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    rel = path.relative_to(root).as_posix()
    lines = _code_lines(text)
    return {
        "path": rel,
        "declares_test": any(_TEST_DECL_RE.search(line) for _, line in lines),
        "assertions": sum(1 for _, line in lines if _ASSERTION_RE.search(line)),
        "skips": _markers(lines, _SKIP_RE, rel),
        "focused": _markers(lines, _FOCUS_RE, rel),
        "code_lines": len(lines),
    }


def build_census(root: Path) -> dict:
    """Walk every test-shaped file and aggregate the census.

    Helpers are excluded from the counts but **listed**, not silently dropped: a
    reader who expected 24 files and sees 22 deserves to know where the other two
    went.
    """
    all_files = [a for a in (audit_file(p, root) for p in find_test_files(root)) if a]
    audited = [a for a in all_files if a["declares_test"]]
    helpers = sorted(a["path"] for a in all_files if not a["declares_test"])
    return {
        "test_files": len(audited),
        "assertions_total": sum(a["assertions"] for a in audited),
        "files_without_assertions": sorted(
            a["path"] for a in audited if a["assertions"] == 0
        ),
        "skips": [s for a in audited for s in a["skips"]],
        "focused": [f for a in audited for f in a["focused"]],
        "helpers_excluded": helpers,
        "by_file": [
            {"path": a["path"], "assertions": a["assertions"],
             "skips": len(a["skips"]), "code_lines": a["code_lines"]}
            for a in audited
        ],
        "limitation": None if audited else "no test files found",
    }


def _scoped_root(root: Path, argv: list[str]) -> Path:
    """Apply an optional --scope=<subdir>, refusing to escape the project root."""
    scope = next((a.split("=", 1)[1] for a in argv if a.startswith("--scope=")), None)
    if not scope:
        return root
    target = (root / scope).resolve()
    if not target.is_relative_to(root) or not target.is_dir():
        sys.stderr.write(f"error: --scope must be a directory inside the project: {scope}\n")
        sys.exit(1)
    return target


def main() -> None:
    """Entry point: census the project's test suite as JSON on stdout."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: audit_tests.py <project_root> [--scope=<subdir>]\n")
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    if not root.is_dir():
        sys.stderr.write(f"error: not a directory: {root}\n")
        sys.exit(1)
    census = build_census(_scoped_root(root, sys.argv[2:]))
    sys.stdout.write(json.dumps(census, indent=2) + "\n")


if __name__ == "__main__":
    main()

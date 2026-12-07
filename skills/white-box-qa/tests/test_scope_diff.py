#!/usr/bin/env python3
"""Tests for scope_diff.py: git diff scope resolution."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path


def _repo(tmpdir: Path) -> tuple[Path, str]:
    """Create a real git repo with one commit on main.

    Returns: (repo_path, main_branch_name)
    """
    repo = tmpdir / "repo"
    repo.mkdir(parents=True)

    def run(argv: list[str], **kw):
        return subprocess.run(argv, cwd=repo, capture_output=True, text=True, **kw)

    run(["git", "config", "--global", "user.email", "test@example.com"])
    run(["git", "config", "--global", "user.name", "Test User"])
    run(["git", "init"])

    (repo / "README.md").write_text("Initial\n")
    run(["git", "add", "README.md"])
    run(["git", "commit", "-m", "initial"])

    result = run(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    main_branch = result.stdout.strip()

    return repo, main_branch


def _sys_path():
    """Add scripts dir to sys.path so imports work."""
    scripts = Path(__file__).parent.parent / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))


def test_scope_diff_with_base_ref():
    """Test scope_diff when --base is provided."""
    _sys_path()
    from scope_diff import scope_diff

    with tempfile.TemporaryDirectory() as tmpdir:
        repo, main_branch = _repo(Path(tmpdir))

        # Create a branch
        subprocess.run(["git", "checkout", "-b", "feature"], cwd=repo, capture_output=True)

        # Add and modify files
        (repo / "new_file.py").write_text("print('hello')\n")
        (repo / "README.md").write_text("Initial\nUpdated\n")

        subprocess.run(["git", "add", "new_file.py", "README.md"], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add changes"], cwd=repo, capture_output=True)

        result = scope_diff(repo, base=main_branch)

        assert isinstance(result, dict)
        assert result["base"] == main_branch
        assert "new_file.py" in result["files"]
        assert "README.md" in result["files"]
        assert result["count"] == 2


def test_scope_diff_no_changes():
    """Test scope_diff when no files changed (same commit)."""
    _sys_path()
    from scope_diff import scope_diff

    with tempfile.TemporaryDirectory() as tmpdir:
        repo, main_branch = _repo(Path(tmpdir))

        # Create branch but no changes
        subprocess.run(["git", "checkout", "-b", "feature"], cwd=repo, capture_output=True)

        result = scope_diff(repo, base=main_branch)

        assert result["count"] == 0
        assert result["files"] == []


def test_scope_diff_missing_base_no_upstream():
    """Test that scope_diff fails when no base and no upstream."""
    _sys_path()
    from scope_diff import scope_diff
    from _git_workspace import WorkspaceError

    with tempfile.TemporaryDirectory() as tmpdir:
        repo, _ = _repo(Path(tmpdir))

        # Create detached branch with no tracking
        subprocess.run(["git", "checkout", "-b", "feature"], cwd=repo, capture_output=True)

        try:
            scope_diff(repo, base=None)
            assert False, "Should have raised WorkspaceError"
        except WorkspaceError as e:
            assert "no --base provided" in str(e)


def test_scope_diff_discover_upstream():
    """Test that scope_diff discovers upstream when available."""
    _sys_path()
    from scope_diff import scope_diff

    with tempfile.TemporaryDirectory() as tmpdir:
        repo, main_branch = _repo(Path(tmpdir))

        # Create feature branch with tracking
        subprocess.run(["git", "checkout", "-b", "feature"], cwd=repo, capture_output=True)
        subprocess.run(
            ["git", "branch", "-u", f"refs/heads/{main_branch}"],
            cwd=repo, capture_output=True
        )

        # Add a file
        (repo / "test.py").write_text("pass\n")
        subprocess.run(["git", "add", "test.py"], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "test"], cwd=repo, capture_output=True)

        result = scope_diff(repo, base=None)

        assert result["base"] == main_branch
        assert "test.py" in result["files"]


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

#!/usr/bin/env python3
"""The only script that writes into the analyzed project (PR-6, F3.6).

Every other write the skill performs lands in ``evidence/<ts>/``. This one puts a
generated test file into the project's own test tree — so it is the single place
where a bug becomes someone's lost work, and every rule below is a refusal rather
than a warning.

The four guards:

1. **A wbqa/ branch must be active.** Writing to the user's branch is not something
   we are willing to do, ever.
2. **Test files only.** The target must sit inside the declared test root *and* carry
   a test filename (``test_*.py``, ``*.test.ts``, ``*Test.java``…). Source code is
   never written. This assessment diagnoses; it does not "fix" your code.
3. **Never overwrite a file that is not ours.** A generated file carries a sentinel
   header. Re-running the assessment may overwrite *its own* previous output; it may
   not touch a hand-written test, ever, for any reason.
4. No absolute paths, no ``..``, no symlink escape from the project root.

A generated test is a **proposal that runs**, not a patch. It is committed to the
throwaway branch and the human reads the diff.

Usage:
    python3 write_generated_test.py <project_root> --path=<rel> --test-root=<rel> \\
        --content-file=<scratch> --timestamp=<ts>
Exit: 0 written · 1 bad args · 2 refused
"""

import re
import sys
from pathlib import Path
from typing import Optional

from _git_workspace import WorkspaceError, current_branch, is_ours

# The header every generated file carries. It is what makes rule 3 decidable: a file
# that does not start with this line was written by a human and is untouchable.
SENTINEL = "# GERADO POR white-box-qa (F3.6)"

# Where the expected value of a generated test came from. `implementation` means it
# was read off the code itself — a characterization test, which proves the code does
# what it does. `rule:<id>` means it came from a rule in rules_catalog.json, so a
# failure is a rule-violation candidate for F4.5.
_ORACLE = re.compile(r"^(implementation|rule:[A-Za-z0-9_.\-]+)$")


def valid_oracle(value: str) -> bool:
    """True for `implementation` or `rule:<id>` (id: letters, digits, _ . -)."""
    return bool(_ORACLE.match(value or ""))

# Only these shapes are a test file. A path that reaches the test root but is called
# `conftest.py` or `helpers.py` is NOT a test — and overwriting a project's conftest
# would break every test it has.
TEST_NAME_PATTERNS: tuple = (
    "test_*.py", "*_test.py", "*_test.go", "*_spec.rb",
    "*.test.js", "*.test.jsx", "*.test.ts", "*.test.tsx",
    "*.spec.js", "*.spec.jsx", "*.spec.ts", "*.spec.tsx",
    "*Test.java", "*Tests.java",
)

REFUSED_EXIT = 2


def _refuse(message: str) -> None:
    """Abort loudly. There is no 'best effort' when writing into someone's repo."""
    sys.stderr.write(f"escrita recusada: {message}\n")
    sys.exit(REFUSED_EXIT)


def looks_like_test(path: Path) -> bool:
    """True only for a filename that is unmistakably a test file."""
    return any(path.match(pattern) for pattern in TEST_NAME_PATTERNS)


def resolve_target(root: Path, relpath: str, test_root: str) -> Path:
    """Resolve the target, refusing anything outside the project's test tree."""
    candidate = Path(relpath)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise WorkspaceError(f"caminho absoluto ou com '..': {relpath}")
    target = (root / candidate).resolve()
    tests_dir = (root / test_root).resolve()
    if not (target == tests_dir or tests_dir in target.parents):
        raise WorkspaceError(f"{relpath} está fora da árvore de testes ({test_root})")
    if root not in target.parents:
        raise WorkspaceError(f"{relpath} escapa da raiz do projeto")
    if not looks_like_test(target):
        raise WorkspaceError(
            f"{target.name} não tem nome de arquivo de teste. "
            "Só escrevemos testes — nunca código-fonte, nunca conftest/helper."
        )
    return target


def check_overwrite(target: Path) -> None:
    """Refuse to overwrite anything this skill did not write."""
    if not target.exists():
        return
    first = target.read_text(encoding="utf-8", errors="replace").lstrip().split("\n", 1)[0]
    if not first.startswith(SENTINEL):
        raise WorkspaceError(
            f"{target.name} já existe e não foi gerado por nós. "
            "Um teste escrito por uma pessoa nunca é sobrescrito."
        )


def require_workspace(root: Path) -> str:
    """Refuse to write outside a branch we created."""
    branch = current_branch(root)
    if not is_ours(branch):
        raise WorkspaceError(
            f"estamos em '{branch}'. Geração de teste exige --write (a F2.5 cria a branch)."
        )
    return branch


def header(timestamp: str, hotspot: Optional[str], oracle: str = "implementation") -> str:
    """The sentinel block. It tells the reviewer what this is and why it exists."""
    alvo = f" — alvo: {hotspot}" if hotspot else ""
    return (
        f"{SENTINEL} em {timestamp}{alvo}\n"
        f"# oracle: {oracle}\n"
        "# Proposta de teste, não um patch. Leia antes de aceitar.\n"
        "# Cobre um caminho que a suíte existente nunca executou (ver hotspots.json).\n"
    )


def write(root: Path, relpath: str, test_root: str, body: str,
          timestamp: str, hotspot: Optional[str] = None,
          oracle: str = "implementation") -> Path:
    """Write one generated test, under every guard. Returns the path written."""
    require_workspace(root)
    target = resolve_target(root, relpath, test_root)
    check_overwrite(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(header(timestamp, hotspot, oracle) + body, encoding="utf-8")
    return target


def _flag(argv: list[str], name: str) -> Optional[str]:
    prefix = f"--{name}="
    return next((a[len(prefix):] for a in argv if a.startswith(prefix)), None)


def main() -> None:
    """Entry point: write one generated test into the project's test tree."""
    if len(sys.argv) < 2:
        sys.stderr.write(
            "usage: write_generated_test.py <project_root> --path=<rel> --test-root=<rel> "
            "--content-file=<scratch> --timestamp=<ts> [--hotspot=<fn>] "
            "[--oracle=implementation|rule:<id>]\n"
        )
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    argv = sys.argv[2:]
    relpath, test_root = _flag(argv, "path"), _flag(argv, "test-root")
    content_file, timestamp = _flag(argv, "content-file"), _flag(argv, "timestamp")
    if not all((relpath, test_root, content_file, timestamp)):
        sys.stderr.write("error: --path, --test-root, --content-file e --timestamp são obrigatórios\n")
        sys.exit(1)
    oracle = _flag(argv, "oracle") or "implementation"
    if not valid_oracle(oracle):
        sys.stderr.write(f"error: --oracle must be 'implementation' or 'rule:<id>': {oracle!r}\n")
        sys.exit(1)
    try:
        body = Path(content_file).read_text(encoding="utf-8")
    except OSError as exc:
        sys.stderr.write(f"error: cannot read {content_file}: {exc}\n")
        sys.exit(1)
    try:
        written = write(root, relpath, test_root, body, timestamp, _flag(argv, "hotspot"), oracle)
    except WorkspaceError as exc:
        _refuse(str(exc))
    import json
    sys.stdout.write(json.dumps(
        {"path": written.relative_to(root).as_posix(), "oracle": oracle},
        ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()

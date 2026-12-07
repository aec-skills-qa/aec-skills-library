#!/usr/bin/env python3
"""write_evidence.py: os artefatos da F3.8/F3.9 têm que ser graváveis de verdade.

Sem framework: `python3 tests/test_write_evidence.py`.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import write_evidence as we  # noqa: E402

F38_F39_ARTIFACTS = ("dependency_audit.json", "logic_context.json",
                     "rules_catalog.json", "logic_validation.json")


def _evidence_dir() -> Path:
    base = Path(tempfile.mkdtemp(prefix="wbqa_wev_"))
    evidence = base / "evidence" / "20260916-000000"
    evidence.mkdir(parents=True)
    return evidence


def _content_file(text: str) -> Path:
    path = Path(tempfile.mkdtemp(prefix="wbqa_wev_src_")) / "content.json"
    path.write_text(text, encoding="utf-8")
    return path


def test_f38_f39_artifacts_gravaveis_via_cli():
    """Drives the real CLI process, not just the ALLOWED_EXACT constant."""
    evidence = _evidence_dir()
    src = _content_file("{}")
    for relpath in F38_F39_ARTIFACTS:
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "write_evidence.py"), str(evidence), relpath,
             "--content-file", str(src)],
            capture_output=True, text=True)
        assert result.returncode == 0, f"{relpath}: {result.stderr}"
        assert (evidence / relpath).is_file(), relpath


def test_f38_f39_artifacts_permitidos_pela_funcao():
    for relpath in F38_F39_ARTIFACTS:
        assert we._is_allowed(relpath), relpath


if __name__ == "__main__":
    for nome, t in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        t()
        print(f"  ok  {nome}")
    print("\nok")

#!/usr/bin/env python3
"""Self-check: `_safe_runner` acha o binário local em node_modules/.bin.

Sem framework: `python3 tests/test_safe_runner_local_bin.py`. Exit 0 = tudo passa.

Num frontend real, `detect_stack` reportou o eslint local, mas `shutil.which` não o
achou fora do PATH, e o lint aprovado saiu 127.
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _safe_runner as runner  # noqa: E402

NAME = "wbqafakelint"
# Fake tool name, so the tests never pick up a real eslint from PATH; allowlisted here only.
runner.LOCAL_NODE_TOOLS = runner.LOCAL_NODE_TOOLS | {NAME}


def _project_with_local_bin() -> Path:
    root = Path(tempfile.mkdtemp(prefix="wbqa_bin_"))
    bin_dir = root / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    if os.name == "nt":
        (bin_dir / f"{NAME}.cmd").write_text("@echo off\r\nexit /b 0\r\n", encoding="utf-8")
    else:
        script = bin_dir / NAME
        script.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        script.chmod(0o755)
    return root


def test_resolve_acha_o_binario_local():
    root = _project_with_local_bin()
    resolved = runner.resolve_executable(NAME, root)
    assert resolved and Path(resolved).parent == root / "node_modules" / ".bin", resolved


def test_sem_cwd_nao_procura_binario_local():
    assert runner.resolve_executable(NAME) is None


def test_binario_ausente_continua_127():
    root = Path(tempfile.mkdtemp(prefix="wbqa_bin_"))
    assert runner.resolve_executable(NAME, root) is None
    assert runner.run_argv([NAME], root).returncode == runner.NOT_FOUND_EXIT_CODE


def test_run_argv_executa_o_binario_local():
    root = _project_with_local_bin()
    assert runner.run_argv([NAME], root, timeout=30).returncode == 0



def test_ferramenta_de_sistema_nao_vem_do_node_modules():
    root = _project_with_local_bin()
    bin_dir = root / "node_modules" / ".bin"
    for name in ("git", "wbqa-planted"):
        planted = bin_dir / (name + (".cmd" if os.name == "nt" else ""))
        planted.write_text("x", encoding="utf-8")
        planted.chmod(0o755)
    original = runner.shutil.which
    runner.shutil.which = lambda n, path=None: original(n, path=path) if path else None  # PATH vazio
    try:
        assert runner.resolve_executable("git", root) is None
        assert runner.resolve_executable("wbqa-planted", root) is None
    finally:
        runner.shutil.which = original


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for name, func in tests:
        func()
        print(f"ok  {name}")
    print(f"{len(tests)} testes passaram")

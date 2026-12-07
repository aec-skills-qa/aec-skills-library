#!/usr/bin/env python3
"""Self-check da detecção de stack. Sem framework: python3 tests/test_detect_stack.py."""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import detect_stack  # noqa: E402
import _stack_detection_tables as tables  # noqa: E402
import _coverage_parsers as coverage_parsers  # noqa: E402


def _tree(files: list[str]) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="wbqa_stack_"))
    for rel in files:
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
    return tmp


def test_dotnet_detectado_por_csproj_aninhado():
    root = _tree(["src/App/App.csproj", "src/App/packages.config"])
    report = detect_stack.build_report(root)
    assert "dotnet" in report["detected_stacks"]
    assert report["unknown"] is False


def test_python_ainda_detectado():
    root = _tree(["requirements.txt"])
    assert "python" in detect_stack.build_report(root)["detected_stacks"]


def test_repo_vazio_e_unknown():
    root = _tree(["README.md"])
    report = detect_stack.build_report(root)
    assert report["detected_stacks"] == []
    assert report["unknown"] is True


def test_toda_stack_tem_entrada_nas_tabelas_derivadas():
    # Invariante: toda chave de STACK_INDICATORS precisa de runner/linter/
    # coverage/sast, senão a stack é detectada mas o report sai mudo para ela.
    for stack in tables.STACK_INDICATORS:
        assert stack in tables.STACK_RUNNERS, f"{stack} sem runner"
        assert stack in tables.STACK_LINTERS, f"{stack} sem linter"
        assert stack in tables.STACK_COVERAGE_FILES, f"{stack} sem coverage"
        assert stack in tables.STACK_SAST_TOOLS, f"{stack} sem sast"


def test_toda_stack_com_coverage_files_tem_discovery_real():
    # Invariante irmã da de cima: STACK_COVERAGE_FILES (tabela de detecção) e
    # _coverage_parsers.COVERAGE_FILES (tabela de descoberta usada de verdade por
    # normalize_coverage._find_report) são duas tabelas separadas que precisam
    # concordar — senão uma stack tem parser mapeado mas o discovery nunca acha
    # o relatório (foi exatamente o que aconteceu com "dotnet").
    for stack in tables.STACK_COVERAGE_FILES:
        assert stack in coverage_parsers.COVERAGE_FILES, \
            f"{stack} sem entrada em _coverage_parsers.COVERAGE_FILES"


if __name__ == "__main__":
    for nome, t in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        t()
        print(f"  ok  {nome}")
    print("\nok")

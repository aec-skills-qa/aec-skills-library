#!/usr/bin/env python3
"""Self-check do walk compartilhado. Sem framework: python3 tests/test_project_walk.py."""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import _project_walk as walk  # noqa: E402


def _tree(files: list[str]) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="wbqa_walk_"))
    for rel in files:
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
    return tmp


def test_exact_name_na_raiz():
    root = _tree(["packages.config"])
    assert walk.any_match(root, ["packages.config"]) is True


def test_glob_em_subpasta():
    root = _tree(["src/App/App.csproj"])
    assert walk.any_match(root, ["*.csproj"]) is True


def test_ignora_skip_dirs():
    root = _tree(["bin/Debug/Ghost.csproj", "obj/x.csproj"])
    assert walk.any_match(root, ["*.csproj"]) is False


def test_sem_match_retorna_false():
    root = _tree(["README.md"])
    assert walk.any_match(root, ["*.csproj", "packages.config"]) is False


def test_indicador_na_raiz_mesmo_com_segmento_skip_no_caminho_absoluto():
    # Um projeto cujo próprio caminho absoluto contém um segmento SKIP_DIRS (ex.:
    # checkout dentro de C:\...\bin\App) não pode ter TODOS os indicadores
    # rejeitados — SKIP_DIRS deve pular subpastas do projeto, não ancestrais dele.
    base = Path(tempfile.mkdtemp(prefix="wbqa_walk_"))
    root = base / "bin" / "App"
    root.mkdir(parents=True)
    (root / "App.csproj").write_text("x", encoding="utf-8")
    assert walk.any_match(root, ["*.csproj"]) is True


if __name__ == "__main__":
    for nome, t in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        t()
        print(f"  ok  {nome}")
    print("\nok")

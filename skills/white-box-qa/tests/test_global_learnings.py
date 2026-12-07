#!/usr/bin/env python3
"""Self-check for o store global de aprendizados (~/.wbqa/learnings.jsonl).

Sem framework: `python3 tests/test_global_learnings.py`. Exit 0 = tudo passa.

SEGURANÇA: os testes nunca tocam o ~/.wbqa real — injetam um home descartável.
O store global é por-máquina; acumula aprendizados entre projetos para o :improve.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import persist_self_eval as pe  # noqa: E402

_ASSESS = {"score": 55, "dimensions": [],
           "learnings": [{"dimensao": "cobertura", "lacuna": "50%", "sugestao": "x"}]}


def _sandbox() -> tuple:
    base = Path(tempfile.mkdtemp(prefix="wbqa_g_"))
    evidence, project, home = base / "e", base / "p", base / "home"
    for d in (evidence, project, home):
        d.mkdir()
    return evidence, project, home


def test_persist_grava_no_store_global_injetado():
    evidence, project, home = _sandbox()
    pe.persist(_ASSESS, evidence, project, "2026-07-20T10:00:00Z", home=home)
    rows = pe._global_learnings(home=home)
    assert len(rows) == 1 and rows[0]["dimensao"] == "cobertura"
    assert rows[0]["project"] == project.name, "cada linha marca o projeto de origem"


def test_store_global_acumula_entre_runs():
    evidence, project, home = _sandbox()
    pe.persist(_ASSESS, evidence, project, "2026-07-20T10:00:00Z", home=home)
    pe.persist(_ASSESS, evidence, project, "2026-07-20T11:00:00Z", home=home)
    assert len(pe._global_learnings(home=home)) == 2, "acumula, não sobrescreve"


def test_global_ausente_e_lista_vazia():
    _e, _p, home = _sandbox()
    assert pe._global_learnings(home=home) == []


def test_global_corrompido_degrada_para_vazio():
    _e, _p, home = _sandbox()
    (home / ".wbqa").mkdir()
    (home / ".wbqa" / "learnings.jsonl").write_text("{ nao\n} json", encoding="utf-8")
    assert pe._global_learnings(home=home) == [], "linhas quebradas são puladas, nunca crasha"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

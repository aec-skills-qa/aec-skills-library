#!/usr/bin/env python3
"""Self-check for a persistência da auto-avaliação (F7).

Sem framework: `python3 tests/test_persist_self_eval.py`. Exit 0 = tudo passa.

O scorecard vai pro evidence-dir; o histórico acumula em .wbqa/self_eval.json no
repo-alvo (é o que a próxima run vai ler no F0). Leitura resiliente: histórico
ausente/corrompido degrada para vazio, nunca crasha.
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import persist_self_eval as pe  # noqa: E402

_ASSESSMENT = {"score": 78, "dimensions": [], "learnings": [{"dimensao": "cobertura"}]}


def _dirs() -> tuple:
    base = Path(tempfile.mkdtemp(prefix="wbqa_f7_"))
    evidence = base / "evidence"
    project = base / "project"
    evidence.mkdir()
    project.mkdir()
    return evidence, project


def test_scorecard_e_escrito_no_evidence_dir():
    evidence, project = _dirs()
    # home=project: o append global vai pro descartável, nunca ao ~/.wbqa real.
    pe.persist(_ASSESSMENT, evidence, project, "2026-07-20T10:00:00Z", home=project)
    card = evidence / "self_eval" / "scorecard.json"
    assert card.is_file() and json.loads(card.read_text(encoding="utf-8"))["score"] == 78


def test_historico_acumula_no_repo_alvo():
    evidence, project = _dirs()
    pe.persist(_ASSESSMENT, evidence, project, "2026-07-20T10:00:00Z", home=project)
    pe.persist({**_ASSESSMENT, "score": 91}, evidence, project, "2026-07-20T11:00:00Z", home=project)
    hist = pe._history(project)
    assert [h["score"] for h in hist] == [78, 91], "cada run soma uma linha ao histórico"


def test_historico_ausente_e_lista_vazia():
    _evidence, project = _dirs()
    assert pe._history(project) == []


def test_historico_corrompido_degrada_para_vazio():
    _evidence, project = _dirs()
    (project / ".wbqa").mkdir()
    (project / ".wbqa" / "self_eval.json").write_text("{ nao e json", encoding="utf-8")
    assert pe._history(project) == [], "corrompido nunca crasha; degrada para vazio"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

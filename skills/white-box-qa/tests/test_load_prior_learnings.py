#!/usr/bin/env python3
"""Self-check for o que o F0 lê das runs anteriores (fecha o loop de melhoria).

Sem framework: `python3 tests/test_load_prior_learnings.py`. Exit 0 = tudo passa.

home injetável — nunca toca o ~/.wbqa real. Um blind-spot é uma dimensão que
recorre em ≥3 entradas globais: é o sinal do que o wbqa erra repetidamente.
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import load_prior_learnings as lpl  # noqa: E402
import persist_self_eval as pe  # noqa: E402


def _sandbox() -> tuple:
    base = Path(tempfile.mkdtemp(prefix="wbqa_l_"))
    evidence, project, home = base / "e", base / "p", base / "home"
    for d in (evidence, project, home):
        d.mkdir()
    return evidence, project, home


def _run(evidence, project, home, ts, dim):
    assess = {"score": 50, "dimensions": [],
              "learnings": [{"dimensao": dim, "lacuna": "x", "sugestao": "y"}]}
    pe.persist(assess, evidence, project, ts, home=home)


def test_historico_do_projeto_volta():
    evidence, project, home = _sandbox()
    _run(evidence, project, home, "2026-07-20T10:00:00Z", "cobertura")
    resultado = lpl.load(project, home=home)
    assert len(resultado["project_history"]) == 1


def test_dimensao_recorrente_vira_blind_spot():
    evidence, project, home = _sandbox()
    for i in range(3):
        _run(evidence, project, home, f"2026-07-20T1{i}:00:00Z", "cobertura")
    blind = lpl.load(project, home=home)["blind_spots"]
    assert any(b["dimensao"] == "cobertura" and b["count"] >= 3 for b in blind)


def test_dimensao_rara_nao_e_blind_spot():
    evidence, project, home = _sandbox()
    _run(evidence, project, home, "2026-07-20T10:00:00Z", "cobertura")
    assert lpl.load(project, home=home)["blind_spots"] == [], "1 ocorrência não é padrão"


def test_stores_ausentes_degradam_para_vazio():
    _e, project, home = _sandbox()
    resultado = lpl.load(project, home=home)
    assert resultado == {"project_history": [], "blind_spots": []}


def _evidence_com_metadata() -> Path:
    """Um evidence/<ts>/ de mentira com o metadata.json que a F0 acabou de criar."""
    evidence = Path(tempfile.mkdtemp(prefix="wbqa_meta_")) / "evidence" / "20260721-080923"
    evidence.mkdir(parents=True)
    (evidence / "metadata.json").write_text(json.dumps({"stack": "nodejs"}), encoding="utf-8")
    return evidence


def test_record_carimba_o_sinal_no_metadata():
    # Sem isso o bundle não prova para si mesmo que a F0 consumiu o loop — foi
    # exatamente o que faltou na run 20260721-080923.
    evidence = _evidence_com_metadata()
    prior = {"project_history": [{"ts": "t1", "score": 82}],
             "blind_spots": [{"dimensao": "cobertura", "count": 3}]}
    assert lpl.record(evidence, prior) is True
    gravado = json.loads((evidence / "metadata.json").read_text(encoding="utf-8"))
    assert gravado["prior_learnings"]["runs_before"] == 1
    assert gravado["prior_learnings"]["last_score"] == 82
    assert gravado["prior_learnings"]["blind_spots"][0]["dimensao"] == "cobertura"
    assert gravado["stack"] == "nodejs", "carimbar não pode perder o metadata existente"


def test_record_com_stores_vazios_nao_quebra():
    evidence = _evidence_com_metadata()
    assert lpl.record(evidence, {"project_history": [], "blind_spots": []}) is True
    gravado = json.loads((evidence / "metadata.json").read_text(encoding="utf-8"))
    assert gravado["prior_learnings"] == {"runs_before": 0, "last_score": None,
                                          "blind_spots": []}


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

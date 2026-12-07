#!/usr/bin/env python3
"""Self-check do gate de evidência literal no caminho de escrita.

Sem framework: `python3 tests/test_write_findings_evidence_gate.py`. Exit 0 = tudo passa.

O `verify_evidence_literal.py` já detectava evidência fabricada, mas vivia num
script avulso: nas runs 20260721-173653 e 20260721-135111 o ledger declarou que
ele rodou e 7/11 e 6/9 achados fabricados foram gravados assim mesmo. Aqui a
verificação é parte do write, como schema e proveniência já eram.
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import write_findings as wf  # noqa: E402


def _sandbox(source_line: str = "const TOKEN = 'real';") -> tuple:
    """Um evidence/<ts>/ com metadata apontando para um projeto-alvo real."""
    base = Path(tempfile.mkdtemp(prefix="wbqa_ev_"))
    project = base / "projeto"
    project.mkdir()
    (project / "app.js").write_text(source_line + "\n", encoding="utf-8")
    evidence = base / "evidence" / "20260721-080923"
    evidence.mkdir(parents=True)
    (evidence / "metadata.json").write_text(
        json.dumps({"project_path": str(project)}), encoding="utf-8")
    return evidence, project


def _finding(**overrides) -> dict:
    base = {"id": "F-001", "file": "app.js", "line": 1,
            "evidence": "const TOKEN = 'real';"}
    base.update(overrides)
    return base


def test_evidencia_real_nao_gera_violacao():
    evidence, _ = _sandbox()
    assert wf._evidence_violations([_finding()], evidence) == []


def test_evidencia_fabricada_gera_violacao():
    # O caso do front_adm WBQA-007: o literal citado não existe no repo.
    evidence, _ = _sandbox()
    violacoes = wf._evidence_violations([_finding(evidence="DISABLE_ESLINT_PLUGIN=true")], evidence)
    assert len(violacoes) == 1
    assert violacoes[0]["finding_id"] == "F-001"
    assert violacoes[0]["field"] == "evidence"


def test_arquivo_inexistente_gera_violacao():
    # O caso do Polux: file aponta para evidence/<ts>/exec_log.jsonl.
    evidence, _ = _sandbox()
    violacoes = wf._evidence_violations([_finding(file="evidence/20260721-135111/exec_log.jsonl")], evidence)
    assert len(violacoes) == 1


def test_sem_metadata_o_gate_nao_trava_a_escrita():
    # Degradar, não quebrar: sem project_path não há como verificar, e uma run
    # legítima não pode ficar sem findings.json por causa disso.
    base = Path(tempfile.mkdtemp(prefix="wbqa_ev2_"))
    evidence = base / "evidence" / "20260721-080923"
    evidence.mkdir(parents=True)
    assert wf._evidence_violations([_finding()], evidence) == []


def test_metadata_presente_sem_project_path_falha_fechado():
    # metadata.json existe mas sem project_path: bundle corrompido/adulterado,
    # não a ausência esperada de uma run legítima — o gate não pode pular.
    base = Path(tempfile.mkdtemp(prefix="wbqa_ev3_"))
    evidence = base / "evidence" / "20260721-080923"
    evidence.mkdir(parents=True)
    (evidence / "metadata.json").write_text(
        json.dumps({"stack": "nodejs"}), encoding="utf-8")
    violacoes = wf._evidence_violations([_finding()], evidence)
    assert len(violacoes) == 1
    assert violacoes[0]["field"] == "evidence"


def test_metadata_corrompido_falha_fechado():
    base = Path(tempfile.mkdtemp(prefix="wbqa_ev4_"))
    evidence = base / "evidence" / "20260721-080923"
    evidence.mkdir(parents=True)
    (evidence / "metadata.json").write_text("{ nao eh json", encoding="utf-8")
    violacoes = wf._evidence_violations([_finding()], evidence)
    assert len(violacoes) == 1
    assert violacoes[0]["field"] == "evidence"


def test_project_root_lido_do_metadata():
    evidence, project = _sandbox()
    assert wf._project_root(evidence) == project


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

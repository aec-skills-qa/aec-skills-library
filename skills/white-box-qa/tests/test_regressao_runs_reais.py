#!/usr/bin/env python3
"""Regressão contra as 4 execuções reais de 21–22/07/2026.

Sem framework: `python3 tests/test_regressao_runs_reais.py`. Exit 0 = tudo passa.

Cada caso aqui é um achado ou uma linha de ledger que a skill deixou passar numa
execução de verdade e que hoje tem que ser barrado. Se um destes voltar a passar,
a classe de falha correspondente voltou.
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import append_exec_log as ael  # noqa: E402
import validate_gate_metadata as gate  # noqa: E402
import validate_report_schema as schema  # noqa: E402
import write_findings as wf  # noqa: E402

FIXTURES = json.loads(
    (Path(__file__).resolve().parent / "fixtures" / "regressao_runs.json")
    .read_text(encoding="utf-8"))


def test_polux_file_apontando_para_o_evidence_dir_e_barrado():
    achado = FIXTURES["polux_file_no_evidence_dir"]
    campos = [v["field"] for v in schema.finding_violations(achado)]
    assert "file" in campos, "5 achados do Polux apontavam para o próprio exec_log"


def test_front_cand_refutado_aberto_e_barrado():
    achado = FIXTURES["front_cand_refutado_aberto"]
    campos = [v["field"] for v in schema.finding_violations(achado)]
    assert "status" in campos, "achado refutado medium foi entregue como aberto"


def test_front_adm_evidencia_fabricada_e_barrada():
    achado = FIXTURES["front_adm_evidencia_fabricada"]
    base = Path(tempfile.mkdtemp(prefix="wbqa_reg_"))
    projeto = base / "projeto"
    projeto.mkdir()
    # O package.json real: mais de 79 linhas (o achado cita a linha 79), com o
    # build real presente e SEM a flag que o achado citou — para que a falha
    # venha do literal ausente, não de um bounds-check de linha curta.
    linhas = ['{', '  "name": "jobsaec-front-adm",', '  "scripts": {']
    linhas += [f'    "s{i}": "echo {i}",' for i in range(80)]
    linhas += ['    "build": "react-app-rewired build"', '  }', '}']
    (projeto / "package.json").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    evidence = base / "evidence" / "20260721-173653"
    evidence.mkdir(parents=True)
    (evidence / "metadata.json").write_text(
        json.dumps({"project_path": str(projeto)}), encoding="utf-8")
    violacoes = wf._evidence_violations([achado], evidence)
    assert violacoes, "o literal citado não existe no package.json real"
    assert "não está na linha" in violacoes[0]["reason"], \
        f"deve falhar por literal ausente na linha, não por range: {violacoes[0]['reason']}"


def test_polux_gate_sem_campos_de_calibragem_e_barrado():
    violacoes = gate.gate_violations(FIXTURES["polux_gate_sem_calibragem"])
    assert len(violacoes) == 3, "gate saiu APPROVED com os três campos vazios"


def test_polux_auditor_sem_prova_e_barrado():
    base = Path(tempfile.mkdtemp(prefix="wbqa_reg2_"))
    evidence = base / "evidence" / "20260721-135111"
    evidence.mkdir(parents=True)
    erro = ael._proof_error(FIXTURES["polux_auditor_sem_prova"], evidence)
    assert erro is not None, "security-auditor constava executado sem artefato"
    assert "artifact" in erro, \
        f"deve falhar por artefato ausente, não por duração: {erro}"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

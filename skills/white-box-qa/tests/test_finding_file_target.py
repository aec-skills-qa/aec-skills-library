#!/usr/bin/env python3
"""Self-check da regra: achado aponta para o alvo, nunca para a própria avaliação.

Sem framework: `python3 tests/test_finding_file_target.py`. Exit 0 = tudo passa.

Na run 20260721-135111, 5 dos 9 achados tinham `file` apontando para
`evidence/20260721-135111/exec_log.jsonl` ou `coverage.json` — o log da própria
avaliação. O dev abre o caminho citado e não encontra código nenhum.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import validate_report_schema as schema  # noqa: E402


def test_file_no_projeto_alvo_passa():
    assert schema._check_file_target({"file": "src/app.js"}, "F-001") == []


def test_file_dentro_do_evidence_dir_e_violacao():
    achado = {"file": "evidence/20260721-135111/exec_log.jsonl"}
    violacoes = schema._check_file_target(achado, "F-001")
    assert len(violacoes) == 1 and violacoes[0]["field"] == "file"


def test_file_em_evidence_com_sufixo_no_nome_tambem_e_violacao():
    # As runs usam evidence_<projeto>/ além de evidence/.
    achado = {"file": "evidence_jobsaec_front_adm/20260721-173653/coverage.json"}
    assert len(schema._check_file_target(achado, "F-001")) == 1


def test_diretorio_do_projeto_chamado_evidences_nao_e_violacao():
    # `evidences/` no plural é diretório do alvo, não o nosso.
    assert schema._check_file_target({"file": "src/evidences/loader.js"}, "F-001") == []


def test_file_ausente_nao_e_tratado_aqui():
    # Campo obrigatório ausente já é pego por REQUIRED_FIELDS.
    assert schema._check_file_target({}, "F-001") == []


def test_regra_esta_ligada_no_validate():
    achado = {"id": "F-001", "file": "evidence/20260721-135111/exec_log.jsonl"}
    campos = [v["field"] for v in schema.finding_violations(achado)]
    assert "file" in campos


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

#!/usr/bin/env python3
"""Self-check for complexity parsing and risk ranking (PR-3).

Sem framework: `python3 tests/test_rank_risk.py`. Exit 0 = tudo passa.

O ranking existe porque nenhum dos dois números diz nada sozinho. Uma função com
CCN 40 totalmente coberta está ok. Uma com 0% de cobertura e CCN 1 é um getter. A
que machuca é **complexa e sem teste** — e é essa que tem que subir no topo.

O erro que estes testes caçam é o silencioso: se os caminhos de `coverage.json` e
do `lizard` não casarem, o join não falha — ele só devolve **zero hotspots**, e o
relatório diz "nenhum risco encontrado".
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import parse_complexity  # noqa: E402
import rank_risk  # noqa: E402

# Saída real do `lizard --csv`, sem header — formato conferido na ferramenta.
LIZARD_CSV = (
    '6,3,21,1,6,"validar@10-30@src/auth.py","src/auth.py","validar","validar( t )",10,30\n'
    '4,1,9,0,4,"get_nome@40-44@src/auth.py","src/auth.py","get_nome","get_nome( )",40,44\n'
)


def _coverage(**overrides) -> dict:
    base = {
        "coverage_pct": 60.0,
        "files": [{
            "path": "src/auth.py",
            "lines_covered": 3, "lines_total": 5, "lines_pct": 60.0,
            "missed_lines": [12, 13, 25],
            "branches_covered": 1, "branches_total": 2, "branches_pct": 50.0,
            "partial_branch_lines": [20],
        }],
    }
    base.update(overrides)
    return base


def test_lizard_csv_e_lido_nas_colunas_certas():
    functions = parse_complexity.parse_csv(LIZARD_CSV)

    assert len(functions) == 2
    validar = functions[0]
    assert validar["function"] == "validar" and validar["file"] == "src/auth.py"
    assert validar["ccn"] == 3, "CCN é a coluna 1 — se lizard mudar a ordem, o risco inverte"
    assert validar["nloc"] == 6
    assert (validar["start_line"], validar["end_line"]) == (10, 30)


def test_linha_malformada_e_descartada_sem_derrubar_o_parse():
    functions = parse_complexity.parse_csv("lixo,nao,csv\n" + LIZARD_CSV)
    assert len(functions) == 2, "uma linha podre não pode custar o relatório inteiro"


def test_funcao_complexa_e_sem_teste_sobe_acima_da_simples():
    complexity = {"functions": parse_complexity.parse_csv(LIZARD_CSV)}
    result = rank_risk.build_hotspots(_coverage(), complexity)

    topo = result["hotspots"][0]
    assert topo["function"] == "validar", "CCN 3 com 3 linhas descobertas > getter CCN 1 coberto"
    assert topo["risk"] > result["hotspots"][1]["risk"]


def test_risco_e_complexidade_vezes_o_que_nao_foi_executado():
    complexity = {"functions": parse_complexity.parse_csv(LIZARD_CSV)}
    validar = rank_risk.build_hotspots(_coverage(), complexity)["hotspots"][0]

    # 3 linhas descobertas (12, 13, 25) dentro de [10,30], sobre nloc=6 → 0.5
    assert validar["uncovered_lines"] == [12, 13, 25]
    assert validar["uncovered_ratio"] == 0.5
    assert validar["risk"] == 1.5, "ccn(3) × 0.5"
    assert validar["basis"] == "line-detail"


def test_a_branch_parcial_dentro_da_funcao_e_o_alvo_do_teste_a_gerar():
    complexity = {"functions": parse_complexity.parse_csv(LIZARD_CSV)}
    validar = rank_risk.build_hotspots(_coverage(), complexity)["hotspots"][0]

    assert validar["uncovered_branch_lines"] == [20], \
        "é exatamente a linha para a qual a F3.6 vai derivar um caso de teste"


def test_getter_coberto_nao_e_hotspot():
    complexity = {"functions": parse_complexity.parse_csv(LIZARD_CSV)}
    getter = rank_risk.build_hotspots(_coverage(), complexity)["hotspots"][1]

    assert getter["function"] == "get_nome"
    assert getter["uncovered_lines"] == [], "linhas 40-44 não têm nenhuma missed"
    assert getter["risk"] == 0.0, "complexo? não. sem teste? não. risco zero."


def test_sem_detalhe_por_linha_cai_para_o_percentual_do_arquivo_e_admite():
    # Istanbul json-summary: sabe o % do arquivo, não sabe a linha.
    coverage = _coverage(files=[{
        "path": "src/auth.py", "lines_covered": 6, "lines_total": 10, "lines_pct": 60.0,
        "missed_lines": None, "branches_covered": None, "branches_total": None,
        "partial_branch_lines": None,
    }])
    complexity = {"functions": parse_complexity.parse_csv(LIZARD_CSV)}
    validar = rank_risk.build_hotspots(coverage, complexity)["hotspots"][0]

    assert validar["basis"] == "file-pct", "o relatório tem que saber que este número é grosso"
    assert validar["uncovered_ratio"] == 0.4
    assert validar["uncovered_lines"] is None, "não invente a linha que o formato não deu"


def test_arquivo_ausente_da_cobertura_nao_e_ranqueado_como_zero_por_cento():
    # Istanbul só reporta arquivo que algum teste importou. Ausente pode ser 0%
    # (ninguém testou) OU exclusão por config. As duas coisas não são a mesma.
    complexity = {"functions": parse_complexity.parse_csv(LIZARD_CSV)}
    result = rank_risk.build_hotspots({"files": []}, complexity)

    assert result["hotspots"] == [], "não ranqueia o que não sabe"
    assert result["not_in_coverage_report"]["functions"] == 2
    assert result["not_in_coverage_report"]["files"] == ["src/auth.py"]
    assert result["limitation"] is not None, "e diz em voz alta que não conseguiu ranquear"


def test_caminho_do_windows_casa_com_o_da_cobertura():
    # lizard no Windows devolve src\auth.py; a cobertura devolve src/auth.py.
    # Sem normalizar, o join casa ZERO e o relatório diz "nenhum risco".
    csv_windows = '6,3,21,1,6,"v@10-30@src\\auth.py","src\\auth.py","v","v( )",10,30\n'
    complexity = {"functions": parse_complexity.parse_csv(csv_windows)}
    result = rank_risk.build_hotspots(_coverage(), complexity)

    assert len(result["hotspots"]) == 1, "a barra invertida não pode esconder o hotspot"
    assert result["hotspots"][0]["file"] == "src/auth.py"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

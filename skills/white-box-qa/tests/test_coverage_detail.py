#!/usr/bin/env python3
"""Self-check for the per-file coverage detail (PR-0).

Sem framework: `python3 tests/test_coverage_detail.py`. Exit 0 = tudo passa.

O que estas fixtures protegem: antes do PR-0 a skill só sabia dizer "o projeto
está 60% coberto". Não sabia dizer *qual linha* nem *qual branch* ficou de fora —
e sem isso não existe geração de teste dirigida nem ranking de risco. Cada fixture
abaixo tem uma linha descoberta e uma branch parcial **conhecidas de antemão**; o
teste exige que o parser as encontre.

A segunda coisa que protegem é o contrato de nulos: `None` ("o formato não diz")
nunca pode virar `[]`/`0` ("está tudo coberto"). Um hotspot que ranqueia como
coberto porque o relatório simplesmente não falou é pior que nenhum ranking.
"""

import json
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import _coverage_detail as detail  # noqa: E402
import _coverage_parsers as parsers  # noqa: E402


def _xml(text: str):
    """Parse via o mesmo alvo endurecido da produção — nunca o parser cru.

    Um relatório de cobertura é entrada externa: vem do runner do projeto avaliado.
    O teste usa exatamente o caminho que o fluxo usa, senão ele valida um parser
    que ninguém executa.
    """
    parser = ElementTree.XMLParser(target=parsers._NoEntityTarget())
    parser.feed(text)
    return parser.close()


def _by_path(entries: list[dict]) -> dict[str, dict]:
    return {e["path"]: e for e in entries}


# ── Cobertura ────────────────────────────────────────────────────────────────

COBERTURA = """<?xml version="1.0"?>
<coverage line-rate="0.6" branch-rate="0.5" lines-covered="3" lines-valid="5">
  <packages><package><classes>
    <class filename="src/auth.py" line-rate="0.6">
      <lines>
        <line number="10" hits="1"/>
        <line number="14" hits="0"/>
        <line number="20" hits="5" branch="true" condition-coverage="50% (1/2)"/>
        <line number="30" hits="2" branch="true" condition-coverage="100% (2/2)"/>
        <line number="41" hits="0"/>
      </lines>
    </class>
  </classes></package></packages>
</coverage>
"""


def test_cobertura_acha_as_linhas_descobertas():
    files = detail.from_cobertura(_xml(COBERTURA))
    auth = _by_path(files)["src/auth.py"]

    assert auth["missed_lines"] == [14, 41], f"esperava [14, 41], veio {auth['missed_lines']}"
    assert auth["lines_covered"] == 3 and auth["lines_total"] == 5
    assert auth["lines_pct"] == 60.0


def test_cobertura_acha_a_branch_parcial():
    auth = _by_path(detail.from_cobertura(_xml(COBERTURA)))["src/auth.py"]

    # A linha 20 tem 1 de 2 condições tomadas; a 30 tem as duas.
    assert auth["partial_branch_lines"] == [20], "a linha 20 é onde falta um caso de teste"
    assert auth["branches_covered"] == 3 and auth["branches_total"] == 4
    assert auth["branches_pct"] == 75.0


COBERTURA_JAVA_DOIS_CLASSES = """<?xml version="1.0"?>
<coverage line-rate="0.5">
  <packages><package><classes>
    <class filename="src/Auth.java"><lines><line number="1" hits="1"/></lines></class>
    <class filename="src/Auth.java"><lines><line number="9" hits="0"/></lines></class>
  </classes></package></packages>
</coverage>
"""


def test_cobertura_funde_classes_do_mesmo_arquivo():
    # Cobertura de Java emite um <class> por classe — várias no mesmo arquivo.
    # Sem fundir por filename, o segundo bloco sobrescreveria o primeiro.
    files = detail.from_cobertura(_xml(COBERTURA_JAVA_DOIS_CLASSES))

    assert len(files) == 1, "duas <class> do mesmo arquivo têm que virar UMA entrada"
    assert files[0]["lines_total"] == 2 and files[0]["missed_lines"] == [9]


# ── lcov ─────────────────────────────────────────────────────────────────────

LCOV = """TN:
SF:src/checkout.ts
DA:5,3
DA:12,0
BRDA:8,0,0,2
BRDA:8,0,1,-
LF:2
LH:1
end_of_record
SF:src/util.ts
DA:1,7
LF:1
LH:1
end_of_record
"""


def test_lcov_separa_por_arquivo_e_acha_o_branch_nao_tomado():
    files = _by_path(detail.from_lcov(LCOV))

    assert set(files) == {"src/checkout.ts", "src/util.ts"}
    checkout = files["src/checkout.ts"]
    assert checkout["missed_lines"] == [12]
    # BRDA com taken == "-" é branch que nunca foi avaliada.
    assert checkout["partial_branch_lines"] == [8]
    assert checkout["branches_covered"] == 1 and checkout["branches_total"] == 2


def test_lcov_arquivo_sem_branch_reporta_branch_desconhecida_nao_zero():
    util = _by_path(detail.from_lcov(LCOV))["src/util.ts"]

    assert util["branches_total"] is None, "sem BRDA no bloco, não sabemos — não é 'zero branches'"
    assert util["branches_pct"] is None
    assert util["missed_lines"] == [], "aqui SIM sabemos: todas as linhas cobertas"


# ── JaCoCo ───────────────────────────────────────────────────────────────────

JACOCO = """<?xml version="1.0"?>
<report>
  <package name="com/acme/pay">
    <sourcefile name="Charge.java">
      <line nr="7" mi="0" ci="4" mb="0" cb="0"/>
      <line nr="11" mi="3" ci="0" mb="0" cb="0"/>
      <line nr="19" mi="0" ci="6" mb="1" cb="1"/>
    </sourcefile>
  </package>
</report>
"""


def test_jacoco_usa_ci_para_linha_e_mb_cb_para_branch():
    files = detail.from_jacoco(_xml(JACOCO))
    charge = _by_path(files)["com/acme/pay/Charge.java"]

    assert charge["missed_lines"] == [11], "ci=0 é linha que nunca rodou"
    assert charge["partial_branch_lines"] == [19], "mb=1 é branch que faltou"
    assert charge["branches_covered"] == 1 and charge["branches_total"] == 2


# ── Istanbul json-summary ────────────────────────────────────────────────────

ISTANBUL = json.loads("""{
  "total": {"lines": {"total": 10, "covered": 6, "pct": 60}},
  "/repo/src/cart.ts": {
    "lines": {"total": 10, "covered": 6, "pct": 60},
    "branches": {"total": 4, "covered": 2, "pct": 50}
  }
}""")


def test_istanbul_da_o_percentual_por_arquivo_mas_admite_nao_saber_a_linha():
    files = detail.from_istanbul_summary(ISTANBUL)
    assert len(files) == 1, "'total' não é um arquivo"
    cart = files[0]

    assert cart["lines_pct"] == 60.0
    assert cart["branches_pct"] == 50.0
    # Este formato NÃO carrega detalhe por linha. Tem que dizer isso, não fingir.
    assert cart["missed_lines"] is None, \
        "None = 'o formato não diz'. [] diria 'está tudo coberto' — seria mentira."
    assert cart["partial_branch_lines"] is None


# ── O contrato de nulos, que é o que sustenta o resto ────────────────────────

def test_pct_nao_inventa_denominador():
    entry = detail.file_entry(path="x.py", lines_covered=0, lines_total=0)

    assert entry["lines_pct"] is None, "0/0 não é 0% — é desconhecido"
    assert entry["branches_pct"] is None


def test_path_e_normalizado_para_barra_unix():
    # Windows entrega src\auth.py; o resto do fluxo casa contra globs Unix.
    assert detail.file_entry(path=r"src\auth.py", lines_covered=1, lines_total=1)["path"] \
        == "src/auth.py"


def test_relatorio_com_doctype_e_recusado():
    # Um coverage.xml vem do runner do projeto AVALIADO — entrada externa.
    # Sem este guard, uma entidade externa lê /etc/passwd na máquina de quem roda
    # a avaliação, e billion-laughs derruba o processo.
    xxe = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE coverage [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        '<coverage line-rate="1.0"><packages/></coverage>'
    )
    try:
        _xml(xxe)
    except ValueError:
        return
    raise AssertionError("DOCTYPE tem que ser recusado — o guard XXE não está mordendo")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

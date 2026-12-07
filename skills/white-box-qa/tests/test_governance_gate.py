#!/usr/bin/env python3
"""Self-check for the per-profile governance gate (F6).

Sem framework: `python3 tests/test_governance_gate.py`. Exit 0 = tudo passa.

Regressão de um defeito visto numa execução real: a skill bloqueou **os dois** PDFs
por "governança obrigatória incompleta".

O gate rodava uma vez, para todos os perfis juntos, e recusava tudo se qualquer
campo faltasse. Na prática: um `sprint_release` em branco — campo que o **PO**
preenche — destruía também o PDF **técnico**, que não contém esse campo e que o
desenvolvedor precisa. Perder o entregável inteiro por causa do campo em branco de
outra pessoa não é uma propriedade de segurança; é um bug.

Agora cada perfil é avaliado contra os próprios requisitos. O que dá para construir,
é construído. O que não dá, diz por quê — e diz **como resolver**.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import build_pdf_report as build  # noqa: E402
from _report_governance import ALWAYS_REQUIRED, MANAGERIAL_REQUIRED, NA_ALLOWED  # noqa: E402


def _capa(**extras) -> dict:
    """Capa com os campos que TODO relatório exige, mais o que for passado."""
    base = {campo: "preenchido" for campo in ALWAYS_REQUIRED | NA_ALLOWED}
    base.update(extras)
    return base


def _capa_completa() -> dict:
    return _capa(**{campo: "preenchido" for campo in MANAGERIAL_REQUIRED})


def test_capa_completa_constroi_os_dois():
    buildable, blocked = build._gate_profiles(("technical", "managerial"), _capa_completa())

    assert buildable == ["technical", "managerial"]
    assert blocked == {}


def test_campo_do_PO_em_branco_NAO_derruba_o_pdf_do_dev():
    # O defeito visto em produção. `sprint_release`/`approvers`/`expected_decision`
    # são contexto de decisão do PO. O PDF técnico não os contém.
    buildable, blocked = build._gate_profiles(("technical", "managerial"), _capa())

    assert buildable == ["technical"], "o dev tem que receber o PDF dele"
    assert "managerial" in blocked, "o gerencial fica bloqueado, e isso é correto"
    assert set(blocked["managerial"]) == set(MANAGERIAL_REQUIRED)
    assert "technical" not in blocked


def test_sem_o_minimo_obrigatorio_nada_e_construido():
    # Sem responsável de QA e classificação não existe relatório entregável nenhum —
    # nem técnico. Este bloqueio é legítimo.
    buildable, blocked = build._gate_profiles(("technical", "managerial"), {})

    assert buildable == []
    assert set(blocked) == {"technical", "managerial"}


def test_a_mensagem_de_bloqueio_diz_COMO_desbloquear():
    # A mensagem antiga citava `set_governance.py` — um script que o leitor nunca
    # ouviu falar e não pode rodar. Mensagem de bloqueio que não ensina a
    # desbloquear é só um erro.
    _buildable, blocked = build._gate_profiles(("managerial",), _capa())
    mensagem = build._governance_help(blocked)

    assert "wbqa.config.json" in mensagem, "tem que dizer ONDE declarar"
    assert "governance" in mensagem, "e sob qual chave"
    assert "sprint_release" in mensagem, "e QUAIS campos faltam"
    assert "set_governance.py" not in mensagem, "não fale de script interno com o usuário"


def test_nao_aplicavel_e_uma_resposta_valida():
    # `target_environment` numa avaliação de biblioteca não tem resposta — mas
    # precisa ser respondido explicitamente, nunca ficar em branco no silêncio.
    capa = _capa_completa()
    capa["target_environment"] = "Não aplicável"

    buildable, blocked = build._gate_profiles(("technical", "managerial"), capa)
    assert blocked == {} and len(buildable) == 2


def test_campo_em_branco_nao_conta_como_respondido():
    capa = _capa_completa()
    capa["qa_responsible"] = "   "

    _buildable, blocked = build._gate_profiles(("technical",), capa)
    assert "qa_responsible" in blocked["technical"], "espaço em branco não é resposta"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

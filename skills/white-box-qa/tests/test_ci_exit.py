#!/usr/bin/env python3
"""Self-check for the CI exit-code contract (PR-8).

Sem framework: `python3 tests/test_ci_exit.py`. Exit 0 = tudo passa.

Contrato: `0` GO · `10` GO com ressalvas · `20` NO-GO · `2` erro interno.

O teste que sustenta o arquivo é `test_o_exit_code_NUNCA_diverge_do_veredito_do_pdf`.
O `ci_exit` **não recalcula** o veredito — importa o de `_report_model`, o mesmo que
os PDFs usam. Duas implementações da mesma regra não divergem no dia em que você
escreve a segunda; divergem seis meses depois, quando alguém mexe em
`residual_severity` num lado só. Aí o pipeline diz GO e o PDF entregue ao PO diz
NO-GO — sobre exatamente os mesmos achados.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import _report_model as modelo  # noqa: E402
import ci_exit  # noqa: E402


def _run_cli(payload) -> int:
    """Roda o ci_exit.py como o pipeline rodaria, devolvendo o exit code."""
    with tempfile.TemporaryDirectory(prefix="wbqa_ci_") as tmp:
        alvo = Path(tmp) / "findings.json"
        alvo.write_text(json.dumps(payload), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "ci_exit.py"), str(alvo)],
            capture_output=True, text=True,
        ).returncode


def test_go_quando_nao_ha_critical_nem_high():
    assert ci_exit.verdict_for([{"severity": "medium"}, {"severity": "low"}])[:2] == (0, "GO")


def test_ressalvas_quando_ha_high():
    code, label, _ = ci_exit.verdict_for([{"severity": "high"}, {"severity": "low"}])
    assert (code, label) == (10, "GO com ressalvas")


def test_no_go_quando_ha_critical():
    code, label, _ = ci_exit.verdict_for([{"severity": "critical"}, {"severity": "high"}])
    assert (code, label) == (20, "NO-GO"), "critical domina high"


def test_projeto_limpo_e_go():
    assert ci_exit.verdict_for([])[0] == 0


def test_severidade_residual_declarada_no_gate_vale_para_o_veredito():
    # Um critical mitigado por premissa arquitetural declarada na F2 não trava o
    # release. A severidade CRUA nunca é reescrita — só a efetiva conta aqui.
    code, label, _ = ci_exit.verdict_for([{"severity": "critical", "residual_severity": "low"}])
    assert (code, label) == (0, "GO")


def test_o_exit_code_NUNCA_diverge_do_veredito_do_pdf():
    casos = [
        ([], 0),
        ([{"severity": "info"}, {"severity": "low"}], 0),
        ([{"severity": "medium"}], 0),
        ([{"severity": "high"}], 10),
        ([{"severity": "high"}, {"severity": "medium"}], 10),
        ([{"severity": "critical"}], 20),
        ([{"severity": "critical"}, {"severity": "high"}], 20),
        ([{"severity": "critical", "residual_severity": "low"}], 0),
    ]
    for findings, esperado in casos:
        code, label, _ = ci_exit.verdict_for(findings)
        rotulo_do_pdf, _cor = modelo._verdict(modelo._verdict_counts(findings))

        assert code == esperado, f"{findings} → esperava exit {esperado}, veio {code}"
        assert label == rotulo_do_pdf, \
            f"o CI diz {label!r} e o PDF diz {rotulo_do_pdf!r} sobre os MESMOS achados"


def test_rotulo_desconhecido_falha_alto_em_vez_de_mascarar():
    # Se o _report_model passar a devolver um rótulo novo, o pipeline NÃO pode
    # traduzi-lo silenciosamente para 0 (GO). Falhar alto é o correto.
    original = ci_exit._verdict
    try:
        ci_exit._verdict = lambda counts: ("TALVEZ", "gray")
        try:
            ci_exit.verdict_for([{"severity": "critical"}])
        except KeyError as exc:
            assert "veredito desconhecido" in str(exc)
            return
        raise AssertionError("rótulo desconhecido virou GO silenciosamente")
    finally:
        ci_exit._verdict = original


# ── O contrato como o pipeline realmente o vê: o exit code do processo ───────

def test_o_processo_sai_com_o_codigo_certo():
    assert _run_cli({"findings": []}) == 0
    assert _run_cli({"findings": [{"severity": "high"}]}) == 10
    assert _run_cli({"findings": [{"severity": "critical"}]}) == 20


def test_findings_ilegivel_e_erro_e_NAO_um_go_silencioso():
    # O pior modo de falha possível: o arquivo está corrompido, o script devolve 0,
    # e o pipeline promove para produção achando que a avaliação passou.
    with tempfile.TemporaryDirectory(prefix="wbqa_ci_") as tmp:
        quebrado = Path(tmp) / "findings.json"
        quebrado.write_text("{ isso nao e json", encoding="utf-8")
        resultado = subprocess.run(
            [sys.executable, str(SCRIPTS / "ci_exit.py"), str(quebrado)],
            capture_output=True, text=True,
        )
        assert resultado.returncode == 2, "arquivo corrompido tem que ser erro, nunca GO"

    inexistente = subprocess.run(
        [sys.executable, str(SCRIPTS / "ci_exit.py"), "nao/existe.json"],
        capture_output=True, text=True,
    )
    assert inexistente.returncode == 2


def test_shape_invalido_e_erro():
    assert _run_cli({"findings": "nao e lista"}) == 2


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

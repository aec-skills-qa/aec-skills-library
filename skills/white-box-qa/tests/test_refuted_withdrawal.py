#!/usr/bin/env python3
"""Self-check: achado que a própria avaliação derrubou não sai como aberto.

Sem framework: `python3 tests/test_refuted_withdrawal.py`. Exit 0 = tudo passa.

`_check_refutation` já barrava um `refuted` que continuasse critical/high, mas só
olhava GATED_SEVERITIES. Na run 20260721-104409 o WBQA-005 era medium + refuted e
foi entregue como aberto — o SARIF exclui, o findings.json e o handoff não.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import validate_report_schema as schema  # noqa: E402


def _refutado(**overrides) -> dict:
    base = {"id": "F-005", "severity": "medium", "status": "open",
            "refutation": {"verdict": "refuted", "by": "wbqa-refuter",
                           "argument": "o Dockerfile já declara --legacy-peer-deps"}}
    base.update(overrides)
    return base


def test_refutado_medium_aberto_e_violacao():
    violacoes = schema._check_refuted_status(_refutado(), "F-005")
    assert len(violacoes) == 1 and violacoes[0]["field"] == "status"


def test_refutado_withdrawn_passa():
    assert schema._check_refuted_status(_refutado(status="withdrawn"), "F-005") == []


def test_refutado_low_aberto_tambem_e_violacao():
    assert len(schema._check_refuted_status(_refutado(severity="low"), "F-005")) == 1


def test_sobrevivente_aberto_passa():
    sobreviveu = _refutado()
    sobreviveu["refutation"]["verdict"] = "survived"
    assert schema._check_refuted_status(sobreviveu, "F-005") == []


def test_sem_refutacao_passa():
    assert schema._check_refuted_status({"id": "F-006", "status": "open"}, "F-006") == []


def test_regra_esta_ligada_no_validate():
    campos = [v["field"] for v in schema.finding_violations(_refutado())]
    assert "status" in campos


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

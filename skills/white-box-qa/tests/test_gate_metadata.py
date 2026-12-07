#!/usr/bin/env python3
"""Self-check dos campos de calibragem exigidos pelo gate F2.

Sem framework: `python3 tests/test_gate_metadata.py`. Exit 0 = tudo passa.

Na run 20260721-135111 o gate saiu APPROVED com repo_kind, server_side_authz e
has_unit_tests vazios. `server_side_authz` sozinho move ~6 achados de medium para
high: aprovado com ele vazio é aprovar sem saber o que se está calibrando.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import validate_gate_metadata as gate  # noqa: E402


def _metadata(**overrides) -> dict:
    base = {"f2_gate": "APPROVED", "repo_kind": "frontend-only",
            "server_side_authz": "unknown", "has_unit_tests": "false"}
    base.update(overrides)
    return base


def test_metadata_completo_passa():
    assert gate.gate_violations(_metadata()) == []


def test_campo_vazio_com_gate_aprovado_e_violacao():
    violacoes = gate.gate_violations(_metadata(server_side_authz=""))
    assert len(violacoes) == 1 and violacoes[0]["field"] == "server_side_authz"


def test_campo_ausente_com_gate_aprovado_e_violacao():
    incompleto = _metadata()
    del incompleto["repo_kind"]
    assert len(gate.gate_violations(incompleto)) == 1


def test_todos_os_tres_vazios_geram_tres_violacoes():
    # O caso exato da run 20260721-135111.
    vazio = _metadata(repo_kind="", server_side_authz="", has_unit_tests="")
    assert len(gate.gate_violations(vazio)) == 3


def test_gate_nao_aprovado_nao_exige_os_campos():
    # Antes da aprovação os campos ainda estão sendo levantados.
    assert gate.gate_violations({"f2_gate": "PENDING"}) == []


def test_valor_invalido_de_authz_e_violacao():
    violacoes = gate.gate_violations(_metadata(server_side_authz="talvez"))
    assert len(violacoes) == 1 and violacoes[0]["field"] == "server_side_authz"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

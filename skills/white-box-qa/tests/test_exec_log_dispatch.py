#!/usr/bin/env python3
"""Self-check do contrato `dispatch` no exec_log (agent vs inline).

Sem framework: `python3 tests/test_exec_log_dispatch.py`. Exit 0 = tudo passa.

Uma passada de subagent roda de dois jeitos — despachada via Task ou executada
inline pelo loop principal (a cláusula de escape da F4). Os dois são legítimos;
gravar o mesmo nome de comando para ambos não é: o ledger passa a afirmar um
dispatch que não houve (run 20260721-080923 registrou a F3.7 como
`wbqa-surface-mapper` para uma passada inline).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import append_exec_log as ael  # noqa: E402


def _entry(**overrides) -> dict:
    base = {"phase": "F3.7", "command": "wbqa-surface-mapper",
            "started_at": "2026-07-21T11:00:00Z", "finished_at": "2026-07-21T11:00:01Z",
            "status": "executed", "exit_code": 0}
    base.update(overrides)
    return base


def test_agent_executado_sem_dispatch_e_rejeitado():
    erro = ael._dispatch_error(_entry())
    assert erro is not None and "dispatch" in erro


def test_agent_com_dispatch_agent_passa():
    assert ael._dispatch_error(_entry(dispatch="agent")) is None


def test_agent_com_dispatch_inline_passa():
    # Inline é legítimo — o que não pode é se passar por dispatch.
    assert ael._dispatch_error(_entry(dispatch="inline")) is None


def test_dispatch_invalido_e_rejeitado():
    assert ael._dispatch_error(_entry(dispatch="talvez")) is not None


def test_comando_de_ferramenta_nao_precisa_de_dispatch():
    ferramenta = _entry(phase="F3", command="npm audit --json")
    assert ael._dispatch_error(ferramenta) is None


def test_agent_pulado_nao_precisa_de_dispatch():
    # Não despachou nada; a `limitation` já explica.
    pulado = _entry(status="skipped", exit_code=None, limitation="sem Docker")
    assert ael._dispatch_error(pulado) is None


def test_aec_security_audit_executado_exige_artefato_no_evidence_dir():
    import tempfile
    entry = _entry(phase="F4.1", command="aec-security-audit", dispatch="agent",
                   started_at="2026-07-21T11:00:00Z", finished_at="2026-07-21T11:05:00Z")
    with tempfile.TemporaryDirectory() as tmp:
        assert ael._proof_error(entry, Path(tmp)) is not None
        (Path(tmp) / "findings.json").write_text("[]", encoding="utf-8")
        assert ael._proof_error({**entry, "artifact": "findings.json"}, Path(tmp)) is None


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

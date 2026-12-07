#!/usr/bin/env python3
"""Self-check da exigência de prova real nas entradas do ledger.

Sem framework: `python3 tests/test_ledger_artifact_proof.py`. Exit 0 = tudo passa.

Nas runs 20260721-173653 e 20260721-135111 o ledger declarou
`verify_evidence_literal.py [executed]` e rodar o script de verdade falha em 7/11
e 6/9 achados. Script tem exit code e stdout capturáveis — autodeclaração ali é
prova que ninguém produziu.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import append_exec_log as ael  # noqa: E402


def _evidence(com_log: bool = False) -> Path:
    base = Path(tempfile.mkdtemp(prefix="wbqa_led_"))
    evidence = base / "evidence" / "20260721-080923"
    (evidence / "logs").mkdir(parents=True)
    if com_log:
        (evidence / "logs" / "verify.stdout.log").write_text("ok\n", encoding="utf-8")
    return evidence


def _script_entry(**overrides) -> dict:
    base = {"phase": "F4.4", "command": "verify_evidence_literal.py",
            "started_at": "2026-07-21T12:00:00Z", "finished_at": "2026-07-21T12:00:03Z",
            "status": "executed", "exit_code": 0}
    base.update(overrides)
    return base


def test_script_sem_stdout_path_e_rejeitado():
    erro = ael._proof_error(_script_entry(), _evidence())
    assert erro is not None and "stdout_path" in erro


def test_script_com_stdout_path_inexistente_e_rejeitado():
    entry = _script_entry(stdout_path="logs/verify.stdout.log")
    erro = ael._proof_error(entry, _evidence(com_log=False))
    assert erro is not None


def test_script_com_stdout_path_real_passa():
    entry = _script_entry(stdout_path="logs/verify.stdout.log")
    assert ael._proof_error(entry, _evidence(com_log=True)) is None


def test_script_pulado_nao_precisa_de_stdout():
    entry = _script_entry(status="skipped", exit_code=None, limitation="python ausente")
    assert ael._proof_error(entry, _evidence()) is None


def test_comando_de_ferramenta_nao_e_afetado():
    entry = {"phase": "F3", "command": "npm audit --json", "status": "executed",
             "exit_code": 0, "started_at": "a", "finished_at": "b"}
    assert ael._proof_error(entry, _evidence()) is None


def test_arg_com_py_no_meio_nao_e_tratado_como_script():
    # 'analyze.py.bak' termina em .bak, não em .py — não é o script determinístico.
    entry = {"phase": "F3", "command": "python analyze.py.bak", "status": "executed",
             "exit_code": 0, "started_at": "a", "finished_at": "b"}
    assert ael._proof_error(entry, _evidence()) is None


def test_comando_multi_token_terminando_em_py_e_script():
    # 'build_sarif.py <dir>' — primeiro token é o script, exige stdout.
    entry = _script_entry(command="build_sarif.py <dir>")
    assert ael._proof_error(entry, _evidence()) is not None


def _agent_entry(**overrides) -> dict:
    base = {"phase": "F4", "command": "security-auditor", "dispatch": "agent",
            "started_at": "2026-07-21T12:00:00Z", "finished_at": "2026-07-21T12:03:00Z",
            "status": "executed", "exit_code": 0}
    base.update(overrides)
    return base


def _evidence_com_artefato() -> Path:
    evidence = _evidence()
    saida = evidence / "chat-session-resources"
    saida.mkdir(parents=True)
    (saida / "security-auditor-output").write_text("{}", encoding="utf-8")
    return evidence


def test_agent_sem_artefato_e_rejeitado():
    # security-auditor "executado" sem nenhuma saída persistida: runs
    # 20260721-135111 e 20260721-104409, ambas com 0 achados atribuídos a ele.
    erro = ael._proof_error(_agent_entry(), _evidence())
    assert erro is not None and "artifact" in erro


def test_agent_com_artefato_real_passa():
    entry = _agent_entry(artifact="chat-session-resources/security-auditor-output")
    assert ael._proof_error(entry, _evidence_com_artefato()) is None


def test_duracao_zero_e_rejeitada():
    # started_at == finished_at descreve um dispatch que não levou tempo nenhum.
    entry = _agent_entry(artifact="chat-session-resources/security-auditor-output",
                         started_at="2026-07-21T12:00:00Z",
                         finished_at="2026-07-21T12:00:00Z")
    erro = ael._proof_error(entry, _evidence_com_artefato())
    assert erro is not None and "duração" in erro


def test_agent_inline_tambem_exige_artefato():
    # Passada inline é legítima, mas produz saída igual — tem que persistir.
    erro = ael._proof_error(_agent_entry(dispatch="inline"), _evidence())
    assert erro is not None


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

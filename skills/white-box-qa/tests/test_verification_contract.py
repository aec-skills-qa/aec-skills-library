#!/usr/bin/env python3
"""Self-check for the verification contract in validate_report_schema.py.

Sem framework: `python3 tests/test_verification_contract.py`. Exit 0 = tudo passa.

Cobre as duas regras que separam um achado verificado de um achado alegado:
`confirmed` exige prova, e `critical`/`high` exige ter sobrevivido a uma tentativa
de refutação.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import validate_report_schema as schema  # noqa: E402


def _finding(**overrides):
    """Um achado mínimo que passa em todas as regras pré-existentes."""
    base = {
        "id": "F-001",
        "severity": "medium",
        "category": "quality",
        "file": "src/app.py",
        "line": 42,
        "evidence": "password = 'hunter2'",
        "impact": "Credencial exposta no repositório.",
        "root_cause_hypothesis": "Segredo commitado por engano.",
        "recommendation": "Mover para variável de ambiente.",
        "false_positive_risk": "low",
        "status": "open",
        "source": "wbqa-sweep",
        "verification_status": "partially_verified",
    }
    base.update(overrides)
    return base


def _fields(violations):
    return sorted(v["field"] for v in violations)


def test_confirmed_com_linha_real_e_evidencia_passa():
    f = _finding(verification_status="confirmed", line=42)
    assert schema.validate([f]) == [], "literal localizado é prova suficiente"


def test_confirmed_com_commands_run_passa():
    f = _finding(verification_status="confirmed", line=None, commands_run=["npm audit"])
    assert schema.validate([f]) == [], "comando executado é prova suficiente"


def test_confirmed_sem_prova_nenhuma_e_rejeitado():
    # Sem line, sem commands_run, sem refutação: só a palavra do agente.
    f = _finding(verification_status="confirmed", line=None,
                 verification_method="li o código e me convenci")
    violations = schema.validate([f])
    assert "verification_status" in _fields(violations), \
        "auto-declaração sem lastro tem que cair"


def test_confirmed_por_refutacao_sobrevivida_passa():
    f = _finding(
        verification_status="confirmed",
        line=None,
        refutation={"verdict": "survived", "by": "wbqa-refuter",
                    "argument": "tentei provar que o input é sanitizado antes; não é."},
    )
    assert schema.validate([f]) == [], "sobreviver à refutação é prova"


def test_critical_sem_refutacao_e_rejeitado():
    f = _finding(severity="critical", category="quality",
                 verification_status="confirmed",
                 verification_method="reproduzido", line=42)
    violations = schema.validate([f])
    assert "refutation" in _fields(violations), \
        "critical não sai sem alguém ter tentado derrubá-lo"


def test_high_com_refutacao_completa_passa():
    f = _finding(
        severity="high",
        category="quality",
        verification_status="confirmed",
        verification_method="reproduzido com o teste X",
        line=42,
        refutation={"verdict": "survived", "by": "wbqa-refuter",
                    "argument": "procurei um guard a montante; não existe."},
    )
    assert schema.validate([f]) == []


def test_achado_refutado_nao_pode_continuar_critical():
    f = _finding(
        severity="critical",
        category="quality",
        verification_status="confirmed",
        verification_method="tentativa registrada",
        line=42,
        refutation={"verdict": "refuted", "by": "wbqa-refuter",
                    "argument": "o framework escapa isso por padrão desde a v4."},
    )
    violations = schema.validate([f])
    assert "severity" in _fields(violations), \
        "achado derrubado não pode seguir alarmando como critical"


def test_refutacao_sem_argumento_e_rejeitada():
    f = _finding(
        severity="high",
        category="quality",
        verification_status="confirmed",
        verification_method="ok",
        line=42,
        refutation={"verdict": "survived", "by": "wbqa-refuter"},
    )
    violations = schema.validate([f])
    assert "refutation.argument" in _fields(violations), \
        "um veredito sem raciocínio é um carimbo, não uma refutação"


def test_medium_nao_exige_refutacao():
    assert schema.validate([_finding(severity="medium")]) == [], \
        "o passe adversarial é caro; só critical/high o exigem"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

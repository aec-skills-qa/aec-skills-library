#!/usr/bin/env python3
"""Testes para detecção de testes flaky (PR-9).

Covers: oscilação, falha consistente, aprovação consistente, limitação de
relatórios, teste que desaparece, validação de schema.

Mutation check obrigatório.
"""

import json
import sys
import tempfile
from pathlib import Path

# Importar funcionalidades testáveis
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from detect_flaky import detect_flaky_tests
from flaky_findings import build_findings, _load_flakiness


# Fixtures: junit-xml strings

JUNIT_RUN1_FLAKY = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="suite1" tests="3" failures="1">
  <testcase name="oscila" classname="test_exemplo">
  </testcase>
  <testcase name="passa_sempre" classname="test_exemplo">
  </testcase>
  <testcase name="falha_sempre" classname="test_exemplo">
    <failure message="erro esperado">stack aqui</failure>
  </testcase>
</testsuite>
"""

JUNIT_RUN2_FLAKY = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="suite1" tests="3" failures="2">
  <testcase name="oscila" classname="test_exemplo">
    <failure message="falhou desta vez">erro</failure>
  </testcase>
  <testcase name="passa_sempre" classname="test_exemplo">
  </testcase>
  <testcase name="falha_sempre" classname="test_exemplo">
    <failure message="erro esperado">stack</failure>
  </testcase>
</testsuite>
"""

JUNIT_RUN3_FLAKY = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="suite1" tests="3" failures="1">
  <testcase name="oscila" classname="test_exemplo">
  </testcase>
  <testcase name="passa_sempre" classname="test_exemplo">
  </testcase>
  <testcase name="falha_sempre" classname="test_exemplo">
    <failure message="erro esperado">stack</failure>
  </testcase>
</testsuite>
"""

# Test 1: Detecta teste flaky (oscila entre PASS e FAIL)
def test_detect_flaky_oscillation():
    """Um teste que passa em uma rodada e falha em outra é flaky."""
    parsed_run1 = {
        "tests": [
            {"classname": "test_exemplo", "name": "oscila", "status": "passed"},
            {"classname": "test_exemplo", "name": "passa_sempre", "status": "passed"},
            {"classname": "test_exemplo", "name": "falha_sempre", "status": "failed"},
        ]
    }
    parsed_run2 = {
        "tests": [
            {"classname": "test_exemplo", "name": "oscila", "status": "failed"},
            {"classname": "test_exemplo", "name": "passa_sempre", "status": "passed"},
            {"classname": "test_exemplo", "name": "falha_sempre", "status": "failed"},
        ]
    }
    parsed_run3 = {
        "tests": [
            {"classname": "test_exemplo", "name": "oscila", "status": "passed"},
            {"classname": "test_exemplo", "name": "passa_sempre", "status": "passed"},
            {"classname": "test_exemplo", "name": "falha_sempre", "status": "failed"},
        ]
    }

    result = detect_flaky_tests([parsed_run1, parsed_run2, parsed_run3])

    # Deve reportar 1 flaky (oscila)
    assert result["total_flaky"] == 1, f"Expected 1 flaky, got {result['total_flaky']}"
    assert len(result["flaky_tests"]) == 1, f"Expected 1 flaky test entry"

    flaky = result["flaky_tests"][0]
    assert flaky["test_id"] == "test_exemplo::oscila"
    assert flaky["passes"] == 2, f"Expected 2 passes, got {flaky['passes']}"
    assert flaky["fails"] == 1, f"Expected 1 fail, got {flaky['fails']}"
    assert flaky["rate"] == 0.67, f"Expected rate 0.67, got {flaky['rate']}"
    assert flaky["outcomes"] == ["PASS", "FAIL", "PASS"]


# Test 2: NÃO detecta como flaky um teste que falha sempre
def test_no_flaky_on_consistent_failure():
    """Um teste que falha em TODAS as rodadas não é flaky."""
    parsed_run1 = {
        "tests": [
            {"classname": "test_exemplo", "name": "falha_sempre", "status": "failed"},
        ]
    }
    parsed_run2 = {
        "tests": [
            {"classname": "test_exemplo", "name": "falha_sempre", "status": "failed"},
        ]
    }
    parsed_run3 = {
        "tests": [
            {"classname": "test_exemplo", "name": "falha_sempre", "status": "failed"},
        ]
    }

    result = detect_flaky_tests([parsed_run1, parsed_run2, parsed_run3])

    assert result["total_flaky"] == 0, f"Expected no flaky tests, got {result['total_flaky']}"
    assert len(result["flaky_tests"]) == 0


# Test 3: NÃO detecta como flaky um teste que passa sempre
def test_no_flaky_on_consistent_pass():
    """Um teste que passa em TODAS as rodadas não é flaky."""
    parsed_run1 = {
        "tests": [
            {"classname": "test_exemplo", "name": "passa_sempre", "status": "passed"},
        ]
    }
    parsed_run2 = {
        "tests": [
            {"classname": "test_exemplo", "name": "passa_sempre", "status": "passed"},
        ]
    }

    result = detect_flaky_tests([parsed_run1, parsed_run2])

    assert result["total_flaky"] == 0
    assert len(result["flaky_tests"]) == 0


# Test 4: Declara limitação com <2 relatórios
def test_limitation_insufficient_reports():
    """Com apenas 1 relatório, não é possível detectar flakiness."""
    parsed_run1 = {
        "tests": [
            {"classname": "test_exemplo", "name": "teste1", "status": "passed"},
        ]
    }

    result = detect_flaky_tests([parsed_run1])

    assert result["limitation"] is not None, "Expected limitation declared"
    assert "insufficient" in result["limitation"].lower()
    assert result["total_flaky"] == 0
    assert result["flaky_tests"] == []
    assert result["run_count"] == 1


# Test 5: Trata teste que aparece em uma rodada e desaparece
def test_missing_test_across_runs():
    """Um teste que existe numa rodada e não em outra não é flaky.

    Decisão: tratamos como teste presente apenas nas rodadas em que aparece.
    Se aparece 2x (PASS+FAIL), é flaky. Se aparece 1x, não há oscilação.
    """
    parsed_run1 = {
        "tests": [
            {"classname": "test_exemplo", "name": "teste_vem_e_vai", "status": "passed"},
            {"classname": "test_exemplo", "name": "teste_fixo", "status": "passed"},
        ]
    }
    parsed_run2 = {
        "tests": [
            # teste_vem_e_vai não aparece
            {"classname": "test_exemplo", "name": "teste_fixo", "status": "passed"},
        ]
    }
    parsed_run3 = {
        "tests": [
            {"classname": "test_exemplo", "name": "teste_vem_e_vai", "status": "failed"},
            {"classname": "test_exemplo", "name": "teste_fixo", "status": "passed"},
        ]
    }

    result = detect_flaky_tests([parsed_run1, parsed_run2, parsed_run3])

    # teste_vem_e_vai apareceu 2x: PASS, FAIL → é flaky
    assert result["total_flaky"] == 1
    flaky = result["flaky_tests"][0]
    assert flaky["test_id"] == "test_exemplo::teste_vem_e_vai"
    assert flaky["passes"] == 1
    assert flaky["fails"] == 1


# Test 6: Teste sem classname (apenas name)
def test_test_without_classname():
    """Um teste sem classname é identificado apenas pelo name."""
    parsed_run1 = {
        "tests": [
            {"name": "teste_standalone", "status": "passed"},
        ]
    }
    parsed_run2 = {
        "tests": [
            {"name": "teste_standalone", "status": "failed"},
        ]
    }

    result = detect_flaky_tests([parsed_run1, parsed_run2])

    assert result["total_flaky"] == 1
    flaky = result["flaky_tests"][0]
    # Sem classname, test_id é apenas o name
    assert flaky["test_id"] == "teste_standalone"


# Test 7: Conversão de detect_flaky para findings
def test_flaky_findings_generation():
    """Testes flaky devem gerar achados com campos obrigatórios."""
    flakiness = {
        "limitation": None,
        "flaky_tests": [
            {
                "test_id": "test_exemplo::oscila",
                "passes": 2,
                "fails": 1,
                "rate": 0.67,
                "outcomes": ["PASS", "FAIL", "PASS"]
            }
        ],
        "total_flaky": 1,
        "run_count": 3
    }

    findings = build_findings(flakiness)

    assert len(findings) == 1
    finding = findings[0]

    # Validar campos obrigatórios do schema
    required = ["id", "severity", "category", "file", "evidence", "impact",
                "root_cause_hypothesis", "recommendation", "false_positive_risk",
                "status", "source"]
    for field in required:
        assert field in finding, f"Missing required field: {field}"
        assert finding[field] not in (None, ""), f"Field {field} is empty"

    assert finding["id"] == "FLAKY-01"
    assert finding["severity"] == "medium"
    assert finding["category"] == "flaky"
    assert finding["file"] == "unknown"
    assert "oscila" in finding["evidence"]
    assert "67%" in finding["evidence"]


# Test 8: Achados passam na validação do schema
def test_findings_pass_schema_validation():
    """Achados gerados devem passar em validate_report_schema.py."""
    flakiness = {
        "limitation": None,
        "flaky_tests": [
            {"test_id": "test::flaky1", "passes": 1, "fails": 1, "rate": 0.5, "outcomes": ["PASS", "FAIL"]}
        ],
        "total_flaky": 1,
        "run_count": 2
    }

    findings = build_findings(flakiness)

    # Importar validator
    from validate_report_schema import validate

    violations = validate(findings)
    assert len(violations) == 0, f"Schema violations: {violations}"


# Test 9: Limitação impede geração de findings
def test_limitation_prevents_findings():
    """Se há limitação declarada, nenhum achado é gerado.

    Mesmo se houver testes flaky na lista, limitação deve bloquear.
    """
    flakiness = {
        "limitation": "insufficient reports for flakiness detection (need ≥2)",
        "flaky_tests": [
            {"test_id": "test::should_be_blocked", "passes": 1, "fails": 1,
             "rate": 0.5, "outcomes": ["PASS", "FAIL"]}
        ],
        "total_flaky": 1,
        "run_count": 1
    }

    findings = build_findings(flakiness)

    assert len(findings) == 0, "Limitação deve bloquear achados mesmo se flaky_tests não-vazio"


# Test 10: Múltiplos testes flaky geram achados com IDs únicos
def test_multiple_flaky_unique_ids():
    """Múltiplos testes flaky devem ter IDs únicos (FLAKY-01, FLAKY-02, ...)."""
    flakiness = {
        "limitation": None,
        "flaky_tests": [
            {"test_id": "test::flaky1", "passes": 1, "fails": 1, "rate": 0.5, "outcomes": ["PASS", "FAIL"]},
            {"test_id": "test::flaky2", "passes": 2, "fails": 1, "rate": 0.67, "outcomes": ["PASS", "FAIL", "PASS"]},
        ],
        "total_flaky": 2,
        "run_count": 3
    }

    findings = build_findings(flakiness)

    assert len(findings) == 2
    assert findings[0]["id"] == "FLAKY-01"
    assert findings[1]["id"] == "FLAKY-02"
    assert findings[0]["id"] != findings[1]["id"]


# MUTATION CHECKS
# Quebra 1: Classificar um teste que falha sempre como flaky
def test_mutation_consistent_failure_as_flaky():
    """MUTATION: Se classificarmos sempre-falha como flaky, falha aqui."""
    parsed_run1 = {"tests": [{"name": "test1", "status": "failed"}]}
    parsed_run2 = {"tests": [{"name": "test1", "status": "failed"}]}

    result = detect_flaky_tests([parsed_run1, parsed_run2])

    # DEVE SER 0, não 1. Se mutação inverte a lógica flaky, isto falha.
    assert result["total_flaky"] == 0, "MUTATION CAUGHT: consistent failure marked as flaky"


# Quebra 2: Retornar "0 flaky" em vez de limitação com 1 relatório
def test_mutation_one_report_limitation():
    """MUTATION: Se retornamos 0 flaky sem declarar limitação, falha aqui."""
    parsed = {"tests": [{"name": "test1", "status": "passed"}]}

    result = detect_flaky_tests([parsed])

    # DEVE ter limitation, não apenas total_flaky==0
    assert result["limitation"] is not None, \
        "MUTATION CAUGHT: one report returned as '0 flaky' instead of declaring limitation"


# Quebra 3: Gerar achado mesmo com limitação
def test_mutation_no_findings_on_limitation():
    """MUTATION: Se geramos achados com limitação, falha aqui."""
    flakiness = {
        "limitation": "insufficient reports",
        "flaky_tests": [],
        "total_flaky": 0,
        "run_count": 1
    }

    findings = build_findings(flakiness)

    # DEVE ser vazio se limitation está set
    assert len(findings) == 0, "MUTATION CAUGHT: findings generated despite limitation"


# Quebra 4: Campo severity errado
def test_mutation_wrong_severity():
    """MUTATION: Se severity não for 'medium', falha aqui."""
    flakiness = {
        "limitation": None,
        "flaky_tests": [{"test_id": "test::x", "passes": 1, "fails": 1, "rate": 0.5, "outcomes": ["PASS", "FAIL"]}],
        "total_flaky": 1,
        "run_count": 2
    }

    findings = build_findings(flakiness)

    assert findings[0]["severity"] == "medium", \
        "MUTATION CAUGHT: severity is not 'medium'"


# Quebra 5: Campo category errado
def test_mutation_wrong_category():
    """MUTATION: Se category não for 'flaky', falha aqui."""
    flakiness = {
        "limitation": None,
        "flaky_tests": [{"test_id": "test::x", "passes": 1, "fails": 1, "rate": 0.5, "outcomes": ["PASS", "FAIL"]}],
        "total_flaky": 1,
        "run_count": 2
    }

    findings = build_findings(flakiness)

    assert findings[0]["category"] == "flaky", \
        "MUTATION CAUGHT: category is not 'flaky'"



def test_teste_pulado_numa_rodada_NAO_e_flaky():
    # Regressão: o script mapeava "tudo que não é passed" para FAIL, então um teste
    # `skipped` (@pytest.mark.skipif, skip por SO, xfail condicional) numa rodada e
    # `passed` na outra saía como flaky. Skip não é falha — é ausência de resultado.
    relatorios = [
        {"tests": [{"classname": "t.Pay", "name": "test_windows", "status": "skipped"}]},
        {"tests": [{"classname": "t.Pay", "name": "test_windows", "status": "passed"}]},
        {"tests": [{"classname": "t.Pay", "name": "test_windows", "status": "passed"}]},
    ]
    resultado = detect_flaky_tests(relatorios)

    assert resultado["total_flaky"] == 0,         f"skip virou flaky: {resultado['flaky_tests']}"


def test_teste_pulado_nao_esconde_um_flaky_de_verdade():
    # O contrário também tem que valer: excluir o skip não pode apagar a oscilação
    # real entre as rodadas em que o teste REALMENTE rodou.
    relatorios = [
        {"tests": [{"classname": "t.Pay", "name": "test_x", "status": "skipped"}]},
        {"tests": [{"classname": "t.Pay", "name": "test_x", "status": "passed"}]},
        {"tests": [{"classname": "t.Pay", "name": "test_x", "status": "failed"}]},
    ]
    resultado = detect_flaky_tests(relatorios)

    assert resultado["total_flaky"] == 1, "passou numa rodada e falhou noutra: é flaky"
    assert resultado["flaky_tests"][0]["outcomes"] == ["PASS", "FAIL"],         "o skip sai da comparação, mas as rodadas reais permanecem"

if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]

    failed = []
    for test_func in tests:
        try:
            test_func()
            print(f"  ok  {test_func.__name__}")
        except AssertionError as e:
            print(f"  FAIL {test_func.__name__}: {e}")
            failed.append(test_func.__name__)
        except Exception as e:
            print(f"  ERROR {test_func.__name__}: {e}")
            failed.append(test_func.__name__)

    print(f"\n{len(tests)} checks, {len(failed)} failures")
    if failed:
        print(f"Failed: {', '.join(failed)}")
        sys.exit(1)
    else:
        print("todos passaram")
        sys.exit(0)

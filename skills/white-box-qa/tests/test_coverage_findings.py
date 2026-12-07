#!/usr/bin/env python3
"""Self-check for coverage-derived findings (PR-4).

Sem framework: `python3 tests/test_coverage_findings.py`. Exit 0 = tudo passa.

A regra de veredito continua **uma só** (`critical > 0 → NO-GO`…). O que muda é que
a cobertura passa a gerar achado com severidade real — e a escalada é destravada por
**declaração humana**, nunca por inferência. Sem `critical_paths` declarado, tudo
continua `info` exatamente como antes: o silêncio não autoriza chutar qual módulo
importa.

O teste que mais importa aqui é o último: um achado `critical` nascido deste script
**não pode se auto-validar**. Ele sai sem `refutation` e o schema o barra no F6 até
que o refutador da F4.5 tenha tentado derrubá-lo.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import coverage_findings as cf  # noqa: E402
import validate_report_schema as schema  # noqa: E402

THRESHOLD = 80


def _coverage(*files) -> dict:
    return {"coverage_pct": 55.0, "source_file": "coverage.xml", "files": list(files)}


def _file(path: str, pct) -> dict:
    return {"path": path, "lines_pct": pct, "lines_covered": 1, "lines_total": 2,
            "missed_lines": [], "branches_pct": None, "branches_total": None,
            "branches_covered": None, "partial_branch_lines": None}


def _sev(findings: list[dict]) -> dict[str, str]:
    return {f["file"]: f["severity"] for f in findings}


def test_sem_critical_paths_declarado_nada_escala():
    # É o comportamento de hoje, e tem que continuar sendo o default.
    findings = cf.build_findings(
        _coverage(_file("src/payments/charge.py", 0.0)), {}, {}, THRESHOLD)

    assert [f["severity"] for f in findings] == ["info"], \
        "sem declaração não sabemos o que é crítico — e não inventamos"
    assert findings[0]["id"] == "COV-000"


def test_caminho_critico_a_zero_por_cento_e_critical():
    config = {"critical_paths": ["src/payments/**"]}
    findings = cf.build_findings(
        _coverage(_file("src/payments/charge.py", 0.0)), {}, config, THRESHOLD)

    assert _sev(findings) == {"src/payments/charge.py": "critical"}, \
        "módulo de pagamento sem nenhum teste trava o release — não é rodapé"


def test_caminho_critico_abaixo_da_meta_e_high():
    config = {"critical_paths": ["src/auth/**"]}
    findings = cf.build_findings(
        _coverage(_file("src/auth/login.py", 42.0)), {}, config, THRESHOLD)

    assert _sev(findings) == {"src/auth/login.py": "high"}


def test_caminho_critico_acima_da_meta_nao_gera_achado():
    config = {"critical_paths": ["src/auth/**"]}
    findings = cf.build_findings(
        _coverage(_file("src/auth/login.py", 91.0)), {}, config, THRESHOLD)

    assert findings == [], "cobertura boa não é achado"


def test_arquivo_fora_do_caminho_critico_nao_escala():
    config = {"critical_paths": ["src/payments/**"]}
    findings = cf.build_findings(
        _coverage(_file("src/ui/button.tsx", 0.0)), {}, config, THRESHOLD)

    assert findings == [], "um botão sem teste não é o mesmo que cobrança sem teste"


def test_glob_de_uma_estrela_nao_atravessa_diretorio():
    # `src/*` NÃO pode casar src/a/b.py — senão todo critical_path vira o projeto
    # inteiro e a severidade perde o sentido. (fnmatch erra exatamente isto.)
    assert cf.is_critical("src/charge.py", ["src/*"]) is True
    assert cf.is_critical("src/pay/charge.py", ["src/*"]) is False
    assert cf.is_critical("src/pay/charge.py", ["src/**"]) is True


def test_time_que_declarou_nao_manter_testes_unitarios_nao_e_punido():
    config = {"critical_paths": ["src/payments/**"], "has_unit_tests": False}
    findings = cf.build_findings(
        _coverage(_file("src/payments/charge.py", 0.0)), {}, config, THRESHOLD)

    assert _sev(findings) == {"src/payments/charge.py": "info"}, \
        "ausência declarada no gate F2 é decisão de projeto, não defeito"


def test_it_only_e_high_porque_desliga_a_suite_inteira():
    census = {"focused": [{"file": "src/cart.test.ts", "line": 12, "marker": "it.only("}]}
    findings = cf.build_findings(_coverage(), census, {}, THRESHOLD)

    (achado,) = [f for f in findings if f["file"] == "src/cart.test.ts"]
    assert achado["severity"] == "high"
    assert achado["line"] == 12, "sem a linha, o achado não é acionável"


def test_only_continua_high_mesmo_com_has_unit_tests_false():
    # "não mantemos testes unitários" explica a AUSÊNCIA de teste.
    # Não explica um teste que existe e desliga todos os outros.
    census = {"focused": [{"file": "a.test.ts", "line": 1, "marker": "it.only("}]}
    findings = cf.build_findings(
        _coverage(), census, {"has_unit_tests": False}, THRESHOLD)

    assert _sev(findings)["a.test.ts"] == "high"


def test_arquivo_de_teste_sem_assercao_vira_achado_medium():
    census = {"files_without_assertions": ["tests/test_teatro.py"]}
    findings = cf.build_findings(_coverage(), census, {}, THRESHOLD)

    assert _sev(findings)["tests/test_teatro.py"] == "medium"


def test_achado_critical_deste_script_nao_se_auto_valida():
    # O ponto mais importante do PR-4: o script propõe a severidade, não a ratifica.
    # Sem passar pelo refutador (F4.5), o schema tem que barrar no F6.
    config = {"critical_paths": ["src/payments/**"]}
    (achado,) = cf.build_findings(
        _coverage(_file("src/payments/charge.py", 0.0)), {}, config, THRESHOLD)

    violations = schema.validate([achado])
    campos = {v["field"] for v in violations}
    assert "refutation" in campos, \
        "um critical que nasce de script e sai sem ninguém tentar derrubá-lo é auto-declaração"


def test_o_mesmo_achado_passa_depois_de_sobreviver_a_refutacao():
    config = {"critical_paths": ["src/payments/**"]}
    (achado,) = cf.build_findings(
        _coverage(_file("src/payments/charge.py", 0.0)), {}, config, THRESHOLD)
    achado["refutation"] = {
        "verdict": "survived", "by": "wbqa-refuter",
        "argument": "procurei testes de integração que cubram charge.py por outro "
                    "caminho; não há. O módulo está em produção e é alcançável.",
    }

    assert schema.validate([achado]) == [], "com a refutação sobrevivida, o achado é legítimo"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

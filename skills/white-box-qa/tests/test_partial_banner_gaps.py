#!/usr/bin/env python3
"""Self-check: pontos cegos do banner PARCIAL vistos numa avaliação real.

Sem framework: `python3 tests/test_partial_banner_gaps.py`. Exit 0 = tudo passa.

No front, o lint aprovado saiu 127 (binário fora do PATH) e o relatório não disse
nada. No back, a cobertura de 98 % só continha arquivos de teste. Os dois saíram GO
sem o banner.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _report_model as model  # noqa: E402
import audit_tests as at  # noqa: E402
import self_assess as sa  # noqa: E402

LINT = "npx eslint ."


def _healthy() -> dict:
    return {
        "coverage_pct": 84.2,
        "coverage_files": ["src/app.service.ts", "test/helpers/fake.ts"],
        "planned_commands": ["npm test -- --code-coverage", LINT],
        "exec_entries": [
            {"phase": "F3", "command": "npm test -- --code-coverage", "status": "executed", "exit_code": 0},
            {"phase": "F3", "command": LINT, "status": "executed", "exit_code": 0},
            {"phase": "F4", "command": "security-auditor", "status": "executed", "exit_code": 0},
            {"phase": "F4", "command": "wbqa-code-reviewer", "status": "executed", "exit_code": 0},
            {"phase": "F4.1", "command": "aec-security-audit", "status": "executed", "exit_code": 0},
        ],
        "findings": [],
        "cloudflare_run": {"run_status": "complete"},
    }


def _reasons(data: dict) -> list:
    return model.assessment_degradation(data)["reasons"]


def test_is_test_path():
    assert at.is_test_path("apps/core/src/a.spec.ts")
    assert at.is_test_path("C:/x/test/helpers/fake.ts")
    assert at.is_test_path("tests\\unit\\x.py")
    assert not at.is_test_path("apps/core/src/a.service.ts")


def test_healthy_continua_sem_banner():
    assert _reasons(_healthy()) == []


def test_comando_aprovado_com_127_degrada():
    data = _healthy()
    data["exec_entries"][1]["exit_code"] = 127
    assert any(LINT in r and "não iniciou" in r for r in _reasons(data)), _reasons(data)


def test_failed_to_start_aprovado_degrada():
    data = _healthy()
    data["exec_entries"][1].update(status="failed_to_start", exit_code=None)
    assert any(LINT in r and "não iniciou" in r for r in _reasons(data)), _reasons(data)


def test_comando_fora_do_plano_nao_degrada():
    data = _healthy()
    data["exec_entries"].append({"phase": "F3.6", "command": "stryker run", "status": "executed", "exit_code": 127})
    assert _reasons(data) == []


def test_cobertura_so_de_teste_degrada():
    data = _healthy()
    data["coverage_files"] = ["test/helpers/a.ts", "src/x.spec.ts"]
    assert any("código de produção" in r for r in _reasons(data)), _reasons(data)


def test_cobertura_sem_files_nao_degrada():
    data = _healthy()
    data["coverage_files"] = []
    assert _reasons(data) == []


def test_self_assess_cobertura_zero_sem_producao():
    assert sa._coverage_measured({"coverage_pct": 98.0, "coverage_files": ["test/a.ts"]}) == (True, 0.0)
    assert sa._coverage_measured({"coverage_pct": 98.0, "coverage_files": ["src/a.ts"]}) == (True, 1.0)



def test_projeto_dentro_de_pasta_test_nao_vira_teste():
    import _report_data as rd
    files = {"files": [{"path": "C:/Users/x/test/app/src/a.ts"}, {"path": "C:/Users/x/test/app/test/b.spec.ts"}]}
    rel = rd._coverage_files(files, "C:/Users/x/test/app")
    assert rel == ["src/a.ts", "test/b.spec.ts"], rel
    assert rd._coverage_files({"files": [{"path": "/elsewhere/z.ts"}]}, "C:/Users/x/test/app") == ["/elsewhere/z.ts"]


def test_is_test_path_sem_full_match():
    # roda igual em Python < 3.13: nenhuma chamada a PurePath.full_match
    import inspect
    assert "full_match" not in inspect.getsource(at.is_test_path)
    assert at.is_test_path("apps/x/__tests__/a.ts") and at.is_test_path("pkg/test_a.py")
    assert not at.is_test_path("apps/latest/a.ts")


def test_comando_que_falhou_e_depois_rodou_nao_degrada():
    data = _healthy()
    data["exec_entries"].insert(1, {"phase": "F3", "command": LINT, "status": "executed", "exit_code": 127})
    assert _reasons(data) == [], _reasons(data)


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for name, func in tests:
        func()
        print(f"ok  {name}")
    print(f"{len(tests)} testes passaram")

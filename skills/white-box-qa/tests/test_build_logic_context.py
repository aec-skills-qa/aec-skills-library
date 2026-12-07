#!/usr/bin/env python3
"""O contexto da F3.9 cruza as fases anteriores — determinístico, sem opinião.

Sem framework: `python3 tests/test_build_logic_context.py`.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import build_logic_context as blc  # noqa: E402


def _dirs() -> tuple[Path, Path]:
    base = Path(tempfile.mkdtemp(prefix="wbqa_lctx_"))
    evidence, project = base / "evidence" / "20260916-000000", base / "proj"
    (evidence / "inventory").mkdir(parents=True)
    project.mkdir()
    return evidence, project


def _dump(path: Path, data) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


def _hotspot(file: str, function: str, risk, start: int, end: int) -> dict:
    return {"file": file, "function": function, "start_line": start, "end_line": end, "ccn": 5,
            "risk": risk, "basis": "line-detail", "uncovered_lines": [start + 1],
            "uncovered_branch_lines": [start + 2]}


def _config(project: Path, globs: list) -> Path:
    path = project / "wbqa.config.json"
    _dump(path, {"critical_paths": globs})
    return path


def test_ordem_por_risco_com_critical_paths_no_topo():
    evidence, project = _dirs()
    _dump(evidence / "hotspots.json", {"hotspots": [
        _hotspot("src/util.py", "fmt", 9.0, 1, 10),
        _hotspot("src/payments/charge.py", "charge", 2.0, 1, 30),
        _hotspot("src/other.py", "x", None, 1, 5),
    ]})
    ctx = blc.build_context(evidence, project, _config(project, ["src/payments/**"]), 25)
    assert [t["function"] for t in ctx["targets"]] == ["charge", "fmt", "x"]
    assert ctx["targets"][0]["on_critical_path"] is True
    assert ctx["inputs"]["hotspots"] is True and ctx["inputs"]["mutation"] is False


def test_top_limita_alvos():
    evidence, project = _dirs()
    _dump(evidence / "hotspots.json", {"hotspots": [_hotspot(f"src/f{n}.py", f"f{n}", float(n), 1, 5)
                                                    for n in range(5)]})
    assert len(blc.build_context(evidence, project, None, 2)["targets"]) == 2


def test_sobreviventes_filtrados_por_arquivo_e_faixa():
    evidence, project = _dirs()
    _dump(evidence / "hotspots.json", {"hotspots": [_hotspot("src/main/java/com/acme/Pricing.java", "apply", 4.0, 10, 20)]})
    _dump(evidence / "mutation.json", {"report": {"survivors": [
        {"file": "Pricing.java", "line": 15, "mutator": "Boundary"},
        {"file": "Pricing.java", "line": 99, "mutator": "Fora"},
        {"file": "Other.java", "line": 15, "mutator": "OutroArquivo"},
    ]}})
    alvo = blc.build_context(evidence, project, None, 25)["targets"][0]
    assert alvo["mutation_survivors"] == [{"line": 15, "mutator": "Boundary"}]


def test_testes_relacionados_e_achados_anteriores():
    evidence, project = _dirs()
    _dump(evidence / "hotspots.json", {"hotspots": [_hotspot("src/pricing.py", "apply", 3.0, 1, 9)]})
    _dump(evidence / "inventory" / "test_census.json", {"by_file": [
        {"path": "tests/test_pricing.py"}, {"path": "tests/test_orders.py"}]})
    _dump(evidence / "findings.json", {"findings": [{"id": "WBQA-004", "file": "./src/pricing.py"},
                                                    {"id": "WBQA-005", "file": "src/orders.py"}]})
    alvo = blc.build_context(evidence, project, None, 25)["targets"][0]
    assert alvo["related_tests"] == ["tests/test_pricing.py"]
    assert alvo["prior_findings"] == ["WBQA-004"]


def test_sem_hotspots_usa_critical_paths_e_pula_skip_dirs():
    evidence, project = _dirs()
    for rel in ("src/payments/charge.py", "src/payments/bin/gen.py", "src/util.py"):
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / rel).write_text("x", encoding="utf-8")
    ctx = blc.build_context(evidence, project, _config(project, ["src/payments/**"]), 25)
    assert [t["file"] for t in ctx["targets"]] == ["src/payments/charge.py"]
    assert ctx["untested_files"] == ["src/payments/charge.py"]
    assert any("sem hotspots" in l for l in ctx["limitations"])
    assert any("hotspots.json" in l for l in ctx["limitations"])


def test_glob_critico_nao_cruza_diretorios_com_estrela_simples():
    assert blc._on_critical("src/auth/deep/nested/token.py", ["src/auth/*"]) is False
    assert blc._on_critical("src/auth/deep/nested/token.py", ["src/auth/**"]) is True


def test_fallback_sem_hotspots_independe_de_path_glob_trailing_estrela_dupla():
    evidence, project = _dirs()
    nested = "src/payments/deep/nested/charge.py"
    (project / nested).parent.mkdir(parents=True, exist_ok=True)
    (project / nested).write_text("x", encoding="utf-8")
    original_glob = Path.glob

    def _sem_glob_bruto(self, pattern, *args, **kwargs):
        # Path.glob("src/payments/**") é o bug do I2: em Python < 3.13 um padrão
        # terminado em "**" só bate diretórios, nunca arquivos. A implementação
        # corrigida não pode mais chamar Path.glob com o glob bruto do
        # critical_paths — só com o padrão fixo do rglob("*").
        assert "payments" not in str(pattern), f"chamou Path.glob com o glob bruto: {pattern!r}"
        return original_glob(self, pattern, *args, **kwargs)

    Path.glob = _sem_glob_bruto
    try:
        ctx = blc.build_context(evidence, project, _config(project, ["src/payments/**"]), 25)
    finally:
        Path.glob = original_glob
    assert ctx["targets"] and ctx["targets"][0]["file"] == nested


def test_cli_imprime_json_e_valida_top():
    evidence, project = _dirs()
    ok = subprocess.run([sys.executable, str(SCRIPTS / "build_logic_context.py"), str(evidence), str(project)],
                        capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    assert json.loads(ok.stdout)["targets"] == []
    bad = subprocess.run([sys.executable, str(SCRIPTS / "build_logic_context.py"), str(evidence), str(project),
                          "--top=0"], capture_output=True, text=True)
    assert bad.returncode == 1 and "--top" in bad.stderr


if __name__ == "__main__":
    for nome, t in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        t()
        print(f"  ok  {nome}")
    print("\nok")

#!/usr/bin/env python3
"""Self-check for build_sarif.py. `python3 tests/test_build_sarif.py`, exit 0 = ok."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import build_sarif  # noqa: E402


def _finding(**overrides):
    base = {
        "id": "F-001",
        "severity": "high",
        "category": "security",
        "file": "src/routes.py",
        "line": 42,
        "impact": "Rota sem autorização.",
        "recommendation": "Adicionar @requireAuth.",
        "status": "open",
        "verification_status": "confirmed",
    }
    base.update(overrides)
    return base


def _results(findings):
    return build_sarif.build_sarif(findings)["runs"][0]["results"]


def test_achado_vira_alerta_com_local_e_severidade():
    [result] = _results([_finding()])
    location = result["locations"][0]["physicalLocation"]

    assert result["level"] == "error", "high tem que bloquear, não avisar"
    assert location["artifactLocation"]["uri"] == "src/routes.py"
    assert location["region"]["startLine"] == 42
    assert result["properties"]["security-severity"] == "7.5", \
        "sem security-severity o GitHub joga tudo no mesmo balde"


def test_achado_refutado_nao_vira_alerta():
    refutado = _finding(id="F-002", refutation={"verdict": "refuted", "by": "wbqa-refuter",
                                                "argument": "o router pai já autentica"})
    assert _results([_finding(), refutado]) == _results([_finding()]), \
        "achado que a própria avaliação derrubou não pode paginar ninguém"


def test_achado_retirado_nao_vira_alerta():
    assert _results([_finding(status="withdrawn")]) == []


def test_path_windows_vira_uri_posix():
    [result] = _results([_finding(file="src\\auth\\routes.py")])
    uri = result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    assert uri == "src/auth/routes.py", "o GitHub não resolve backslash como separador"


def test_line_ausente_nao_quebra_o_sarif():
    # `line: null` é honesto em achado estático de granularidade de arquivo — mas
    # o SARIF exige uma região, e 1 é o único placeholder legal ali.
    [result] = _results([_finding(line=None)])
    assert result["locations"][0]["physicalLocation"]["region"]["startLine"] == 1


def test_severidades_mapeiam_para_os_tres_niveis():
    niveis = {f["severity"]: r["level"] for f, r in
              ((f, _results([f])[0]) for f in
               (_finding(severity=s) for s in ("critical", "high", "medium", "low", "info")))}
    assert niveis == {"critical": "error", "high": "error", "medium": "warning",
                      "low": "note", "info": "note"}


def _cli(payload) -> dict:
    """Roda main() de ponta a ponta sobre um evidence/<ts>/ de mentira."""
    evidence = Path(tempfile.mkdtemp(prefix="wbqa_sarif_")) / "evidence" / "20260721-080923"
    evidence.mkdir(parents=True)
    (evidence / "redaction_report.json").write_text(
        json.dumps({"safe_to_export": True}), encoding="utf-8")
    (evidence / "findings.json").write_text(json.dumps(payload), encoding="utf-8")
    original = sys.argv
    sys.argv = ["build_sarif.py", str(evidence)]
    try:
        build_sarif.main()
    finally:
        sys.argv = original
    return json.loads((evidence / "findings.sarif").read_text(encoding="utf-8"))


def test_cli_le_o_objeto_canonico_do_write_findings():
    # write_findings.py grava {generated_at, findings:[...]}; exigir lista quebrava a
    # CLI contra o próprio produtor (run 20260721-080923 teve que contornar na mão).
    sarif = _cli({"generated_at": "2026-07-21T11:00:00Z", "findings": [_finding()]})
    assert len(sarif["runs"][0]["results"]) == 1


def test_cli_ainda_le_a_lista_legado():
    sarif = _cli([_finding()])
    assert len(sarif["runs"][0]["results"]) == 1


def test_regras_sao_deduplicadas_por_categoria():
    sarif = build_sarif.build_sarif([_finding(), _finding(id="F-002")])
    rules = sarif["runs"][0]["tool"]["driver"]["rules"]
    assert len(rules) == 1, "duas findings da mesma categoria = uma regra"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

#!/usr/bin/env python3
"""O oráculo da F3.9: regra sem fonte rastreável não entra.

Sem framework: `python3 tests/test_rules_catalog.py`.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import validate_rules_catalog as vrc  # noqa: E402


def _project() -> Path:
    root = Path(tempfile.mkdtemp(prefix="wbqa_rules_"))
    (root / "docs").mkdir()
    (root / "docs" / "precos.md").write_text("Desconto máximo 30%\n", encoding="utf-8")
    return root


def _rule(**extra) -> dict:
    rule = {"id": "BR-001", "statement": "Desconto nunca excede 30%",
            "source_kind": "doc", "source_path": "docs/precos.md", "source_line": 1}
    rule.update(extra)
    return rule


def test_catalogo_valido_nao_tem_violacao():
    assert vrc.catalog_violations({"rules": [_rule()]}, _project()) == []


def test_regra_de_config_cita_o_arquivo_de_config():
    root = _project()
    ok = _rule(id="BR-002", source_kind="config", source_path="wbqa.config.json", source_line=None)
    assert vrc.catalog_violations({"rules": [ok]}, root) == []
    ruim = _rule(id="BR-003", source_kind="config", source_path="docs/precos.md")
    assert any("config rules must cite" in v for v in vrc.catalog_violations({"rules": [ruim]}, root))


def test_violacoes_estruturais():
    root = _project()
    assert vrc.catalog_violations({"regras": []}, root) == ["rules: catalog must be an object with a 'rules' list"]
    casos = {
        "id": _rule(id=""),
        "statement": _rule(statement="  "),
        "source_kind": _rule(source_kind="palpite"),
        "source_path": _rule(source_path="docs/nao-existe.md"),
        "source_line": _rule(source_line=True),
    }
    for campo, regra in casos.items():
        violacoes = vrc.catalog_violations({"rules": [regra]}, root)
        assert any(f"rules[0].{campo}" in v for v in violacoes), f"{campo}: {violacoes}"


def test_source_path_nao_escapa_da_raiz():
    violacoes = vrc.catalog_violations({"rules": [_rule(source_path="../fora.md")]}, _project())
    assert any("escapes project root" in v for v in violacoes), violacoes


def test_id_duplicado():
    violacoes = vrc.catalog_violations({"rules": [_rule(), _rule()]}, _project())
    assert any("duplicate id 'BR-001'" in v for v in violacoes)


def _finding(**logic) -> dict:
    return {"id": "WBQA-L01", "logic": logic}


def test_rule_violation_sem_catalogo_e_recusado():
    viol = vrc.rule_ref_violations([_finding(kind="rule_violation", rule_ref="BR-001",
                                             oracle_provenance="doc")], None)
    assert viol and viol[0]["field"] == "logic.rule_ref"


def test_rule_ref_inexistente_e_proveniencia_divergente():
    catalogo = {"rules": [_rule()]}
    inexistente = vrc.rule_ref_violations(
        [_finding(kind="rule_violation", rule_ref="BR-999", oracle_provenance="doc")], catalogo)
    assert "não existe" in inexistente[0]["reason"]
    divergente = vrc.rule_ref_violations(
        [_finding(kind="rule_violation", rule_ref="BR-001", oracle_provenance="config")], catalogo)
    assert divergente[0]["field"] == "logic.oracle_provenance"


def test_referencia_correta_e_lacuna_sem_regra_passam():
    catalogo = {"rules": [_rule()]}
    ok = [_finding(kind="rule_violation", rule_ref="BR-001", oracle_provenance="doc"),
          _finding(kind="logic_gap", oracle_provenance="none"),
          {"id": "WBQA-002"}]
    assert vrc.rule_ref_violations(ok, catalogo) == []
    assert vrc.rule_ref_violations([_finding(kind="logic_gap", oracle_provenance="none")], None) == []


def test_cli():
    root = _project()
    evidence = Path(tempfile.mkdtemp(prefix="wbqa_ev_"))
    (evidence / "rules_catalog.json").write_text(json.dumps({"rules": [_rule()]}), encoding="utf-8")
    ok = subprocess.run([sys.executable, str(SCRIPTS / "validate_rules_catalog.py"), str(evidence), str(root)],
                        capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    assert json.loads(ok.stdout)["rules_by_source"]["doc"] == 1
    (evidence / "rules_catalog.json").write_text(json.dumps({"rules": [_rule(source_kind="x")]}), encoding="utf-8")
    bad = subprocess.run([sys.executable, str(SCRIPTS / "validate_rules_catalog.py"), str(evidence), str(root)],
                         capture_output=True, text=True)
    assert bad.returncode == 1 and "source_kind" in bad.stderr


if __name__ == "__main__":
    for nome, t in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        t()
        print(f"  ok  {nome}")
    print("\nok")

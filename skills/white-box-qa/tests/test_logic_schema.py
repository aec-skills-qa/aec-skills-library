#!/usr/bin/env python3
"""Bloco `logic` (F3.9): "viola a regra X" só com oráculo escrito pelo time.

Sem framework: `python3 tests/test_logic_schema.py`.
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import validate_report_schema as schema  # noqa: E402
import write_findings  # noqa: E402


def _base(**extra) -> dict:
    finding = {
        "id": "WBQA-L01", "severity": "medium", "category": "business-logic",
        "file": "src/pricing.py", "line": 10, "evidence": "if pct > 30:",
        "impact": "desconto de 30% recusado", "root_cause_hypothesis": "limite exclusivo",
        "recommendation": "usar >=", "false_positive_risk": "low", "status": "open",
        "source": "wbqa-logic", "verification_status": "unverified",
        "why_not_fully_verified": "análise por leitura",
    }
    finding.update(extra)
    return finding


def _logic_viols(finding: dict) -> list[dict]:
    return [v for v in schema.finding_violations(finding) if str(v.get("field", "")).startswith("logic")]


def test_sem_bloco_logic_e_valido():
    assert _logic_viols(_base()) == []


def test_bloco_valido_de_cada_tipo():
    casos = [
        {"axis": "L3", "kind": "rule_violation", "rule_ref": "BR-001", "oracle_provenance": "doc",
         "signals": ["coverage_uncovered", "mutation_survivor"]},
        {"axis": "L7", "kind": "internal_inconsistency", "oracle_provenance": "code"},
        {"axis": "L2", "kind": "logic_gap", "oracle_provenance": "none"},
    ]
    for logic in casos:
        assert _logic_viols(_base(logic=logic)) == [], logic


def test_enums_e_forma():
    assert _logic_viols(_base(logic="L3"))[0]["field"] == "logic"
    ruins = {"logic.axis": {"axis": "L9", "kind": "logic_gap", "oracle_provenance": "none"},
             "logic.kind": {"axis": "L1", "kind": "palpite", "oracle_provenance": "none"},
             "logic.oracle_provenance": {"axis": "L1", "kind": "internal_inconsistency", "oracle_provenance": "chute"},
             "logic.signals": {"axis": "L1", "kind": "logic_gap", "oracle_provenance": "none", "signals": ["x", {}]}}
    for campo, logic in ruins.items():
        assert any(v["field"] == campo for v in _logic_viols(_base(logic=logic))), campo


def test_rule_violation_exige_rule_ref_e_oraculo_externo():
    sem_ref = _logic_viols(_base(logic={"axis": "L3", "kind": "rule_violation", "oracle_provenance": "doc"}))
    assert any(v["field"] == "logic.rule_ref" for v in sem_ref)
    oraculo_interno = _logic_viols(_base(logic={"axis": "L3", "kind": "rule_violation",
                                                "rule_ref": "BR-001", "oracle_provenance": "code"}))
    assert any(v["field"] == "logic.oracle_provenance" for v in oraculo_interno)


def test_logic_gap_exige_proveniencia_none():
    viols = _logic_viols(_base(logic={"axis": "L4", "kind": "logic_gap", "oracle_provenance": "doc"}))
    assert any(v["field"] == "logic.oracle_provenance" for v in viols)


def _rule_violation() -> dict:
    return _base(logic={"axis": "L3", "kind": "rule_violation", "rule_ref": "BR-001", "oracle_provenance": "doc"})


def test_writer_recusa_rule_violation_sem_catalogo():
    evidence = Path(tempfile.mkdtemp(prefix="wbqa_ev_"))
    assert write_findings._rule_ref_violations([_rule_violation()], evidence)


def test_writer_aceita_referencia_catalogada():
    evidence = Path(tempfile.mkdtemp(prefix="wbqa_ev_"))
    (evidence / "rules_catalog.json").write_text(json.dumps({"rules": [
        {"id": "BR-001", "statement": "s", "source_kind": "doc", "source_path": "docs/a.md"}]}), encoding="utf-8")
    assert write_findings._rule_ref_violations([_rule_violation()], evidence) == []


def test_writer_catalogo_ilegivel_so_bloqueia_quem_cita_regra():
    evidence = Path(tempfile.mkdtemp(prefix="wbqa_ev_"))
    (evidence / "rules_catalog.json").write_text("{quebrado", encoding="utf-8")
    assert write_findings._rule_ref_violations([_base()], evidence) == []
    assert write_findings._rule_ref_violations([_rule_violation()], evidence)


def test_writer_recusa_regra_cujo_source_path_nao_existe_no_disco():
    """I4: rule_ref resolve por id, mas o próprio catálogo é intraçável — o gate
    de write_findings tem que pegar isso, não só o validador CLI separado."""
    project_root = Path(tempfile.mkdtemp(prefix="wbqa_proj_"))
    evidence = Path(tempfile.mkdtemp(prefix="wbqa_ev_"))
    (evidence / "metadata.json").write_text(json.dumps({"project_path": str(project_root)}),
                                             encoding="utf-8")
    (evidence / "rules_catalog.json").write_text(json.dumps({"rules": [
        {"id": "BR-001", "statement": "s", "source_kind": "doc",
         "source_path": "docs/nao-existe.md"}]}), encoding="utf-8")
    assert write_findings._rule_ref_violations([_rule_violation()], evidence)


if __name__ == "__main__":
    for nome, t in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        t()
        print(f"  ok  {nome}")
    print("\nok")

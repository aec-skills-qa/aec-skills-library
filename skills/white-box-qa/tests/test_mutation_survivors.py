#!/usr/bin/env python3
"""Sobreviventes de mutação com local — o sinal que a F3.9 e a F3.6 usam.

Sem framework: `python3 tests/test_mutation_survivors.py`.
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import parse_mutation as pm  # noqa: E402


def _write(name: str, content: str) -> Path:
    path = Path(tempfile.mkdtemp(prefix="wbqa_mut_")) / name
    path.write_text(content, encoding="utf-8")
    return path


def _mutant(status: str, line: int, mutator: str = "ConditionalExpression") -> dict:
    return {"status": status, "mutatorName": mutator,
            "location": {"start": {"line": line, "column": 3}}}


def test_stryker_guarda_local_dos_sobreviventes():
    report = {"files": {"src/pricing.js": {"mutants": [
        _mutant("Survived", 18, "EqualityOperator"), _mutant("Killed", 20)]}}}
    result = pm.parse_report(_write("mutation.json", json.dumps(report)))
    assert result["survived"] == 1
    assert result["survivors"] == [{"file": "src/pricing.js", "line": 18, "mutator": "EqualityOperator"}]
    assert result["survivors_truncated"] is False


def test_stryker_caminho_rapido_metrics_tambem_traz_sobreviventes():
    report = {"metrics": {"mutationScore": 50.0},
              "files": {"a.js": {"mutants": [_mutant("Survived", 3)]}}}
    result = pm.parse_report(_write("mutation.json", json.dumps(report)))
    assert result["score_pct"] == 50.0
    assert result["survivors"] == [{"file": "a.js", "line": 3, "mutator": "ConditionalExpression"}]


def test_stryker_location_malformada_nao_derruba():
    report = {"files": {"a.js": {"mutants": [{"status": "Survived", "location": "x"}]}}}
    result = pm.parse_report(_write("mutation.json", json.dumps(report)))
    assert result["survivors"] == [{"file": "a.js", "line": None, "mutator": None}]


def test_pit_guarda_local_dos_sobreviventes():
    xml = (
        "<mutations>"
        "<mutation detected='false' status='SURVIVED'><sourceFile>Pricing.java</sourceFile>"
        "<mutatedClass>com.acme.Pricing</mutatedClass><lineNumber>42</lineNumber>"
        "<mutator>org.pitest.ConditionalsBoundaryMutator</mutator></mutation>"
        "<mutation detected='true' status='KILLED'><sourceFile>Pricing.java</sourceFile>"
        "<lineNumber>50</lineNumber><mutator>M</mutator></mutation>"
        "</mutations>"
    )
    result = pm.parse_report(_write("mutations.xml", xml))
    assert result["survivors"] == [{"file": "Pricing.java", "line": 42,
                                    "mutator": "org.pitest.ConditionalsBoundaryMutator",
                                    "class": "com.acme.Pricing"}]


def test_pit_com_doctype_continua_recusado():
    xml = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e "boom">]><mutations/>'
    result = pm.parse_report(_write("mutations.xml", xml))
    assert result["limitation"] is not None
    assert result["survivors"] is None


def test_mutmut_nao_tem_local():
    result = pm.parse_report(_write("mutmut.json", json.dumps({"killed": 3, "survived": 1})))
    assert result["survivors"] is None
    assert result["survivors_truncated"] is False


def test_truncamento_em_max_survivors():
    mutants = [_mutant("Survived", n) for n in range(1, pm.MAX_SURVIVORS + 6)]
    result = pm.parse_report(_write("mutation.json", json.dumps({"files": {"a.js": {"mutants": mutants}}})))
    assert len(result["survivors"]) == pm.MAX_SURVIVORS
    assert result["survivors_truncated"] is True


if __name__ == "__main__":
    for nome, t in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        t()
        print(f"  ok  {nome}")
    print("\nok")

#!/usr/bin/env python3
"""§20 Regras e Lógica: resultado da F3.9 no relatório, com o aviso de oráculo.

Sem framework: `python3 tests/test_logic_report.py`.
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import _report_data as rdata  # noqa: E402
import _report_managerial as rman  # noqa: E402
import _report_model as rmodel  # noqa: E402
import _report_sections as rsec  # noqa: E402
from _report_render_common import NOT_ASSESSED  # noqa: E402

VALIDATION = {"rules_total": 2, "rules_by_source": {"config": 0, "doc": 1, "test": 1, "code": 0},
              "targets_analyzed": 3, "axis_counts": {"L3": {"candidates": 2, "confirmed": 1, "discarded": 1}},
              "untested_files": ["src/refunds.py"], "external_oracle": True, "limitations": []}
CATALOG = {"rules": [{"id": "BR-001", "statement": "Desconto ≤ 30%", "source_kind": "doc",
                      "source_path": "docs/precos.md"}]}


def _data(**extra) -> dict:
    data = {"findings": [{"id": "WBQA-L01", "severity": "high", "source": "wbqa-logic"},
                         {"id": "WBQA-002", "severity": "low", "source": "wbqa-sweep"}],
            "logic_validation": VALIDATION, "rules_catalog": CATALOG}
    data.update(extra)
    return data


def test_postura_avaliada():
    lp = rmodel._logic_posture(_data())
    assert lp["assessed"] is True and lp["external_oracle"] is True
    assert [a["axis"] for a in lp["axes"]] == [f"L{n}" for n in range(1, 9)]
    assert lp["axes"][2]["confirmed"] == 1 and lp["axes"][0]["candidates"] == 0
    assert lp["rules"] == [{"id": "BR-001", "statement": "Desconto ≤ 30%", "source": "doc: docs/precos.md"}]
    assert lp["findings_by_severity"] == {"high": 1}


def test_postura_nao_avaliada():
    lp = rmodel._logic_posture(_data(logic_validation=None, rules_catalog=None))
    assert lp["assessed"] is False and lp["axes"] == []


def test_secao_20_registrada_e_renderiza_os_dois_estados():
    assert rsec.SECTION_TITLES[19] == "20 Regras e Lógica de Negócio"
    assert rsec.SECTIONS[-1] is rsec.s20_logic
    assert rsec.s20_logic({"logic_posture": rmodel._logic_posture(_data())})
    assert rsec.s20_logic({"logic_posture": rmodel._logic_posture(_data(logic_validation=None))})
    sem_oraculo = dict(VALIDATION, external_oracle=False)
    assert rsec.s20_logic({"logic_posture": rmodel._logic_posture(_data(logic_validation=sem_oraculo))})


def test_resumo_gerencial():
    rows = rman._logic_summary_rows({"logic_posture": rmodel._logic_posture(_data())})
    # rules_total vem do rules_catalog.json (1 regra), não do VALIDATION self-declared (2).
    assert rows[0] == ["Regras de negócio catalogadas", "1"]
    assert rows[1] == ["Achados de lógica", "high: 1"]
    assert rows[2][1] == "sim"
    nao = rman._logic_summary_rows({"logic_posture": rmodel._logic_posture(_data(logic_validation=None))})
    assert nao == [["Validação de regras e lógica", NOT_ASSESSED]]


def test_postura_deriva_do_catalogo_nao_do_self_declared():
    """logic_validation.json e rules_catalog.json divergem — o catálogo manda."""
    validation_divergente = {**VALIDATION, "rules_total": 99,
                             "rules_by_source": {"config": 0, "doc": 0, "test": 0, "code": 99},
                             "external_oracle": False}
    catalogo_real = {"rules": [
        {"id": "BR-001", "statement": "Desconto ≤ 30%", "source_kind": "doc", "source_path": "docs/precos.md"},
        {"id": "BR-002", "statement": "Frete grátis acima de R$200", "source_kind": "config",
         "source_path": "wbqa.config.json"},
    ]}
    lp = rmodel._logic_posture(_data(logic_validation=validation_divergente, rules_catalog=catalogo_real))
    assert lp["rules_total"] == 2
    assert lp["rules_by_source"] == {"config": 1, "doc": 1, "test": 0, "code": 0}
    assert lp["external_oracle"] is True


def test_collect_carrega_artefatos_da_f39():
    evidence = Path(tempfile.mkdtemp(prefix="wbqa_ev_"))
    (evidence / "logic_validation.json").write_text(json.dumps(VALIDATION), encoding="utf-8")
    (evidence / "rules_catalog.json").write_text(json.dumps(CATALOG), encoding="utf-8")
    data = rdata.collect(evidence)
    assert data["logic_validation"]["rules_total"] == 2
    assert data["rules_catalog"]["rules"][0]["id"] == "BR-001"
    assert "logic_validation.json" in data["present_artifacts"]


if __name__ == "__main__":
    for nome, t in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        t()
        print(f"  ok  {nome}")
    print("\nok")

#!/usr/bin/env python3
"""Self-check da seção §19 Postura de Dependências (F3.8)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _report_managerial as rman  # noqa: E402
import _report_model as rm         # noqa: E402
import _report_render_common as rc  # noqa: E402
import _report_sections as rs      # noqa: E402


_POSTURE = {"tier": "t2-osv-api",
            "summary": {"total": 3, "vulnerable": 1, "outdated": 1,
                        "outdated_assessed": True},
            "table": [
                {"ecosystem": "npm", "name": "foo", "installed_version": "1.0.0",
                 "latest": "1.2.3", "direct": True, "vulns": ["GHSA-x"]},
                {"ecosystem": "npm", "name": "bar", "installed_version": "2.0.0",
                 "latest": "3.0.0", "direct": False, "vulns": []},
                {"ecosystem": "pip", "name": "baz", "installed_version": "9.9.9",
                 "latest": None, "direct": True, "vulns": []},
            ]}

# Postura sem `outdated_assessed` (nenhum latest_of foi injetado no audit()) —
# I2: "defasada" precisa render "não avaliada", nunca um 0 que não foi checado.
_POSTURE_NOT_ASSESSED = {"tier": "t3-offline-snapshot",
                         "summary": {"total": 1, "vulnerable": 0, "outdated": 0},
                         "table": [
                             {"ecosystem": "pip", "name": "flask",
                              "installed_version": "1.0.0", "latest": None,
                              "direct": True, "vulns": []},
                         ]}


def test_model_builds_dependency_posture():
    model = rm.build_technical_model({"dependency_audit": _POSTURE, "findings": []})
    dp = model["dependency_posture"]
    assert dp["summary"]["vulnerable"] == 1
    assert dp["online"] is True                 # tier t2/t1 => deps saíram
    assert len(dp["rows"]) == 3


def test_model_absent_posture_is_empty_not_crash():
    model = rm.build_technical_model({"findings": []})
    assert model["dependency_posture"]["rows"] == []


def test_section_renders_without_crash():
    model = rm.build_technical_model({"dependency_audit": _POSTURE, "findings": []})
    flows = rs.s19_dependencies(model)
    assert isinstance(flows, list) and flows  # produz flowables


def test_title_registered():
    assert any("Dependências" in t for t in rs.SECTION_TITLES)


def test_outdated_not_assessed_renders_as_not_assessed_not_zero():
    """I2: sem outdated_assessed, a postura mostra 'não avaliada', não 0/'—'."""
    model = rm.build_technical_model({"dependency_audit": _POSTURE_NOT_ASSESSED,
                                       "findings": []})
    dp = model["dependency_posture"]
    assert dp["outdated_assessed"] is False
    assert dp["rows"][0]["latest"] == rc.NOT_ASSESSED
    flows = rs.s19_dependencies(model)
    assert isinstance(flows, list) and flows


def test_outdated_assessed_still_renders_the_count():
    """A seam segue funcionando quando outdated_assessed é True (não regride)."""
    model = rm.build_technical_model({"dependency_audit": _POSTURE, "findings": []})
    dp = model["dependency_posture"]
    assert dp["outdated_assessed"] is True
    assert dp["rows"][1]["latest"] == "3.0.0"  # bar segue mostrando o latest real


def test_managerial_model_carries_dependency_posture():
    model = rm.build_managerial_model({"dependency_audit": _POSTURE, "findings": []})
    assert model["dependency_posture"]["summary"]["vulnerable"] == 1


def test_managerial_section_renders_dependency_summary():
    """I4: §2 do gerencial mostra o resumo de dependências (spec §8), sem tabela."""
    model = rm.build_managerial_model({"dependency_audit": _POSTURE, "findings": []})
    flows = rman.m02_conclusions(model)
    assert isinstance(flows, list) and flows
    rows = rman._dependency_summary_rows(model)
    assert ["Dependências analisadas", "3"] in rows
    assert ["Vulneráveis", "1"] in rows
    assert ["Defasadas", "1"] in rows


def test_managerial_section_marks_dependency_not_assessed():
    model = rm.build_managerial_model({"dependency_audit": _POSTURE_NOT_ASSESSED,
                                        "findings": []})
    rows = rman._dependency_summary_rows(model)
    assert ["Defasadas", rc.NOT_ASSESSED] in rows


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

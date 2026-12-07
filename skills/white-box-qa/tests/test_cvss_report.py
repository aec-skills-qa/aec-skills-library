#!/usr/bin/env python3
"""Self-check do CVSS por achado na secao 12 (Achados Tecnicos) do report (P4).

Sem framework: `python3 tests/test_cvss_report.py`. Exit 0 = tudo passa.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _report_flowables as fl  # noqa: E402
import _report_model as rm  # noqa: E402
import _report_sections as rs  # noqa: E402


def _finding(**over):
    base = {
        "id": "F-001", "severity": "high", "category": "security",
        "file": "src/app.py", "line": 42, "evidence": "x = 1",
        "impact": "algo", "recommendation": "z",
        "false_positive_risk": "low", "status": "open", "source": "bandit",
        "verification_status": "partially_verified",
    }
    base.update(over)
    return base


def _card_text(card: dict) -> str:
    table = fl.finding_card(card)
    return " ".join(cell.text for row in table._cellvalues for cell in row)


def test_finding_card_propagates_cvss_fields():
    card = rm._finding_card(_finding(cvss_score=9.8,
                                      cvss_vector="CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"))
    assert card["cvss_score"] == 9.8
    assert card["cvss_vector"] == "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"


def test_render_shows_score_and_vector_when_both_present():
    card = rm._finding_card(_finding(cvss_score=9.8,
                                      cvss_vector="CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"))
    text = _card_text(card)
    assert "CVSS" in text
    assert "9.8" in text
    assert "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H" in text


def test_render_shows_only_score_when_vector_absent():
    card = rm._finding_card(_finding(cvss_score=7.5))
    text = _card_text(card)
    assert "CVSS" in text
    assert "7.5" in text


def test_render_shows_zero_score_not_treated_as_absent():
    # 0.0 is falsy: guards on `if cvss_score` (instead of `is not None`)
    # would silently drop this line. Pin the correct behavior.
    card = rm._finding_card(_finding(cvss_score=0.0))
    text = _card_text(card)
    assert "CVSS" in text
    assert "0.0" in text


def test_render_shows_only_vector_when_score_absent():
    card = rm._finding_card(_finding(cvss_vector="CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"))
    text = _card_text(card)
    assert "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H" in text


def test_render_omits_cvss_line_when_absent():
    card = rm._finding_card(_finding())
    text = _card_text(card)
    assert "CVSS" not in text


def test_s12_findings_renders_without_breaking():
    model = {"finding_cards": [
        rm._finding_card(_finding(cvss_score=9.8,
                                   cvss_vector="CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H")),
        rm._finding_card(_finding(id="F-002")),
    ]}
    flows = rs.s12_findings(model)
    assert len(flows) > 0


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

#!/usr/bin/env python3
"""Self-check dos achados de manutenibilidade (P3).

Sem framework: `python3 tests/test_maintainability_findings.py`. Exit 0 = tudo passa.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import maintainability_findings as mf   # noqa: E402
import validate_report_schema as schema  # noqa: E402

TH = {"max_method_nloc": 60, "max_function_ccn": 15}


def _complexity(*funcs) -> dict:
    return {"functions": list(funcs), "source_file": "complexity.csv", "limitation": None}


def _fn(name, ccn, nloc, file="src/app.py") -> dict:
    return {"function": name, "ccn": ccn, "nloc": nloc, "file": file}


def test_clean_function_no_finding():
    fs = mf.maintainability_findings(_complexity(_fn("ok", 3, 20)), TH)
    assert fs == []


def test_long_method_flagged():
    fs = mf.maintainability_findings(_complexity(_fn("big", 4, 72)), TH)
    assert len(fs) == 1
    f = fs[0]
    assert f["category"] == "maintainability" and f["finding_type"] == "informational"
    assert f["severity"] == "low" and "72" in f["evidence"]


def test_high_complexity_flagged():
    fs = mf.maintainability_findings(_complexity(_fn("hairy", 22, 30)), TH)
    assert len(fs) == 1 and "22" in fs[0]["evidence"]


def test_both_smells_on_one_function_yield_two():
    fs = mf.maintainability_findings(_complexity(_fn("monster", 22, 72)), TH)
    assert len(fs) == 2
    assert {f["evidence"].split(":")[0] for f in fs} == {"long-method", "high-complexity"}


def test_findings_pass_schema():
    fs = mf.maintainability_findings(_complexity(_fn("monster", 22, 72)), TH)
    assert schema.validate(fs) == [], schema.validate(fs)


def test_ids_unique():
    fs = mf.maintainability_findings(
        _complexity(_fn("a", 22, 72), _fn("b", 40, 90)), TH)
    assert len({f["id"] for f in fs}) == len(fs)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

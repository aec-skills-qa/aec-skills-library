#!/usr/bin/env python3
"""coverage.cobertura.xml (coverlet) deve resolver para o parser Cobertura."""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import _coverage_parsers as cov  # noqa: E402
import normalize_coverage  # noqa: E402

COBERTURA = (
    '<?xml version="1.0"?>\n'
    '<coverage line-rate="0.75" lines-covered="3" lines-valid="4" '
    'branch-rate="0.5"><packages/></coverage>\n'
)


def test_coverlet_filename_mapeado_para_cobertura():
    assert cov._PARSERS["coverage.cobertura.xml"] is cov._from_cobertura


def test_coverlet_report_parseia():
    tmp = Path(tempfile.mkdtemp(prefix="wbqa_cov_")) / "coverage.cobertura.xml"
    tmp.write_text(COBERTURA, encoding="utf-8")
    result = cov._extract(tmp)
    assert result is not None
    assert result["coverage_pct"] == 75.0


def test_dotnet_coverage_resolve_end_to_end():
    # O parser está mapeado em _PARSERS desde a Task 2, mas normalize_coverage
    # descobre o relatório via COVERAGE_FILES.get(stack, []) — sem entrada "dotnet"
    # nessa tabela, _find_report nunca acha coverage.cobertura.xml e a normalização
    # degrada sempre para "no coverage report found", mesmo com o arquivo presente.
    project_root = Path(tempfile.mkdtemp(prefix="wbqa_dotnet_e2e_"))
    (project_root / "coverage.cobertura.xml").write_text(COBERTURA, encoding="utf-8")
    evidence_dir = project_root / "evidence" / "20260101-000000"
    evidence_dir.mkdir(parents=True)

    result = normalize_coverage.build_result(evidence_dir, "dotnet")

    assert result["limitation"] is None, result["limitation"]
    assert result["coverage_pct"] == 75.0


if __name__ == "__main__":
    for nome, t in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        t()
        print(f"  ok  {nome}")
    print("\nok")

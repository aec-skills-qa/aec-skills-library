#!/usr/bin/env python3
"""Self-check da contagem por eixo no sweep.md.

Sem framework: `python3 tests/test_sweep_counts.py`. Exit 0 = tudo passa.

O mesmo repo rodou 20260721-080923 (12 achados) e 20260721-104409 (8 achados), com
`eslint.ignoreDuringBuilds` numa e não na outra. Sem contagem declarada por eixo,
eixo não varrido e eixo varrido sem achado ficam idênticos no relatório.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import validate_sweep_counts as vsc  # noqa: E402


def _sweep_completo() -> str:
    linhas = ["# Sweep", "", "| Eixo | Candidatos | Confirmados |", "|---|---|---|"]
    linhas += [f"| S{n} | 0 | 0 |" for n in range(1, 15)]
    return "\n".join(linhas) + "\n"


def test_sweep_com_os_quatorze_eixos_passa():
    assert vsc.missing_axes(_sweep_completo()) == []


def test_eixo_ausente_e_reportado():
    parcial = _sweep_completo().replace("| S7 | 0 | 0 |\n", "")
    assert vsc.missing_axes(parcial) == ["S7"]


def test_varios_eixos_ausentes_saem_em_ordem():
    parcial = _sweep_completo().replace("| S3 | 0 | 0 |\n", "").replace("| S13 | 0 | 0 |\n", "")
    assert vsc.missing_axes(parcial) == ["S3", "S13"]


def test_sweep_vazio_reporta_os_quatorze():
    assert len(vsc.missing_axes("")) == 14


def test_s1_nao_conta_como_s14():
    # Prefixo não pode casar: S1 presente e S14 ausente tem que acusar S14.
    linhas = ["| S%d | 0 | 0 |" % n for n in range(1, 14)]
    assert vsc.missing_axes("\n".join(linhas)) == ["S14"]


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

#!/usr/bin/env python3
"""Exige que a F3.5 declare, por eixo, quantos candidatos ela viu.

Eixo não varrido e eixo varrido sem achado são a mesma coisa num relatório que só
lista achados. O mesmo repositório rodou duas vezes no mesmo dia — 20260721-080923
com 12 achados, 20260721-104409 com 8 — e a diferença ficou invisível. Uma linha
por eixo com a contagem torna a queda visível na próxima run.

Usage:
    python3 validate_sweep_counts.py <sweep_md_path>

Exit: 0 todos os eixos declarados · 1 eixo faltando · 2 caminho inválido.
"""

import re
import sys
from pathlib import Path

AXES: tuple[str, ...] = tuple(f"S{n}" for n in range(1, 15))


def missing_axes(sweep_md: str) -> list[str]:
    """Eixos S1–S14 sem uma linha de contagem no sweep.md, na ordem canônica."""
    return [axis for axis in AXES
            if not re.search(rf"\|\s*{axis}\s*\|", sweep_md)]


def main() -> int:
    """CLI: lê o sweep.md, reporta eixos sem contagem, devolve o exit code."""
    if len(sys.argv) != 2:
        print("uso: validate_sweep_counts.py <sweep_md_path>", file=sys.stderr)
        return 2
    path = Path(sys.argv[1])
    if not path.is_file():
        print(f"error: not a file: {path}", file=sys.stderr)
        return 2
    missing = missing_axes(path.read_text(encoding="utf-8", errors="replace"))
    for axis in missing:
        print(f"SWEEP: eixo {axis} sem contagem declarada", file=sys.stderr)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())

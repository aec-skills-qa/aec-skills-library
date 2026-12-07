#!/usr/bin/env python3
"""CI exit-code contract for the assessment verdict (PR-8).

Contrato:
    0  — GO
   10  — GO com ressalvas (existe `high`)
   20  — NO-GO (existe `critical`)
    2  — erro interno (findings ilegível/inválido)

O veredito **não é recalculado aqui**. Ele é importado de ``_report_model``, o mesmo
módulo que os PDFs usam. Duas implementações da mesma regra é pior que nenhuma: elas
não divergem no dia em que você escreve a segunda, divergem seis meses depois, quando
alguém muda o tratamento de ``residual_severity`` num lado só. Aí o pipeline diz GO e
o PDF entregue ao PO diz NO-GO — sobre exatamente os mesmos achados.

Se você precisar mudar a regra do veredito, mude em ``_report_model._verdict``. Este
arquivo só traduz o rótulo em exit code.

Usage:
    python3 ci_exit.py <findings.json>
"""

import json
import sys
from pathlib import Path
from typing import Any

from _report_model import _verdict, _verdict_counts

ERROR_EXIT = 2

# O único mapeamento que este módulo possui: rótulo canônico -> exit code.
VERDICT_EXIT_CODES: dict[str, int] = {
    "GO": 0,
    "GO com ressalvas": 10,
    "NO-GO": 20,
}


def verdict_for(findings: list[dict[str, Any]]) -> tuple[int, str, dict[str, int]]:
    """Exit code, label and counts — all derived from the report's own verdict."""
    counts = _verdict_counts(findings)
    label, _color = _verdict(counts)
    if label not in VERDICT_EXIT_CODES:
        raise KeyError(
            f"veredito desconhecido: {label!r}. _report_model._verdict passou a "
            f"devolver um rótulo que este contrato não mapeia — atualize "
            f"VERDICT_EXIT_CODES antes que o pipeline mascare o resultado."
        )
    return VERDICT_EXIT_CODES[label], label, counts


def _load_findings(path: Path) -> list[dict[str, Any]]:
    """Load findings.json; a broken file is exit 2, never a silent GO."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"error: cannot read {path}: {exc}\n")
        sys.exit(ERROR_EXIT)
    findings = payload.get("findings")
    if not isinstance(findings, list):
        sys.stderr.write(f"error: 'findings' must be a list in {path}\n")
        sys.exit(ERROR_EXIT)
    return findings


def main() -> None:
    """Entry point: findings in, verdict on stdout, verdict as the exit code."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: ci_exit.py <findings.json>\n")
        sys.exit(ERROR_EXIT)
    path = Path(sys.argv[1]).resolve()
    if not path.is_file():
        sys.stderr.write(f"error: not a file: {path}\n")
        sys.exit(ERROR_EXIT)
    try:
        code, label, counts = verdict_for(_load_findings(path))
    except KeyError as exc:
        sys.stderr.write(f"fatal: {exc}\n")
        sys.exit(ERROR_EXIT)
    sys.stdout.write(f"Veredito: {label}\n")
    sys.stdout.write(
        f"critical={counts['critical']} high={counts['high']} medium={counts['medium']} "
        f"low={counts['low']} info={counts['info']}\n"
    )
    sys.exit(code)


if __name__ == "__main__":
    main()

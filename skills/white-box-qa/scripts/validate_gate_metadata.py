#!/usr/bin/env python3
"""Valida os campos de calibragem que o gate F2 declara ter resolvido.

`repo_kind`, `server_side_authz` e `has_unit_tests` não são metadados decorativos:
são o que calibra a severidade de todo achado que depende de mitigação externa.
`server_side_authz=unknown` significa "nada é mitigado no servidor, default
seguro" e sozinho move achados de medium para high. Aprovar o gate com esses
campos vazios é aprovar sem saber o que se está calibrando — foi o que aconteceu
na run 20260721-135111, que saiu APPROVED com os três em branco.

Usage:
    python3 validate_gate_metadata.py <evidence_dir>

Exit: 0 gate consistente (JSON {"valid": true} no stdout) · 1 violação ou
caminho inválido.
"""

import json
import sys
from pathlib import Path

from _evidence_paths import validate_evidence_dir

REQUIRED_WHEN_APPROVED: tuple[str, ...] = (
    "repo_kind", "server_side_authz", "has_unit_tests")

VALID_AUTHZ: frozenset[str] = frozenset({"true", "false", "unknown"})


def gate_violations(metadata: dict) -> list[dict[str, str]]:
    """Campos de calibragem ausentes, vazios ou inválidos num gate aprovado."""
    if str(metadata.get("f2_gate", "")).upper() != "APPROVED":
        return []
    found: list[dict[str, str]] = []
    for field in REQUIRED_WHEN_APPROVED:
        value = metadata.get(field)
        if value is None or str(value).strip() == "":
            found.append({"field": field,
                          "reason": "campo de calibragem vazio num gate APPROVED"})
    authz = metadata.get("server_side_authz")
    if isinstance(authz, str) and authz.strip() and authz not in VALID_AUTHZ:
        found.append({"field": "server_side_authz",
                      "reason": f"valor inválido {authz!r}; esperado um de "
                                f"{sorted(VALID_AUTHZ)}"})
    return found


def main() -> None:
    """Entry point: lê metadata.json do evidence dir, valida, sai com o código."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: validate_gate_metadata.py <evidence_dir>\n")
        sys.exit(1)
    evidence_dir = validate_evidence_dir(sys.argv[1])
    if evidence_dir is None:
        sys.stderr.write(f"error: not an evidence/<ts>/ directory: {sys.argv[1]}\n")
        sys.exit(1)
    try:
        metadata = json.loads((evidence_dir / "metadata.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"error: cannot read metadata.json: {exc}\n")
        sys.exit(1)
    violations = gate_violations(metadata if isinstance(metadata, dict) else {})
    sys.stdout.write(json.dumps(
        {"valid": not violations, "violations": violations}, indent=2) + "\n")
    sys.exit(0 if not violations else 1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Convert flaky test detection results into schema-compliant findings.

Reads the output of detect_flaky.py and emits findings for each flaky test.
Every finding must pass validate_report_schema.py.

Usage:
    python3 flaky_findings.py <flakiness.json>

Exit: 0 (always)

Output: findings.json on stdout.
"""

import json
import sys
from pathlib import Path
from typing import Any

CATEGORY = "flaky"
SOURCE = "wbqa-flaky"


def _finding(
    fid: str,
    test_id: str,
    passes: int,
    fails: int,
    rate: float,
    commands: list[str]
) -> dict[str, Any]:
    """A flaky test finding with required schema fields."""
    total = passes + fails
    return {
        "id": fid,
        "severity": "medium",
        "category": CATEGORY,
        "finding_type": "risk",
        "file": "unknown",
        "line": None,
        "evidence": (f"Teste '{test_id}' passou {passes}/{total} rodadas "
                     f"(taxa {rate:.0%}); flaky."),
        "impact": (f"Uma teste que oscila entre sucesso e falha é um sinal de "
                   "condição de corrida, estado compartilhado ou dependência "
                   "de tempo. Reduz confiabilidade do teste e oculta regressões "
                   "intermitentes."),
        "root_cause_hypothesis": (f"Acesso não-thread-safe a estado compartilhado, "
                                  "timing flojo, ou dependência de ordem de execução."),
        "recommendation": (f"Rastrear o teste '{test_id}' com isolamento: rodar "
                           "repetidamente em isolamento; se parar de falhar, "
                           "procurar por estado global. Adicionar locks ou "
                           "sincronização."),
        "false_positive_risk": "low",
        "status": "open",
        "source": SOURCE,
        "verification_status": "confirmed",
        "commands_run": commands,
    }


def build_findings(flakiness: dict) -> list[dict[str, Any]]:
    """Convert flakiness detection to findings."""
    limitation = flakiness.get("limitation")

    if limitation:
        # Cannot generate findings when detection is limited
        return []

    findings = []
    flaky_tests = flakiness.get("flaky_tests") or []

    for idx, test in enumerate(flaky_tests, start=1):
        test_id = test.get("test_id", "unknown")
        passes = test.get("passes", 0)
        fails = test.get("fails", 0)
        rate = test.get("rate", 0.0)

        finding = _finding(
            fid=f"FLAKY-{idx:02d}",
            test_id=test_id,
            passes=passes,
            fails=fails,
            rate=rate,
            commands=["python3 scripts/detect_flaky.py <reports...>"],
        )
        findings.append(finding)

    return findings


def _load_flakiness(path: Path) -> dict[str, Any]:
    """Load flakiness JSON; fatal on bad path, empty dict on missing."""
    if not path.is_file():
        return {"limitation": f"flakiness file not found: {path}"}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        return {"limitation": f"failed to read flakiness file: {e}"}


def main() -> None:
    """Entry point: flakiness JSON → findings JSON on stdout."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: flaky_findings.py <flakiness.json>\n")
        sys.exit(0)

    flakiness_path = Path(sys.argv[1]).resolve()
    flakiness = _load_flakiness(flakiness_path)
    findings = build_findings(flakiness)

    output = {
        "findings": findings,
        "generated_at": __import__("datetime").datetime.utcnow().isoformat() + "Z",
    }

    sys.stdout.write(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

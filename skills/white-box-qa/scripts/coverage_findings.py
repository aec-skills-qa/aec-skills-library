#!/usr/bin/env python3
"""Turn coverage and the test census into findings with real severity (PR-4).

Until now the verdict rule ended with "**coverage never enters the verdict**".
Defensible for a *security* verdict; wrong for a *QA* one. A payment module at 0%
coverage should block a release, not become a footnote in the managerial PDF.

This does **not** add a second verdict rule. The rule stays exactly one
(``critical > 0 → NO-GO``…). What changes is that coverage now *produces findings*,
and findings are what the verdict already reads.

The escalation is gated by an explicit human declaration, never by inference —
same principle the F2 gate already follows for architecture:

- ``critical_paths`` **not declared** → we do not know what matters here →
  everything stays ``info``, exactly as before. Silence is not permission to guess.
- declared, and a matching file is at **0%** → ``critical``.
- declared, and a matching file is **below the threshold** → ``high``.

Two findings come from the census (PR-2), because they are the ways a coverage
number lies rather than merely disappoints:

- a **focused** test (``it.only``) does not disable one test, it disables every
  *other* test. The suite reports green having run a fraction of itself. ``high``.
- a test file with **zero assertions** executes code and checks nothing. ``medium``.

``has_unit_tests: false`` (declared at the F2 gate) downgrades *absence-of-coverage*
findings to ``info`` — the team said they do not maintain unit tests, so their
absence is a decision, not a defect. It does **not** downgrade the two above: those
are about tests that exist and are broken.

Findings leave here at their **proposed** severity and without ``refutation``.
``critical``/``high`` therefore fail ``validate_report_schema.py`` at F6 until the
F4.5 refuter has tried to destroy them. That is the intended behavior — this
script cannot vouch for itself.

Usage:
    python3 coverage_findings.py <evidence_dir> <coverage.json> \\
        [--census=<test_census.json>] [--config=<wbqa.config.json>]
"""

import json
import re
import sys
from pathlib import Path
from typing import Optional

from thresholds import load_thresholds

CATEGORY = "coverage"
SOURCE = "wbqa-coverage"


def _glob_to_regex(pattern: str) -> re.Pattern:
    """Compile a ``src/pay/**`` style glob.

    ``**`` crosses directory separators, ``*`` does not — the distinction that
    decides whether ``src/*`` matches ``src/a/b.py``. ``fnmatch`` gets this wrong
    (its ``*`` eats slashes), which would silently widen every critical path.
    """
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def is_critical(path: str, patterns: list[str]) -> bool:
    """True when the file matches any declared critical path."""
    return any(_glob_to_regex(p).search(path) for p in patterns)


def _coverage_severity(pct: Optional[float], threshold: int) -> Optional[str]:
    """Proposed severity for a critical-path file, or None when it is fine."""
    if pct is None:
        return None
    if pct == 0:
        return "critical"
    if pct < threshold:
        return "high"
    return None


def _finding(fid: str, severity: str, file: str, evidence: str, impact: str,
             cause: str, fix: str, commands: list[str]) -> dict:
    """A finding with the fields the schema requires and the proof it demands."""
    informational = severity == "info"
    return {
        "id": fid,
        "severity": severity,
        "category": CATEGORY,
        "finding_type": "informational" if informational else "risk",
        "file": file,
        "line": None,
        "evidence": evidence,
        "impact": impact,
        "root_cause_hypothesis": cause,
        "recommendation": fix,
        "false_positive_risk": "low",
        "status": "open",
        "source": SOURCE,
        "verification_status": "confirmed",
        "verification_method": "derivado de artefato de cobertura/censo medido nesta execução",
        # The proof `confirmed` owes: these numbers came out of a command that ran.
        "commands_run": commands,
    }


def _downgrade(severity: str, has_unit_tests: bool) -> str:
    """A team that declared it keeps no unit tests is not defective for having none."""
    return severity if has_unit_tests else "info"


def _file_findings(coverage: dict, config: dict, threshold: int) -> list[dict]:
    """One finding per critical-path file below target."""
    patterns = config.get("critical_paths") or []
    has_tests = config.get("has_unit_tests", True)
    findings = []
    for entry in coverage.get("files") or []:
        path = entry.get("path", "")
        if not is_critical(path, patterns):
            continue
        pct = entry.get("lines_pct")
        severity = _coverage_severity(pct, threshold)
        if severity is None:
            continue
        findings.append(_finding(
            fid=f"COV-{len(findings) + 1:03d}",
            severity=_downgrade(severity, has_tests),
            file=path,
            evidence=f"cobertura de linhas: {pct}% (meta: {threshold}%)",
            impact=(f"Caminho declarado como crítico com {pct}% de cobertura. "
                    "Uma regressão aqui não é detectada por nenhum teste."),
            cause="Código crítico sem testes que exercitem seus caminhos.",
            fix=f"Cobrir {path} até no mínimo {threshold}% de linhas, priorizando "
                "as funções de maior complexidade (ver hotspots.json).",
            commands=[f"leitura de {coverage.get('source_file') or 'coverage.json'}"],
        ))
    return findings


def _global_finding(coverage: dict, config: dict, threshold: int) -> list[dict]:
    """The informational fallback when nobody declared what is critical.

    Without a declaration we refuse to guess which module matters — so the number
    is reported, and it changes nothing. Declaring ``critical_paths`` is what turns
    coverage into a gate.
    """
    if config.get("critical_paths"):
        return []
    pct = coverage.get("coverage_pct")
    if pct is None or pct >= threshold:
        return []
    return [_finding(
        fid="COV-000",
        severity="info",
        file=".",
        evidence=f"cobertura global: {pct}% (meta: {threshold}%)",
        impact="Cobertura abaixo da meta. Sem `critical_paths` declarado em "
               "wbqa.config.json, não é possível saber qual módulo isso põe em risco — "
               "o achado é informativo e não afeta o veredito.",
        cause="Meta de cobertura não atingida.",
        fix="Declare `critical_paths` no wbqa.config.json para que a cobertura dos "
            "módulos que importam passe a pesar no veredito.",
        commands=[f"leitura de {coverage.get('source_file') or 'coverage.json'}"],
    )]


def _census_findings(census: dict, config: dict) -> list[dict]:
    """The two ways a green suite lies: focused tests and assertion-free files."""
    has_tests = config.get("has_unit_tests", True)
    findings = []
    for hit in census.get("focused") or []:
        findings.append(_finding(
            fid=f"COV-F{len(findings) + 1:02d}",
            severity="high",
            file=hit["file"],
            evidence=f"{hit['marker']} na linha {hit['line']}",
            impact="Um teste focado desliga TODOS os outros da suíte. O pipeline "
                   "passa verde tendo executado uma fração dos testes.",
            cause="`.only`/`fdescribe` esquecido no commit.",
            fix=f"Remover {hit['marker']} de {hit['file']}:{hit['line']} e proibir o "
                "padrão no lint.",
            commands=["python3 scripts/audit_tests.py <project_root>"],
        ))
        findings[-1]["line"] = hit["line"]
    for path in census.get("files_without_assertions") or []:
        findings.append(_finding(
            fid=f"COV-A{len(findings) + 1:02d}",
            severity=_downgrade("medium", has_tests),
            file=path,
            evidence="arquivo declara teste(s) e não contém nenhuma asserção",
            impact="Executa o código e não verifica nada. Infla a cobertura sem "
                   "proteger contra regressão alguma.",
            cause="Teste escrito para 'passar', não para verificar.",
            fix=f"Adicionar asserções a {path} ou removê-lo.",
            commands=["python3 scripts/audit_tests.py <project_root>"],
        ))
    return findings


def build_findings(coverage: dict, census: dict, config: dict, threshold: int) -> list[dict]:
    """Every coverage-derived finding, deterministically."""
    return (
        _file_findings(coverage, config, threshold)
        + _global_finding(coverage, config, threshold)
        + _census_findings(census, config)
    )


def _load(path: Optional[str], default: dict) -> dict:
    """Read an optional JSON input; a bad path is fatal, an absent one is not."""
    if not path:
        return default
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"error: cannot read {path}: {exc}\n")
        sys.exit(1)


def _flag(argv: list[str], name: str) -> Optional[str]:
    """Value of --name=<value>, or None."""
    prefix = f"--{name}="
    return next((a[len(prefix):] for a in argv if a.startswith(prefix)), None)


def main() -> None:
    """Entry point: coverage + census + config → findings JSON on stdout."""
    if len(sys.argv) < 3:
        sys.stderr.write(
            "usage: coverage_findings.py <evidence_dir> <coverage.json> "
            "[--census=<f>] [--config=<f>]\n"
        )
        sys.exit(1)
    evidence_dir = Path(sys.argv[1]).resolve()
    coverage = _load(sys.argv[2], {})
    census = _load(_flag(sys.argv[3:], "census"), {})
    config = _load(_flag(sys.argv[3:], "config"), {})
    threshold = load_thresholds(evidence_dir)["lines_pct"]
    findings = build_findings(coverage, census, config, threshold)
    sys.stdout.write(json.dumps({"findings": findings}, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()

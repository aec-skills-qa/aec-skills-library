#!/usr/bin/env python3
"""Validate evidence/<ts>/rules_catalog.json — the oracle of the F3.9 logic validation.

A logic finding may only claim "violates rule X" when X exists here with a
traceable source. This script enforces the catalog's shape and that every source
file really exists inside the project; ``rule_ref_violations`` is the cross-check
write_findings.py runs, so a fabricated rule reference never reaches findings.json.

Usage:
    python3 validate_rules_catalog.py <evidence_dir> <project_root>

Exit: 0 valid (JSON summary on stdout); 1 violations or bad input (stderr).
"""

import json
import sys
from pathlib import Path
from typing import Any

VALID_SOURCE_KINDS: frozenset[str] = frozenset({"config", "doc", "test", "code"})
# Only these may back a rule_violation: an oracle the team wrote down, never one
# inferred from the implementation under assessment.
EXTERNAL_SOURCE_KINDS: frozenset[str] = frozenset({"config", "doc"})
CONFIG_SOURCE_PATH = "wbqa.config.json"


def _source_path_violations(where: str, kind: Any, source_path: Any, project_root: Path) -> list[str]:
    """source_path: non-empty, inside project_root and existing (config: the config file)."""
    if not (isinstance(source_path, str) and source_path.strip()):
        return [f"{where}.source_path: must be a non-empty string"]
    if kind == "config":
        if source_path == CONFIG_SOURCE_PATH:
            return []
        return [f"{where}.source_path: config rules must cite {CONFIG_SOURCE_PATH!r}: {source_path!r}"]
    root = project_root.resolve()
    target = (root / source_path).resolve()
    if root != target and root not in target.parents:
        return [f"{where}.source_path: escapes project root: {source_path!r}"]
    if not target.is_file():
        return [f"{where}.source_path: file not found under project root: {source_path!r}"]
    return []


def _rule_violations(index: int, rule: Any, project_root: Path) -> list[str]:
    """Structural violations of one catalog entry."""
    where = f"rules[{index}]"
    if not isinstance(rule, dict):
        return [f"{where}: must be an object"]
    found = [f"{where}.{field}: must be a non-empty string"
             for field in ("id", "statement")
             if not (isinstance(rule.get(field), str) and rule[field].strip())]
    kind = rule.get("source_kind")
    if kind not in VALID_SOURCE_KINDS:
        found.append(f"{where}.source_kind: invalid {kind!r}; expected one of {sorted(VALID_SOURCE_KINDS)}")
    found.extend(_source_path_violations(where, kind, rule.get("source_path"), project_root))
    line = rule.get("source_line")
    if line is not None and (isinstance(line, bool) or not isinstance(line, int) or line < 1):
        found.append(f"{where}.source_line: must be an int >= 1 when present: {line!r}")
    return found


def catalog_violations(catalog: Any, project_root: Path) -> list[str]:
    """All violations of a parsed rules_catalog.json against project_root."""
    rules = catalog.get("rules") if isinstance(catalog, dict) else None
    if not isinstance(rules, list):
        return ["rules: catalog must be an object with a 'rules' list"]
    found: list[str] = []
    seen: set[str] = set()
    for index, rule in enumerate(rules):
        found.extend(_rule_violations(index, rule, project_root))
        rid = rule.get("id") if isinstance(rule, dict) else None
        if isinstance(rid, str) and rid in seen:
            found.append(f"rules[{index}].id: duplicate id {rid!r}")
        if isinstance(rid, str):
            seen.add(rid)
    return found


def _ref_violation(finding_id: Any, logic: dict, by_id: dict) -> list[dict[str, str]]:
    """Violation for one finding's rule_ref against the indexed catalog."""
    ref = logic.get("rule_ref")
    rule = by_id.get(ref)
    if rule is None:
        return [{"finding_id": finding_id, "field": "logic.rule_ref",
                 "reason": f"regra {ref!r} não existe no rules_catalog.json"}]
    if rule.get("source_kind") != logic.get("oracle_provenance"):
        return [{"finding_id": finding_id, "field": "logic.oracle_provenance",
                 "reason": (f"regra {ref!r} tem source_kind {rule.get('source_kind')!r}, "
                            f"achado declara {logic.get('oracle_provenance')!r}")}]
    return []


def rule_ref_violations(findings: list, catalog: Any) -> list[dict[str, str]]:
    """Cross-check every logic.rule_ref against the catalog (write_findings gate).

    catalog None means rules_catalog.json is absent: a rule_violation then has no
    oracle to violate and is rejected. A finding without `logic`, or a logic finding
    without rule_ref that is not a rule_violation, is not this gate's business.
    """
    rules = catalog.get("rules") if isinstance(catalog, dict) else None
    by_id = {r["id"]: r for r in rules or [] if isinstance(r, dict) and isinstance(r.get("id"), str)}
    found: list[dict[str, str]] = []
    for finding in findings:
        logic = finding.get("logic") if isinstance(finding, dict) else None
        if not isinstance(logic, dict):
            continue
        fid = finding.get("id", "<missing-id>")
        if logic.get("kind") == "rule_violation" and catalog is None:
            found.append({"finding_id": fid, "field": "logic.rule_ref",
                          "reason": "rule_violation sem rules_catalog.json — não há oráculo"})
        elif logic.get("rule_ref") is not None:
            found.extend(_ref_violation(fid, logic, by_id))
    return found


def main() -> None:
    """CLI: validate <evidence_dir>/rules_catalog.json against <project_root>."""
    if len(sys.argv) != 3:
        sys.stderr.write("usage: validate_rules_catalog.py <evidence_dir> <project_root>\n")
        sys.exit(1)
    evidence_dir, project_root = Path(sys.argv[1]), Path(sys.argv[2])
    try:
        catalog = json.loads((evidence_dir / "rules_catalog.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"error: rules_catalog.json unreadable: {exc}\n")
        sys.exit(1)
    violations = catalog_violations(catalog, project_root)
    if violations:
        sys.stderr.write("\n".join(violations) + "\n")
        sys.exit(1)
    rules = catalog["rules"]
    by_source = {kind: sum(1 for r in rules if r["source_kind"] == kind) for kind in sorted(VALID_SOURCE_KINDS)}
    sys.stdout.write(json.dumps({"rules_total": len(rules), "rules_by_source": by_source}) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

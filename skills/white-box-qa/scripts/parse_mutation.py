#!/usr/bin/env python3
"""Parse a mutation-testing report for White-Box QA v2 (SP-1/PR-3, CA-57).

Supports Stryker JSON, mutmut JSON, and PIT mutations.xml.
Always exits 0: absent/unreadable report → limitation, no exception raised.

Usage:
    python3 parse_mutation.py <report_file>
"""

import json
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Optional


# ── XML safety (shared pattern from _coverage_parsers) ───────────────────────

class _NoEntityTarget(ElementTree.TreeBuilder):
    """Refuse DTD/entity declarations to block XXE."""

    def doctype(self, name: str, pubid: str, system: str) -> None:
        raise ValueError("DTD/DOCTYPE not allowed in mutation report")


def _parse_xml_safe(text: str) -> ElementTree.Element:
    """Parse XML string with entity resolution disabled."""
    parser = ElementTree.XMLParser(target=_NoEntityTarget())
    parser.feed(text)
    return parser.close()


# ── Survivors ─────────────────────────────────────────────────────────────────

# Survivor locations are what F3.9 (logic validation) and F3.6 act on: a `>=`→`>`
# mutant that survives on a rule line IS a boundary-value gap. Capped so a huge
# run cannot bloat mutation.json.
MAX_SURVIVORS = 200


def _cap(survivors: Optional[list]) -> tuple[Optional[list], bool]:
    """Truncate to MAX_SURVIVORS; None stays None (the format has no locations)."""
    if survivors is None:
        return None, False
    return survivors[:MAX_SURVIVORS], len(survivors) > MAX_SURVIVORS


def _stryker_survivors(files: object) -> Optional[list]:
    """Per-mutant survivor locations from Stryker `files`; None when absent."""
    if not isinstance(files, dict):
        return None
    out = []
    for path, file_data in files.items():
        if not isinstance(file_data, dict):
            continue
        for mutant in file_data.get("mutants", []):
            if not isinstance(mutant, dict) or mutant.get("status") != "Survived":
                continue
            location = mutant.get("location")
            start = location.get("start") if isinstance(location, dict) else None
            line = start.get("line") if isinstance(start, dict) else None
            out.append({"file": str(path).replace("\\", "/"),
                        "line": line if isinstance(line, int) else None,
                        "mutator": mutant.get("mutatorName")})
    return out


def _pit_survivor(mut: ElementTree.Element) -> dict:
    """Location of one SURVIVED PIT mutation (PIT's sourceFile is a basename)."""
    line = (mut.findtext("lineNumber") or "").strip()
    return {"file": (mut.findtext("sourceFile") or "").strip() or None,
            "line": int(line) if line.isdigit() else None,
            "mutator": (mut.findtext("mutator") or "").strip() or None,
            "class": (mut.findtext("mutatedClass") or "").strip() or None}


# ── Null result ───────────────────────────────────────────────────────────────

def _empty(limitation: str) -> dict:
    """Return a degraded result with all counters null."""
    return {
        "score_pct": None, "killed": None, "survived": None,
        "timeout": None, "no_coverage": None, "limitation": limitation,
        "survivors": None, "survivors_truncated": False,
    }


# ── Stryker JSON ──────────────────────────────────────────────────────────────

def _parse_stryker(data: dict) -> Optional[dict]:
    """Parse Stryker JSON: files->mutants or top-level metrics.mutationScore."""
    # Fast path: top-level metrics key (Stryker v6+)
    metrics = data.get("metrics")
    if isinstance(metrics, dict) and "mutationScore" in metrics:
        score = float(metrics["mutationScore"])
        return _result(score, None, None, None, None, _stryker_survivors(data.get("files")))

    # Standard path: aggregate counters from files->mutants
    files = data.get("files")
    if not isinstance(files, dict):
        return None

    killed = survived = timeout = no_cov = 0
    found_any = False
    for file_data in files.values():
        if not isinstance(file_data, dict):
            continue
        for mutant in file_data.get("mutants", []):
            if not isinstance(mutant, dict):
                continue
            found_any = True
            status = mutant.get("status", "")
            if status == "Killed":
                killed += 1
            elif status == "Survived":
                survived += 1
            elif status == "TimedOut":
                timeout += 1
            elif status == "NoCoverage":
                no_cov += 1

    if not found_any:
        return None
    total = killed + survived + timeout + no_cov
    score = round(killed / total * 100, 2) if total else 0.0
    return _result(score, killed, survived, timeout, no_cov, _stryker_survivors(files))


# ── mutmut JSON ───────────────────────────────────────────────────────────────

def _parse_mutmut(data: dict) -> Optional[dict]:
    """Parse mutmut JSON output (killed/survived/suspicious/skipped keys)."""
    if "killed" not in data and "survived" not in data:
        return None
    killed = int(data.get("killed", 0))
    survived = int(data.get("survived", 0))
    timeout = int(data.get("suspicious", 0))
    no_cov = int(data.get("skipped", 0))
    total = killed + survived + timeout + no_cov
    score = round(killed / total * 100, 2) if total else 0.0
    return _result(score, killed, survived, timeout, no_cov)


# ── PIT mutations.xml ─────────────────────────────────────────────────────────

def _parse_pit(text: str) -> Optional[dict]:
    """Parse PIT mutations.xml (mutation elements with status attribute)."""
    try:
        root = _parse_xml_safe(text)
    except (ElementTree.ParseError, ValueError):
        return None

    mutations = list(root.iter("mutation"))
    if not mutations:
        return None

    killed = survived = timeout = no_cov = 0
    survivors: list = []
    for mut in mutations:
        status = mut.get("status", "")
        if status == "KILLED":
            killed += 1
        elif status == "SURVIVED":
            survived += 1
            survivors.append(_pit_survivor(mut))
        elif status == "TIMED_OUT":
            timeout += 1
        elif status == "NO_COVERAGE":
            no_cov += 1

    total = killed + survived + timeout + no_cov
    score = round(killed / total * 100, 2) if total else 0.0
    return _result(score, killed, survived, timeout, no_cov, survivors)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _result(
    score: float, killed: Optional[int], survived: Optional[int],
    timeout: Optional[int], no_cov: Optional[int],
    survivors: Optional[list] = None,
) -> dict:
    """Build the uniform mutation result dict."""
    kept, truncated = _cap(survivors)
    return {
        "score_pct": score, "killed": killed, "survived": survived,
        "timeout": timeout, "no_coverage": no_cov, "limitation": None,
        "survivors": kept, "survivors_truncated": truncated,
    }


# ── Dispatch ──────────────────────────────────────────────────────────────────

def parse_report(path: Path) -> dict:
    """Parse a mutation report, degrading cleanly on any failure."""
    if not path.is_file():
        return _empty("arquivo de mutation ausente")
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return _empty("mutation report unreadable")

    # PIT produces XML
    if path.suffix.lower() == ".xml":
        result = _parse_pit(text)
        return result if result is not None else _empty("XML not a valid PIT mutations report")

    # JSON: try Stryker then mutmut
    try:
        data = json.loads(text)
    except ValueError:
        return _empty("mutation report not valid JSON")
    if not isinstance(data, dict):
        return _empty("mutation report not a JSON object")

    for attempt in (_parse_stryker, _parse_mutmut):
        result = attempt(data)
        if result is not None:
            return result

    return _empty("formato de mutation não reconhecido")


def main() -> None:
    """Entry point: parse mutation report path, print JSON summary, exit 0."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: parse_mutation.py <report_file>\n")
        sys.exit(1)
    result = parse_report(Path(sys.argv[1]))
    sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Score the quality of a white-box-qa RUN /100 from its own artifacts.

This scores the ASSESSMENT, not the target project (that is the verdict). It is
deterministic — same artifacts, same score — and dependency-free, so it runs on
every target. Seven weighted dimensions; a dimension that does not apply to this run
(no --exploit, no critical/high, no coverage) is marked N/A and its weight is
redistributed over the applicable ones, so a narrow run is not penalized for work
it never had to do.

The score is a CONFIDENCE signal. It never enters the GO/NO-GO verdict.
"""

from typing import Callable

from audit_tests import is_test_path

# Phases that run on every assessment and whose spec requires a ledger entry.
# F4.6 is absent on purpose: it only runs with --exploit.
_MANDATORY_PHASES = ("F3", "F3.5", "F3.7", "F3.8", "F3.9", "F4", "F4.4")

_WEIGHTS = {
    "completude_fases": 25,
    "integridade_evidencia": 20,
    "profundidade_verificacao": 20,
    "validacao_exploit": 15,
    "cobertura": 10,
    "disciplina_fp": 10,
    "oraculo_regras": 10,
}


def _phase_completeness(data: dict) -> tuple:
    """Executed vs (executed+skipped+missing) across the recorded ledger entries.

    A phase the orchestrator never entered leaves NO ledger line at all, so counting
    only executed-vs-skipped rewarded dropping a phase outright (run 20260721-080923
    lost F4.4 and still scored 0.8). Each always-on phase absent from the ledger is
    counted as a gap. F4.6 is excluded — it is conditional on --exploit.
    """
    entries = data.get("exec_entries") or []
    ran = sum(1 for e in entries if e.get("status") == "executed")
    skipped = sum(1 for e in entries if e.get("status") == "skipped")
    entered = {e.get("phase") for e in entries if e.get("status", "executed") == "executed"}
    missing = [p for p in _MANDATORY_PHASES if p not in entered]
    total = ran + skipped + len(missing)
    return (total > 0, ran / total if total else 0.0)


def _verification_depth(data: dict) -> tuple:
    """Fraction of critical/high findings that were confirmed or survived refutation."""
    grave = [f for f in data.get("findings") or [] if f.get("severity") in ("critical", "high")]
    if not grave:
        return (False, 0.0)
    ok = sum(1 for f in grave if f.get("verification_status") in ("confirmed", "partially_verified"))
    return (True, ok / len(grave))


def _exploit_validation(data: dict) -> tuple:
    """Fraction of 'likely' candidates that became 'proven'. N/A without --exploit."""
    if not data.get("exploit_requested"):
        return (False, 0.0)
    findings = data.get("findings") or []
    likely_or_proven = [f for f in findings if f.get("exploitability") in ("likely", "proven")]
    if not likely_or_proven:
        return (True, 1.0)
    proven = sum(1 for f in likely_or_proven if f.get("exploitability") == "proven")
    return (True, proven / len(likely_or_proven))


def coverage_without_production(data: dict) -> bool:
    """True when coverage lists files and every one of them is a test file."""
    files = data.get("coverage_files") or []
    return bool(files) and all(is_test_path(f) for f in files)


def _coverage_measured(data: dict) -> tuple:
    """1.0 when coverage was measured over production code, else 0.0. Always applicable."""
    measured = data.get("coverage_pct") is not None and not coverage_without_production(data)
    return (True, 1.0 if measured else 0.0)


def _fp_discipline(data: dict) -> tuple:
    """1.0 minus the refuted rate among findings that carried a refutation verdict."""
    refutados = [f for f in data.get("findings") or [] if isinstance(f.get("refutation"), dict)]
    if not refutados:
        return (False, 0.0)
    refuted = sum(1 for f in refutados if f["refutation"].get("verdict") == "refuted")
    return (True, 1.0 - refuted / len(refutados))


def _rules_oracle(data: dict) -> tuple:
    """Oráculo da F3.9: 1.0 com regra escrita pelo time, 0.5 só test/code, 0.0 vazio.

    N/A quando a F3.9 não consta executada no ledger — a ausência da fase já pesa em
    completude_fases; contar de novo aqui seria punição dupla.
    """
    ran = any(e.get("phase") == "F3.9" and e.get("status", "executed") == "executed"
              for e in data.get("exec_entries") or [])
    if not ran:
        return (False, 0.0)
    validation = data.get("logic_validation") or {}
    if validation.get("external_oracle"):
        return (True, 1.0)
    return (True, 0.5 if (validation.get("rules_total") or 0) > 0 else 0.0)


def _validator_ran(data: dict) -> bool:
    """Whether the ledger proves the F4.4 evidence-validator actually ran."""
    return any(e.get("command") == "wbqa-evidence-validator"
               and e.get("status", "executed") == "executed"
               for e in data.get("exec_entries") or [])


def _evidence_integrity(data: dict) -> tuple:
    """Fraction of findings that survived the evidence-validator. N/A without proof.

    validator_drops is run telemetry the orchestrator adds when the F4.4 validator
    runs — but self-reported telemetry alone scored the full weight for a phase that
    never ran (20260721-080923: drops=0, zero ledger entries, 20/85 points earned on
    nothing). Both the ledger entry AND the count are required. Either absent → N/A,
    never a silent zero.
    """
    drops = data.get("validator_drops")
    if drops is None or not _validator_ran(data):
        return (False, 0.0)
    kept = len(data.get("findings") or [])
    total = kept + int(drops)
    return (True, kept / total if total else 1.0)


_DIMENSIONS: dict[str, Callable[[dict], tuple]] = {
    "completude_fases": _phase_completeness,
    "integridade_evidencia": _evidence_integrity,
    "profundidade_verificacao": _verification_depth,
    "validacao_exploit": _exploit_validation,
    "cobertura": _coverage_measured,
    "disciplina_fp": _fp_discipline,
    "oraculo_regras": _rules_oracle,
}


def _dimension_rows(data: dict) -> list:
    """One row per dimension: {name, applicable, raw, weight}."""
    rows = []
    for name, fn in _DIMENSIONS.items():
        applicable, raw = fn(data)
        rows.append({"name": name, "applicable": applicable, "raw": raw,
                     "weight": _WEIGHTS[name]})
    return rows


def _weighted_score(rows: list) -> int:
    """Renormalize weights over applicable rows; return the /100 int (0 if none apply)."""
    applicable = [r for r in rows if r["applicable"]]
    total_weight = sum(r["weight"] for r in applicable)
    if not total_weight:
        return 0
    earned = sum(r["weight"] * r["raw"] for r in applicable)
    return round(100 * earned / total_weight)


def _learnings(rows: list) -> list:
    """A named learning for every applicable dimension scoring below 0.7."""
    label = {"completude_fases": "fases", "integridade_evidencia": "evidencia",
             "profundidade_verificacao": "verificacao", "validacao_exploit": "exploit",
             "cobertura": "cobertura", "disciplina_fp": "falsos_positivos",
             "oraculo_regras": "oraculo"}
    out = []
    for r in rows:
        if r["applicable"] and r["raw"] < 0.7:
            out.append({"dimensao": label[r["name"]],
                        "lacuna": f"{r['name']} em {round(r['raw'] * 100)}%",
                        "sugestao": f"reforçar {label[r['name']]} na próxima run"})
    return out


def assess(data: dict) -> dict:
    """Score the run /100 with per-dimension detail and named learnings."""
    rows = _dimension_rows(data)
    return {"score": _weighted_score(rows), "dimensions": rows, "learnings": _learnings(rows)}


def score(data: dict) -> int:
    """Convenience: just the /100 int."""
    return assess(data)["score"]

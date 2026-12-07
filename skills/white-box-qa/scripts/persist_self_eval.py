#!/usr/bin/env python3
"""Persist the F7 self-assessment: a per-run scorecard + per-project history.

The scorecard lands in the evidence dir (immutable record of this run). The
history accumulates in `.wbqa/self_eval.json` in the target repo — that is what the
next run reads in F0 (PR-C2). Every write is best-effort: an unwritable sink is
skipped, never fatal, because a QA report must not be lost to a bookkeeping error.

Learnings are redacted before they touch disk (they quote run artifacts).
"""

import json
from pathlib import Path

import redact_secrets


def _redacted_learnings(assessment: dict) -> list:
    """Redact the learnings list via the finding redactor (in place on a copy)."""
    holder = [dict(item) for item in assessment.get("learnings") or []]
    redact_secrets.redact(holder)
    return holder


def _entry(assessment: dict, ts: str) -> dict:
    """One history row for this run."""
    return {"ts": ts, "score": assessment.get("score", 0),
            "learnings": _redacted_learnings(assessment)}


def _write_scorecard(assessment: dict, evidence_dir: Path, entry: dict) -> None:
    """Write the immutable scorecard for this run into the evidence dir."""
    out = evidence_dir / "self_eval"
    try:
        out.mkdir(parents=True, exist_ok=True)
        card = {"score": entry["score"], "dimensions": assessment.get("dimensions", []),
                "learnings": entry["learnings"], "ts": entry["ts"]}
        (out / "scorecard.json").write_text(json.dumps(card, indent=2), encoding="utf-8")
    except OSError:
        pass


def _history(project_root: Path) -> list:
    """The accumulated history, or [] on absent/corrupt/unreadable."""
    path = project_root / ".wbqa" / "self_eval.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return []
    return data if isinstance(data, list) else []


def _append_history(project_root: Path, entry: dict) -> None:
    """Append this run's entry to the per-project history, best-effort."""
    history = _history(project_root)
    history.append(entry)
    try:
        target = project_root / ".wbqa"
        target.mkdir(parents=True, exist_ok=True)
        (target / "self_eval.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
    except OSError:
        pass


def _global_path(home) -> Path:
    """The per-machine global learnings store; home is injectable for tests."""
    base = home if home is not None else Path.home()
    return base / ".wbqa" / "learnings.jsonl"


def _global_learnings(home=None) -> list:
    """Every global learning row, skipping malformed lines; [] on absent."""
    path = _global_path(home)
    rows = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            rows.append(json.loads(stripped))
        except json.JSONDecodeError:
            continue
    return rows


def _append_global(home, project: str, ts: str, learnings: list) -> None:
    """Append one line per learning to the per-machine global store, best-effort."""
    path = _global_path(home)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as store:
            for item in learnings:
                row = {"ts": ts, "project": project, **item}
                store.write(json.dumps(row) + "\n")
    except OSError:
        pass


def persist(assessment: dict, evidence_dir: Path, project_root: Path, ts: str,
            home=None) -> dict:
    """Write the scorecard, append per-project history, and feed the global store."""
    entry = _entry(assessment, ts)
    _write_scorecard(assessment, evidence_dir, entry)
    _append_history(project_root, entry)
    _append_global(home, project_root.name, ts, entry["learnings"])
    return entry

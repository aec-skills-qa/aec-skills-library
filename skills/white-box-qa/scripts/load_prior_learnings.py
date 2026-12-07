#!/usr/bin/env python3
"""What F0 reads so a run learns from the runs before it — closing the loop.

Two sources: the per-project history (`.wbqa/self_eval.json`, this repo's scores +
learnings) and the per-machine global store (`~/.wbqa/learnings.jsonl`, blind spots
across projects). Everything is best-effort: absent/corrupt stores degrade to empty,
never crash — a first run on a fresh repo must proceed normally.

The F0 agent surfaces this as EMPHASIS ("last time coverage was weak here; the sweep
recurrently misses X"). It never mutates thresholds silently — a real change goes
through the gated improve-proposal, not this loader.

With `--evidence-dir` the result is also stamped into `metadata.json` as
`prior_learnings`, so the bundle proves for itself whether F0 consumed the loop.
Without it there is no trace at all: run 20260721-080923 left none.

Usage:
    python3 load_prior_learnings.py <project_root> [--evidence-dir <evidence/<ts>>]

Exit: 0 with the JSON on stdout; 1 on bad args or an unusable evidence dir.
"""

import json
import sys
from collections import Counter
from pathlib import Path

import persist_self_eval
from _evidence_paths import validate_evidence_dir

_BLIND_SPOT_MIN = 3


def _blind_spots(home) -> list:
    """dimensao appearing in >= 3 global rows, most frequent first."""
    dims = Counter(row.get("dimensao") for row in persist_self_eval._global_learnings(home=home)
                   if row.get("dimensao"))
    ranked = sorted(dims.items(), key=lambda kv: (-kv[1], kv[0]))
    return [{"dimensao": name, "count": count}
            for name, count in ranked if count >= _BLIND_SPOT_MIN]


def load(project_root: Path, home=None) -> dict:
    """Prior signal for F0: this repo's score history + cross-project blind spots."""
    return {"project_history": persist_self_eval._history(project_root),
            "blind_spots": _blind_spots(home)}


def record(evidence_dir: Path, prior: dict) -> bool:
    """Stamp `prior_learnings` into metadata.json. Best-effort, like every F0 write."""
    path = evidence_dir / "metadata.json"
    try:
        metadata = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(metadata, dict):
            return False
        metadata["prior_learnings"] = {
            "runs_before": len(prior.get("project_history") or []),
            "last_score": (prior.get("project_history") or [{}])[-1].get("score"),
            "blind_spots": prior.get("blind_spots") or [],
        }
        path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    except (OSError, json.JSONDecodeError):
        return False
    return True


def main() -> None:
    """Entry point: load the prior signal, optionally stamp it into metadata.json."""
    args = sys.argv[1:]
    if not args or len(args) not in (1, 3) or (len(args) == 3 and args[1] != "--evidence-dir"):
        sys.stderr.write("usage: load_prior_learnings.py <project_root> "
                         "[--evidence-dir <evidence/<ts>>]\n")
        sys.exit(1)
    prior = load(Path(args[0]))
    recorded = None
    if len(args) == 3:
        evidence_dir = validate_evidence_dir(args[2])
        if evidence_dir is None:
            sys.stderr.write(f"error: not an evidence/<ts>/ directory: {args[2]}\n")
            sys.exit(1)
        recorded = record(evidence_dir, prior)
    sys.stdout.write(json.dumps({**prior, "recorded": recorded}, indent=2) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

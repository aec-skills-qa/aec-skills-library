#!/usr/bin/env python3
"""Capture declared project artifacts into evidence/<ts>/artifacts/ (White-Box QA v1).

B3: a state-changing command (ng test/build, npm ci) writes coverage/, .angular/,
dist/, node_modules/ in the TARGET project root, outside evidence/. This script
zips a COPY of each such path into evidence/<ts>/artifacts/ so the evidence stays
self-contained. Sources come ONLY from the ``writes_to`` lists declared in
plan_commands.json — never arbitrary paths. It never moves or deletes the
originals (no cleanup), never follows symlinks, and skips any artifact above the
25 MB cap. Every outcome is recorded in artifacts_manifest.json. Scan/zip logic
lives in ``_artifact_capture``; this module is CLI/orchestration only.

Usage:
    python3 capture_artifacts.py <evidence_dir> <plan_commands.json>

Exit: 0 (JSON summary on stdout); 1 on bad path/args/JSON.
"""

import json
import sys
from pathlib import Path

import _artifact_capture as capture
from _evidence_paths import resolve_evidence_relpath, validate_evidence_dir


def _fail(message: str) -> None:
    """Write an error to stderr and exit 1."""
    sys.stderr.write(message + "\n")
    sys.exit(1)


def main() -> None:
    """Entry point: read declared writes_to, capture each, write the manifest."""
    args = sys.argv[1:]
    if len(args) != 2:
        _fail("usage: capture_artifacts.py <evidence_dir> <plan_commands.json>")
    evidence_dir = validate_evidence_dir(args[0])
    if evidence_dir is None:
        _fail(f"error: not an evidence/<ts>/ directory: {args[0]}")
    expected = resolve_evidence_relpath(evidence_dir, "plan_commands.json")
    plan_path = Path(args[1]).resolve()
    if expected is None or plan_path != expected:
        _fail("error: plan_commands.json must be the approved sidecar inside evidence/<ts>/")
    if not plan_path.is_file():
        _fail(f"error: plan_commands.json not found: {args[1]}")
    try:
        sources = capture.declared_sources(plan_path)
    except json.JSONDecodeError as exc:
        _fail(f"error: invalid plan_commands.json: {exc}")
    project_root = evidence_dir.parent.parent
    artifacts_dir = evidence_dir / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"artifacts": [capture.capture_one(project_root, s, artifacts_dir) for s in sources]}
    out = artifacts_dir / "artifacts_manifest.json"
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    captured = sum(1 for a in manifest["artifacts"] if a["captured"])
    sys.stdout.write(json.dumps({"manifest": str(out), "declared": len(sources), "captured": captured}) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

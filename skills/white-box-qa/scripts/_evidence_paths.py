"""Shared evidence-path guard for White-Box QA v1 write scripts.

Single source of truth for the safety invariant every sanctioned writer shares:
a path must resolve INSIDE ``evidence/<ts>/`` — no absolute path, no ``..``
traversal, no symlink escape. Data/logic only, no CLI. ``update_metadata.py``,
``write_evidence.py``, ``write_findings.py``, ``append_exec_log.py`` and
``capture_artifacts.py`` all guard through here, so the rule is written once
instead of copied per script (cf. the no-duplication convention).

Not a sandbox: the agent still has Bash and could write anywhere. These guards
make the *sanctioned* write interface safe and auditable; staying inside
``evidence/<ts>/`` remains a contractual obligation on the agent.
"""

import re
from pathlib import Path
from typing import Optional

TIMESTAMP_RE = re.compile(r"^\d{8}-\d{6}$")


def validate_evidence_dir(raw: str) -> Optional[Path]:
    """Resolve raw only if it is an existing ``evidence/<ts>/`` directory."""
    if ".." in Path(raw).parts:  # reject traversal before resolve collapses it
        return None
    path = Path(raw).resolve()
    if not TIMESTAMP_RE.match(path.name) or path.parent.name != "evidence":
        return None
    return path if path.is_dir() else None


def validate_metadata_path(raw: str) -> Optional[Path]:
    """Resolve raw only if it is ``evidence/<ts>/metadata.json`` (traversal rejected)."""
    if ".." in Path(raw).parts:
        return None
    path = Path(raw).resolve()
    if path.name != "metadata.json" or path.parent.parent.name != "evidence":
        return None
    return path if TIMESTAMP_RE.match(path.parent.name) else None


def ensure_inside(base: Path, target: Path) -> Optional[Path]:
    """Return ``target`` resolved only if it stays within ``base`` (symlink-safe)."""
    base_resolved = base.resolve()
    target_resolved = target.resolve()
    if target_resolved == base_resolved or base_resolved in target_resolved.parents:
        return target_resolved
    return None


def resolve_evidence_relpath(evidence_dir: Path, relpath: str) -> Optional[Path]:
    """Resolve ``relpath`` under ``evidence_dir``; reject absolute/traversal/escape."""
    candidate = Path(relpath)
    if candidate.is_absolute() or ".." in candidate.parts:
        return None
    return ensure_inside(evidence_dir, evidence_dir / relpath)

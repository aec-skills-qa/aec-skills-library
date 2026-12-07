"""Artifact scan/zip helpers for capture_artifacts.py (White-Box QA v1).

Walk, size, symlink and zip logic extracted from ``capture_artifacts`` so that
module stays CLI/orchestration only and within the script-size budget. Logic
only, no CLI. The single safety rule: never follow symlinks, never leave the
target project root (guarded via ``_evidence_paths.ensure_inside``).
"""

import json
import os
import zipfile
from pathlib import Path

from _evidence_paths import ensure_inside

MAX_BYTES = 25 * 1024 * 1024  # 25 MB per artifact; above this → skip + limitation


def _safe_name(rel: str) -> str:
    """Derive a flat, deterministic zip filename from a declared relpath."""
    stem = rel.replace("\\", "/").strip("/").replace("/", "_").lstrip(".")
    return (stem or "artifact") + ".zip"


def _scan(source: Path) -> tuple[list[Path], int, int]:
    """Return (files, total_size, skipped_symlinks); never follows symlinks."""
    if source.is_file():
        return [source], source.stat().st_size, 0
    files: list[Path] = []
    size = skipped = 0
    for root, _dirs, names in os.walk(source, followlinks=False):
        for name in names:
            path = Path(root) / name
            if path.is_symlink():
                skipped += 1
            else:
                files.append(path)
                size += path.stat().st_size
    return files, size, skipped


def _zip_copy(source: Path, files: list[Path], dest: Path) -> None:
    """Zip files into dest, arcnames relative to the source's parent."""
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, arcname=str(path.relative_to(source.parent)))


def capture_one(project_root: Path, rel: str, artifacts_dir: Path) -> dict[str, object]:
    """Capture one declared path; return its manifest entry (allow_missing)."""
    entry: dict[str, object] = {
        "source": rel, "destination": None, "exists": False, "captured": False,
        "size_bytes": 0, "file_count": 0, "mode": "zip_copy",
        "cleanup_performed": False, "skipped_symlinks": 0, "limitation": None,
    }
    source = project_root / rel
    if source.is_symlink():
        entry["limitation"] = "source is a symlink; not followed"
        return entry
    if ensure_inside(project_root, source) is None:
        entry["limitation"] = "path escapes project root"
        return entry
    if not source.exists():
        entry["limitation"] = "path not found"
        return entry
    files, size, skipped = _scan(source)
    entry.update({"exists": True, "size_bytes": size, "file_count": len(files), "skipped_symlinks": skipped})
    if size > MAX_BYTES:
        entry["limitation"] = "artifact too large; not captured"
        return entry
    dest = artifacts_dir / _safe_name(rel)
    _zip_copy(source, files, dest)
    entry.update({"destination": str(dest), "captured": True})
    return entry


def declared_sources(plan_path: Path) -> list[str]:
    """Collect unique writes_to relpaths declared across plan_commands.json."""
    entries = json.loads(plan_path.read_text(encoding="utf-8"))
    seen: set[str] = set()
    out: list[str] = []
    for entry in entries if isinstance(entries, list) else []:
        for raw in entry.get("writes_to", []) or []:
            rel = str(raw).strip()
            if rel and rel not in seen:
                seen.add(rel)
                out.append(rel)
    return out

#!/usr/bin/env python3
"""Deterministically classify a plan command for White-Box QA Assessment v1.

The F2 plan gate must not depend on the LLM hand-labelling ``modifies_state``.
This script is the single source of truth: given a command and its declared
``writes_to``, it derives ``allowlisted`` / ``modifies_state`` /
``requires_extra_confirmation``. Safety rule: any ``writes_to`` that escapes
``evidence/<ts>/`` is a project-state mutation requiring extra confirmation.

Usage:
    python3 classify_command.py "<command>" "[writes_to]"
    python3 classify_command.py --batch <plan_commands.json>

``writes_to`` may be a comma-separated list. ``--batch`` reads a JSON list of
``{"command": ..., "writes_to": [...]}`` and prints a JSON list. Exit 0 on
success; exit 1 on bad arguments / unreadable batch file.
"""

import json
import sys
from pathlib import Path
from typing import Optional

import _command_policy as policy


def _inside_evidence(path: str) -> bool:
    """True when path is empty or stays within evidence/<ts>/ (no mutation)."""
    stripped = path.strip()
    if not stripped:
        return True
    normalized = stripped.lstrip("./")
    if ".." in normalized.split("/"):  # path traversal → treat as escape
        return False
    return normalized.startswith(policy.EVIDENCE_MARKER)


def _forced_writes_to(tokens: list[str]) -> Optional[list[str]]:
    """Return the canonical writes_to list if the command is a forced state-changer.

    Each token is matched **both** as written and by its basename. A flow script is
    spelled differently depending on where the agent stands (``run_mutation.py``,
    ``scripts/run_mutation.py``, an absolute path) — and a state-changer that goes
    unrecognized because of a path prefix would be classified read-only and skip its
    confirmation. Widening the match can only ever classify *more* commands as
    state-changing, which is the safe direction to be wrong in.
    """
    token_set = set(tokens) | {t.replace("\\", "/").rsplit("/", 1)[-1] for t in tokens}
    for required, writes_to in policy.FORCED_STATE_CHANGERS:
        if all(tok in token_set for tok in required):
            return list(writes_to)
    return None


def _as_list(writes_to: object) -> list[str]:
    """Coerce a writes_to argument (str CSV or list) into a clean list."""
    if isinstance(writes_to, list):
        return [str(p).strip() for p in writes_to if str(p).strip()]
    text = str(writes_to or "").strip()
    return [p.strip() for p in text.split(",") if p.strip()]


def load_authorized(config_path: Optional[Path]) -> frozenset:
    """The commands the team pre-authorized in ``wbqa.config.json``.

    Why this exists: every state-changing command needs individual human
    confirmation before F3 runs it. In a real run the confirmation prompt was
    skipped, so ``npm run build`` and ``npm test --code-coverage`` were **skipped
    too** — and with them went the coverage, the hotspots and the generated tests.
    The assessment still produced a report with a verdict, having executed none of
    the project's own tests. That failure mode is worse than an error.

    A command listed here is consent that was **written down**: it lives in the
    project's repo, it is diffed in a pull request, and it survives to the next run.
    That is a stronger form of authorization than a "y" typed under time pressure at
    a prompt — not a weaker one.

    What it does NOT do: it never widens the allowlist and never touches the
    denylist. A command that is not allowlisted cannot be pre-authorized into
    existence; it simply will not run.
    """
    if config_path is None or not config_path.is_file():
        return frozenset()
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()
    authorized = config.get("authorized_commands")
    if not isinstance(authorized, list):
        return frozenset()
    return frozenset(c for c in authorized if isinstance(c, str) and c.strip())


def classify(command: str, writes_to: object, authorized: frozenset = frozenset()) -> dict:
    """Classify one command into the deterministic plan schema."""
    tokens = command.split()
    if tokens and tokens[0] == "npx":
        return _ordered(command, False, False, [], policy.NPX_REASON,
                        policy.NPX_LIMITATION, authorized)
    allowlisted = bool(tokens) and tokens[0] in policy.ALLOWLISTED_TOOLS
    forced = _forced_writes_to(tokens)
    if forced is not None:
        return _ordered(
            command, allowlisted, True, forced,
            f"forced state-changer: writes {', '.join(forced)}",
            policy.DEFAULT_LIMITATION, authorized,
        )
    paths = _as_list(writes_to)
    mutates = any(not _inside_evidence(p) for p in paths)
    reason = "writes_to escapes evidence/<ts>/" if mutates else "read-only within evidence/<ts>/"
    return _ordered(command, allowlisted, mutates, paths, reason,
                    policy.DEFAULT_LIMITATION, authorized)


def _ordered(
    command: str, allowlisted: bool, mutates: bool,
    writes_to: list[str], reason: str, limitation: str,
    authorized: frozenset = frozenset(),
) -> dict[str, object]:
    """Assemble the classification dict in the fixed contract key order.

    ``preauthorized`` requires an **exact, byte-for-byte** match against the config
    — the same rule F3 already applies when executing a planned command. A near
    match is not a match: pre-authorizing ``npm test`` must never green-light
    ``npm test --coverage --update-snapshots``.

    A command that is not allowlisted is never pre-authorized, whatever the config
    says. The config grants consent; it does not grant capability.
    """
    return {
        "command": command,
        "allowlisted": allowlisted,
        "modifies_state": mutates,
        "requires_extra_confirmation": mutates,
        "preauthorized": allowlisted and command in authorized,
        "writes_to": writes_to,
        "reason": reason,
        "limitation_if_missing": limitation,
    }


def _run_batch(path: Path, authorized: frozenset) -> list[dict[str, object]]:
    """Classify every entry of a plan_commands.json list."""
    entries = json.loads(path.read_text(encoding="utf-8"))
    return [classify(str(e.get("command", "")), e.get("writes_to", []), authorized)
            for e in entries]


def _config_flag(args: list[str]) -> Optional[Path]:
    """--config=<wbqa.config.json>, or None."""
    raw = next((a[len("--config="):] for a in args if a.startswith("--config=")), None)
    return Path(raw).resolve() if raw else None


def main() -> None:
    """Entry point: single or batch classification → JSON on stdout."""
    args = sys.argv[1:]
    authorized = load_authorized(_config_flag(args))
    args = [a for a in args if not a.startswith("--config=")]
    if args and args[0] == "--batch":
        if len(args) < 2:
            sys.stderr.write(
                "usage: classify_command.py --batch <plan_commands.json> "
                "[--config=<wbqa.config.json>]\n")
            sys.exit(1)
        path = Path(args[1]).resolve()
        if not path.is_file():
            sys.stderr.write(f"error: not a file: {path}\n")
            sys.exit(1)
        sys.stdout.write(json.dumps(_run_batch(path, authorized), indent=2) + "\n")
        sys.exit(0)
    if not args:
        sys.stderr.write('usage: classify_command.py "<command>" "[writes_to]"\n')
        sys.exit(1)
    writes_to = args[1] if len(args) > 1 else ""
    sys.stdout.write(json.dumps(classify(args[0], writes_to, authorized), indent=2) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()

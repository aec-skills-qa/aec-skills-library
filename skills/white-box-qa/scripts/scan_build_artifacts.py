#!/usr/bin/env python3
"""Scan build packages (.nupkg/.jar/.zip/...) for hardcoded secrets (WBQA P2).

Packages are treated purely as zip archives — no binary decompile, no
executable extraction. Only text-ish entries (``TEXT_EXTS``) are decoded and
scanned; every other entry (DLLs, class files, images, ...) is skipped
untouched. Detection and redaction reuse the same regex tables the rest of
White-Box QA uses (`_redaction_patterns`) — never reimplemented here.

Usage:
    python3 scan_build_artifacts.py <project_root>
"""

import json
import sys
import zipfile
from pathlib import Path

from _redaction_patterns import (
    HIGH_RISK_PATTERNS,
    SECRET_VALUE_PATTERNS,
    SECRET_VALUE_REPLACEMENT,
)

CATEGORY = "security"
SOURCE = "wbqa-artifact-scan"
CWE = "CWE-798"
SWEEP_ID = "S1"

PKG_EXTS = {".nupkg", ".jar", ".war", ".aar", ".zip"}
TEXT_EXTS = {
    ".json", ".xml", ".config", ".txt", ".env", ".properties", ".ini",
    ".yml", ".yaml", ".cs", ".js", ".ts", ".py", ".rb", ".go", ".php",
    ".java", ".kt", ".sh", ".ps1", ".md",
}
SKIP_DIRS = {"node_modules", ".git", "evidence"}

MAX_PKG_BYTES = 50 * 1024 * 1024
MAX_ENTRY_BYTES = 2 * 1024 * 1024


def discover_packages(project_root: Path) -> list[Path]:
    """Every build package under the project, skipping vendored/vcs/evidence dirs."""
    found: set[Path] = set()
    for ext in PKG_EXTS:
        for path in project_root.rglob(f"*{ext}"):
            if SKIP_DIRS.isdisjoint(path.parts):
                found.add(path)
    return sorted(found)


def _detect(text: str) -> list[tuple[int, str]]:
    """Every line matching a high-risk or secret-value pattern, as (lineno, line)."""
    patterns = list(HIGH_RISK_PATTERNS.values()) + list(SECRET_VALUE_PATTERNS)
    hits = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if any(p.search(line) for p in patterns):
            hits.append((lineno, line))
    return hits


def _redact(line: str) -> str:
    """Strip the raw secret value out of a matched line before it leaves scope."""
    redacted = line
    for pattern in SECRET_VALUE_PATTERNS:
        redacted = pattern.sub(SECRET_VALUE_REPLACEMENT, redacted)
    for pattern in HIGH_RISK_PATTERNS.values():
        redacted = pattern.sub("[REDACTED-SECRET]", redacted)
    return redacted


def _finding(fid: str, file: str, evidence: str, entry: str, pkg_name: str) -> dict:
    """A finding shaped like coverage_findings._finding, plus cwe/sweep_id.

    severity is fixed at ``critical`` per spec. That puts it in the schema's
    gated band, which requires a `refutation` verdict — but a finding cannot
    refute itself (same principle as `coverage_findings._finding`). It ships
    WITHOUT `refutation` and stays schema-blocked until the F4.5 wbqa-refuter
    adversarial pass fills it in.
    """
    return {
        "id": fid,
        "severity": "critical",
        "category": CATEGORY,
        "cwe": CWE,
        "sweep_id": SWEEP_ID,
        "finding_type": "risk",
        "file": file,
        "line": None,
        "evidence": evidence,
        "impact": "Segredo hardcoded embarcado no pacote de build distribuído; "
                  "qualquer um com o artefato tem o valor em texto claro.",
        "root_cause_hypothesis": "Segredo commitado em arquivo de configuração "
                                  "empacotado junto ao build, em vez de injetado "
                                  "via variável de ambiente/secret manager.",
        "recommendation": f"Remover o segredo de {entry} e reemitir/revogar o "
                           "valor exposto; injetar via env var ou secret manager.",
        "replication_steps": f"Extrair {pkg_name} como zip e abrir {entry}: o "
                              "segredo está em texto claro no conteúdo do arquivo.",
        "false_positive_risk": "low",
        "status": "open",
        "source": SOURCE,
        "verification_status": "confirmed",
        "verification_method": f"zip-scan de {pkg_name}!{entry}: padrão de "
                                "segredo casou literalmente no conteúdo extraído.",
        "commands_run": [f"zip-scan de {pkg_name}!{entry}"],
    }


def scan_package(pkg: Path, project_root: Path) -> list[dict]:
    """All secret findings inside one package; [] on any read/size problem."""
    try:
        if pkg.stat().st_size > MAX_PKG_BYTES:
            print(f"scan_build_artifacts: {pkg.name} pulado (>{MAX_PKG_BYTES}B)", file=sys.stderr)
            return []
        findings = []
        with zipfile.ZipFile(pkg) as archive:
            for info in archive.infolist():
                entry_name = info.filename
                if Path(entry_name).suffix.lower() not in TEXT_EXTS:
                    continue
                if info.file_size > MAX_ENTRY_BYTES:
                    print(f"scan_build_artifacts: {pkg.name}!{entry_name} pulado "
                          f"(>{MAX_ENTRY_BYTES}B)", file=sys.stderr)
                    continue
                text = archive.read(info).decode("utf-8", errors="ignore")
                for _lineno, line in _detect(text):
                    file_ref = f"{pkg.relative_to(project_root).as_posix()}!{entry_name}"
                    findings.append(_finding(
                        fid="",
                        file=file_ref,
                        evidence=_redact(line.strip()),
                        entry=entry_name,
                        pkg_name=pkg.name,
                    ))
        return findings
    except (zipfile.BadZipFile, OSError):
        return []


def scan_project(project_root: Path) -> list[dict]:
    """All secret findings across every discovered build package, sequentially ided."""
    findings = []
    for pkg in discover_packages(project_root):
        for f in scan_package(pkg, project_root):
            f["id"] = f"ART-{len(findings) + 1:03d}"
            findings.append(f)
    return findings


def main() -> None:
    """Entry point: python3 scan_build_artifacts.py <project_root> -> findings JSON."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: scan_build_artifacts.py <project_root>\n")
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    findings = scan_project(root)
    sys.stdout.write(json.dumps({"findings": findings}, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Converte o findings.json da skill aec-security-audit para o payload da F4.

Uso: python3 cloudflare_findings_adapter.py <cf_findings.json> <project_root> <out_payload.json>

`confirmed` vira achado de segurança; `needs_validation` vira achado informativo
`unverified`; `rejected` é descartado. A evidência é a linha REAL lida do projeto
(o gate verify_evidence_literal.py exige trecho literal). Os achados saem com
`source: security-auditor`: o fluxo Cloudflare roda dentro do despacho dele.
Saída: 0 escrito (resumo JSON no stdout); 1 entrada inválida.
"""
import json
import sys
from pathlib import Path

SOURCE = "security-auditor"
SEVERITY = {"critical": "critical", "high": "high", "medium": "medium",
            "low": "low", "informational": "info"}
FALSE_POSITIVE_RISK = {"high": "low", "medium": "medium", "low": "high"}


def _fail(message: str) -> None:
    sys.stderr.write(message + "\n")
    sys.exit(1)


def _read_line(project_root: Path, rel_file: str, line: int) -> str:
    """Linha real do projeto; ValueError se o caminho escapa da raiz ou a linha não existe."""
    target = (project_root / rel_file).resolve()
    if project_root.resolve() not in target.parents:
        raise ValueError(f"{rel_file!r} fora da raiz do projeto {project_root}")
    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    if not 1 <= line <= len(lines):
        raise ValueError(f"{rel_file}:{line} fora do arquivo ({len(lines)} linhas)")
    return lines[line - 1].strip()


def _anchor(record: dict, project_root: Path) -> tuple[str, int, str]:
    """(arquivo, linha, evidência literal) do ponto mais próximo do sink."""
    point = next((t for t in reversed(record["trace"]) if t["kind"] == "sink"), record["trace"][-1])
    text = _read_line(project_root, point["file"], point["line"])
    if not text:
        raise ValueError(f"{point['file']}:{point['line']} é linha vazia")
    return point["file"].replace("\\", "/"), point["line"], f"line {point['line']}: {text}"


def _confirmed(record: dict, file: str, line: int, evidence: str) -> dict:
    sev = record["severity"]
    execution = record["execution"]
    return {
        "id": f"CF-{record['fingerprint']}", "severity": SEVERITY[sev["overall_severity"]],
        "category": "security", "file": file, "line": line, "evidence": evidence,
        "title": record["title"], "impact": sev["impact"]["reason"],
        "root_cause_hypothesis": record["root_cause"],
        "recommendation": record["remediation"]["strategy"],
        "false_positive_risk": FALSE_POSITIVE_RISK[record["confidence"]["score"]],
        "status": "open", "source": SOURCE, "verification_status": "confirmed",
        "verification_method": "aec-security-audit: verificador independente tentou refutar; "
                               f"resultado observado: {execution['observed_result']}",
        "replication_steps": "\n".join(f"{i}. {s}" for i, s in enumerate(execution["instructions"], 1)),
        "confidence": record["confidence"]["score"],
        "commands_run": ["aec-security-audit"],
    }


def _pending(record: dict, file: str, line: int, evidence: str) -> dict:
    return {
        "id": f"CF-{record['fingerprint']}", "severity": "info", "category": "security",
        "file": file, "line": line, "evidence": evidence, "title": record["title"],
        "impact": record["description"], "root_cause_hypothesis": record["claimed_root_cause"],
        "recommendation": "Resolver os bloqueios e revalidar: " + "; ".join(record["blockers"]),
        "false_positive_risk": "high", "status": "open", "source": SOURCE,
        "verification_status": "unverified", "finding_type": "informational",
        "why_not_fully_verified": "; ".join(record["blockers"]), "confidence": "low",
    }


def adapt(records: list, project_root: Path) -> tuple[list, dict]:
    findings, summary = [], {"confirmed": 0, "needs_validation": 0, "rejected": 0, "skipped": []}
    for record in records:
        fingerprint = record.get("fingerprint", "?") if isinstance(record, dict) else "?"
        try:
            verdict = record["verdict"]
            if verdict == "rejected":
                summary["rejected"] += 1
                continue
            file, line, evidence = _anchor(record, project_root)
            build = _confirmed if verdict == "confirmed" else _pending
            findings.append(build(record, file, line, evidence))
            summary[verdict] += 1
        except (ValueError, OSError, KeyError, TypeError) as error:
            summary["skipped"].append({"fingerprint": fingerprint, "reason": f"{type(error).__name__}: {error}"})
    return findings, summary


def main(argv: list[str]) -> None:
    if len(argv) != 4:
        _fail("usage: cloudflare_findings_adapter.py <cf_findings.json> <project_root> <out_payload.json>")
    source, root, out = Path(argv[1]), Path(argv[2]), Path(argv[3])
    try:
        records = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        _fail(f"error: não foi possível ler {source}: {error}")
    if not isinstance(records, list):
        _fail(f"error: {source} deve ser uma lista de registros, recebeu {type(records).__name__}")
    findings, summary = adapt(records, root)
    out.write_text(json.dumps({"findings": findings}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv)

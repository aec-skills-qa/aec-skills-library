#!/usr/bin/env python3
"""OSV.dev atrás de uma interface própria do projeto (F3.8 dependency audit).

Dois backends com o MESMO shape de saída (`normalize_vuln`): a API online e um
snapshot local por-pacote. O resto da skill só conhece este shape — trocar a
fonte não vaza para o emissor. Nenhuma dependência além da stdlib: a API é um
POST com urllib.

O score CVSS numérico só é preenchido quando o próprio OSV o entrega; NUNCA é
computado a partir do vetor (fora de escopo). A severidade textual da GHSA
(`database_specific.severity`) é a base de classificação quando presente.
"""

import json
import urllib.request
from pathlib import Path

OSV_API_URL = "https://api.osv.dev/v1/query"

# chave interna do ecossistema -> nome canônico no OSV.
OSV_ECOSYSTEM = {
    "npm": "npm", "nuget": "NuGet", "maven": "Maven",
    "gradle": "Maven", "pip": "PyPI", "go": "Go",
}


def _first_cvss_vector(raw: dict) -> str | None:
    """O vetor CVSS (v3/v4) do array `severity`, ou None."""
    for sev in raw.get("severity") or []:
        if sev.get("type", "").startswith("CVSS") and sev.get("score"):
            return sev["score"]
    return None


def _numeric_score(raw: dict) -> float | None:
    """Um score numérico só quando o OSV o entrega direto; nunca computado."""
    ds = raw.get("database_specific") or {}
    cvss = ds.get("cvss")
    if isinstance(cvss, dict) and isinstance(cvss.get("score"), (int, float)):
        return float(cvss["score"])
    return None


def _first_fixed(raw: dict) -> str | None:
    """A primeira versão `fixed` declarada nos ranges afetados, ou None."""
    for aff in raw.get("affected") or []:
        for rng in aff.get("ranges") or []:
            for ev in rng.get("events") or []:
                if ev.get("fixed"):
                    return ev["fixed"]
    return None


def normalize_vuln(raw: dict) -> dict:
    """Um vuln bruto do OSV -> shape estável consumido pelo emissor."""
    ds = raw.get("database_specific") or {}
    cwes = ds.get("cwe_ids") or []
    return {
        "id": raw.get("id", ""),
        "summary": raw.get("summary") or raw.get("details", ""),
        "cvss_vector": _first_cvss_vector(raw),
        "cvss_score": _numeric_score(raw),
        "cwe": cwes[0] if cwes else None,
        "severity_text": ds.get("severity"),
        "fixed": _first_fixed(raw),
        "references": [r["url"] for r in raw.get("references") or [] if r.get("url")],
    }


def query_api(ecosystem: str, name: str, version: str,
              opener=urllib.request.urlopen) -> list[dict]:
    """Consulta a OSV API por (ecossistema, pacote, versão). Erro -> []."""
    payload = {
        "version": version,
        "package": {"name": name, "ecosystem": OSV_ECOSYSTEM.get(ecosystem, ecosystem)},
    }
    request = urllib.request.Request(
        OSV_API_URL, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with opener(request, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if not isinstance(body, dict):
            return []
        return [normalize_vuln(v) for v in body.get("vulns") or [] if isinstance(v, dict)]
    except (OSError, ValueError, AttributeError):
        return []


def query_snapshot(ecosystem: str, name: str, version: str,
                   snapshot_path: str) -> list[dict]:
    """Lê o dump local `<snapshot>/<OSV_ECO>/<name>.json`. Ausência -> [].

    version fica reservado para filtragem por faixa numa versão futura; hoje o
    dump por-pacote já é específico o suficiente e o emissor confia no OSV.
    """
    eco = OSV_ECOSYSTEM.get(ecosystem, ecosystem)
    dump = Path(snapshot_path) / eco / f"{name}.json"
    try:
        body = json.loads(dump.read_text(encoding="utf-8"))
        if not isinstance(body, dict):
            return []
        return [normalize_vuln(v) for v in body.get("vulns") or [] if isinstance(v, dict)]
    except (OSError, ValueError, AttributeError):
        return []

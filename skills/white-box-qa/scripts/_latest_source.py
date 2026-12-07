#!/usr/bin/env python3
"""Resolvedor de "latest version" por registry público, atrás de interface própria.

Espelha `_osv_source`: um ponto de entrada (`latest_of`) que despacha por
ecossistema e SEMPRE degrada a `None` em erro de rede/parse/shape — nunca levanta.
Só é chamado no caminho online da F3.8 (tier t2), sob o mesmo consentimento do OSV
online: manda apenas o NOME do pacote ao registry.

stdlib only (`urllib`). Sem cálculo de versão aqui — só a string de latest que o
registry declara; a comparação com a instalada é do chamador (`_is_outdated`).

Limitação Maven: o registry busca por artifactId sem groupId (o inventário não
guarda group), então pode ser ambíguo/None — best effort.
"""

import json
import urllib.parse
import urllib.request

TIMEOUT = 15


def _get_json(url: str, opener) -> dict:
    """GET + JSON. Qualquer falha ou shape errado (não-dict) vira {} (o chamador trata como None)."""
    try:
        with opener(urllib.request.Request(url), timeout=TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _npm(name: str, opener) -> str | None:
    data = _get_json(f"https://registry.npmjs.org/{urllib.parse.quote(name, safe='@/')}", opener)
    return (data.get("dist-tags") or {}).get("latest") or None


def _pypi(name: str, opener) -> str | None:
    data = _get_json(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json", opener)
    return (data.get("info") or {}).get("version") or None


def _nuget(name: str, opener) -> str | None:
    """A última versão ESTÁVEL (sem marcador `-` de prerelease); se todas forem
    prerelease, cai para a última da lista mesmo assim."""
    ident = urllib.parse.quote(name.lower())
    data = _get_json(f"https://api.nuget.org/v3-flatcontainer/{ident}/index.json", opener)
    versions = data.get("versions") or []
    if not versions:
        return None
    stable = [v for v in versions if "-" not in v]
    return stable[-1] if stable else versions[-1]


def _go(name: str, opener) -> str | None:
    data = _get_json(f"https://proxy.golang.org/{name}/@latest", opener)
    ver = data.get("Version")
    return ver.lstrip("v") if isinstance(ver, str) and ver else None


def _maven(name: str, opener) -> str | None:
    """Best effort: busca só por artifactId (o inventário não tem groupId)."""
    q = urllib.parse.quote(f'a:"{name}"')
    data = _get_json(
        f"https://search.maven.org/solrsearch/select?q={q}&rows=1&wt=json", opener)
    docs = ((data.get("response") or {}).get("docs")) or []
    return (docs[0].get("latestVersion") or docs[0].get("v")) if docs else None


_RESOLVERS = {
    "npm": _npm, "pip": _pypi, "nuget": _nuget, "go": _go,
    "maven": _maven, "gradle": _maven,
}


def latest_of(ecosystem: str, name: str, opener=urllib.request.urlopen) -> str | None:
    """A versão mais recente publicada de `name` no registry do ecossistema, ou None."""
    resolver = _RESOLVERS.get(ecosystem)
    if resolver is None:
        return None
    try:
        return resolver(name, opener)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None

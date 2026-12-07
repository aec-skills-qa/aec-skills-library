#!/usr/bin/env python3
"""Walk compartilhado da árvore de projeto para descoberta de stack/dependências.

Dados + um helper, stdlib puro. ``SKIP_DIRS`` lista diretórios que nunca guardam
indicador first-party (deps vendorizadas, VCS, saída de build, a superfície de
evidência do próprio agente) — espelha o conjunto usado por ``dependency_audit``,
candidato a virar fonte compartilhada. ``any_match`` responde "existe algum
arquivo casando estes nomes/globs fora desses diretórios?" — a primitiva que tanto
a detecção de stack quanto a descoberta de dependências precisam.
"""

from pathlib import Path
from typing import Iterable

# Diretórios que nunca carregam indicador first-party. Espelha o conjunto usado
# por dependency_audit; candidato a fonte compartilhada.
SKIP_DIRS: frozenset = frozenset(
    {"node_modules", ".git", "evidence", "dist", ".angular", "bin", "obj"})


def any_match(project_root: Path, patterns: Iterable[str]) -> bool:
    """True quando algum nome exato ou glob em ``patterns`` casa um arquivo sob
    ``project_root``, pulando SKIP_DIRS em qualquer profundidade.

    Um pattern é nome exato (``packages.config``) ou glob (``*.csproj``); ambos
    resolvem via ``rglob``, então um match aninhado num subprojeto conta — mas um
    dentro de bin/ ou node_modules nunca.
    """
    for pattern in patterns:
        for path in project_root.rglob(pattern):
            if SKIP_DIRS.isdisjoint(path.relative_to(project_root).parts):
                return True
    return False

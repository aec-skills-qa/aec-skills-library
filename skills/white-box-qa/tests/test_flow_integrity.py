#!/usr/bin/env python3
"""Guarda de integridade do fluxo: o que a skill documenta tem que estar ligado.

Sem framework: `python3 tests/test_flow_integrity.py`. Exit 0 = tudo passa.

Regressão real (2026-09-16): a F3.8 existia em SKILL.md e nas fases, mas o agent
`wbqa-dependency-auditor` não estava no `requires` do specialist — o CLI nunca o
instalava —, o specialist não tinha seção F3.8, o ledger não exigia prova da
passada e o F7 não tratava a fase como obrigatória. Cada checagem abaixo fecha um
desses buracos lendo os arquivos reais do checkout.
"""

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
SKILL = HERE.parents[1]
ROOT = HERE.parents[3]
AGENTS = ROOT / "agents"

sys.path.insert(0, str(SKILL / "scripts"))

import append_exec_log  # noqa: E402
import self_assess  # noqa: E402

# Tokens `wbqa-*` que aparecem nos docs mas NÃO são agents (valores de `source`,
# rótulos). Um token novo que não é agent precisa entrar aqui de propósito.
NON_AGENT_TOKENS = frozenset({
    "wbqa-dependency", "wbqa-dependency-audit", "wbqa-surface", "wbqa-sweep",
    "wbqa-target", "wbqa-logic", "wbqa-logic-validator-output",
})

EXPECTED_MANDATORY = {"F3", "F3.5", "F3.7", "F3.8", "F3.9", "F4", "F4.4"}
SPECIALIST_AGENT_PHASES = ("F3.7", "F3.8", "F3.9")

_TOKEN = re.compile(r"\bwbqa-[a-z]+(?:-[a-z]+)*\b")
_REQUIRES = re.compile(r"^requires:\s*\[(.*?)\]\s*$", re.MULTILINE)


def _frontmatter(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    parts = text.split("---", 2)
    return parts[1] if text.startswith("---") and len(parts) == 3 else ""


def _requires(path: Path) -> list[str]:
    match = _REQUIRES.search(_frontmatter(path))
    if not match:
        return []
    return [name.strip() for name in match.group(1).split(",") if name.strip()]


def _closure() -> set[str]:
    """Mesma semântica de expandRequires do CLI: cascata com guard de ciclo."""
    seen: set[str] = set()
    pending = _requires(SKILL / "SKILL.md")
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        agent = AGENTS / f"{name}.md"
        if agent.is_file():
            pending.extend(_requires(agent))
    return seen


def _flow_docs() -> list[Path]:
    return ([SKILL / "SKILL.md", AGENTS / "white-box-qa-specialist.md"]
            + sorted((SKILL / "references").glob("phases-*.md")))


def _referenced_agents() -> set[str]:
    tokens: set[str] = set()
    for doc in _flow_docs():
        tokens.update(_TOKEN.findall(doc.read_text(encoding="utf-8")))
    return tokens - NON_AGENT_TOKENS


def test_todo_agent_citado_existe_em_agents():
    faltando = sorted(n for n in _referenced_agents() if not (AGENTS / f"{n}.md").is_file())
    assert not faltando, f"agents citados no fluxo sem arquivo em agents/: {faltando}"


def test_todo_agent_citado_esta_na_closure_de_instalacao():
    fora = sorted(_referenced_agents() - _closure())
    assert not fora, f"agents do fluxo fora do requires da white-box-qa (o CLI não instala): {fora}"


def test_todo_agent_citado_exige_prova_no_ledger():
    sem_prova = sorted(_referenced_agents() - append_exec_log.AGENT_COMMANDS)
    assert not sem_prova, f"agents sem exigência de dispatch/artifact no ledger: {sem_prova}"


def test_fases_obrigatorias_do_f7():
    assert set(self_assess._MANDATORY_PHASES) == EXPECTED_MANDATORY, \
        f"_MANDATORY_PHASES divergente: {self_assess._MANDATORY_PHASES}"
    fases = (SKILL / "references" / "phases-F3-F6.md").read_text(encoding="utf-8")
    for phase in EXPECTED_MANDATORY:
        assert re.search(rf"^## {re.escape(phase)} ", fases, re.MULTILINE), \
            f"fase obrigatória {phase} sem seção em phases-F3-F6.md"


def test_specialist_tem_secao_para_cada_fase_com_agent():
    corpo = (AGENTS / "white-box-qa-specialist.md").read_text(encoding="utf-8")
    for phase in SPECIALIST_AGENT_PHASES:
        assert f"**{phase} —" in corpo, f"specialist sem seção {phase}"


if __name__ == "__main__":
    for nome, t in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        t()
        print(f"  ok  {nome}")
    print("\nok")

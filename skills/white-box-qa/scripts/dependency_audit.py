#!/usr/bin/env python3
"""Auditoria de dependências (F3.8): manifestos -> deps -> vuln/outdated -> findings.

Parte 1 (esta task): descobre as dependências dos manifestos/lockfiles de cada
ecossistema. Lockfile primeiro (versão resolvida, inclusive transitiva); manifesto
como fallback (só diretas, com o piso da faixa como versão). Ecossistemas:
npm, NuGet, Maven, Gradle, pip, Go.

Parte 2 (Task 3): resolve vuln/outdated via _osv_source e normaliza para findings
+ um bloco de postura.

Usage:
    python3 dependency_audit.py <project_root> [--tier=t3-offline-snapshot] \\
        [--snapshot=<dir>] [--ecosystems=npm,nuget,...]
"""

import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import _latest_source as latest_src
import _osv_source as osv

SOURCE = "wbqa-dependency-audit"
SKIP_DIRS = {"node_modules", ".git", "evidence", "dist", ".angular", "bin", "obj"}

CVSS_BANDS = ((9.0, "critical"), (7.0, "high"), (4.0, "medium"), (0.1, "low"))
GHSA_SEVERITY = {"CRITICAL": "critical", "HIGH": "high", "MODERATE": "medium",
                 "MEDIUM": "medium", "LOW": "low"}


def _dep(ecosystem: str, name: str, version: str, direct: bool) -> dict:
    """Uma dependência normalizada. version vazio vira '0' (desconhecida)."""
    return {"ecosystem": ecosystem, "name": name.strip(),
            "installed_version": (version or "0").lstrip("v").strip(),
            "direct": direct}


def parse_npm(path: Path) -> list[dict]:
    """package-lock.json v2/v3: `packages` map. Diretas = deps do pacote raiz."""
    data = json.loads(path.read_text(encoding="utf-8"))
    packages = data.get("packages") or {}
    root_deps = set((packages.get("") or {}).get("dependencies", {}))
    out = []
    for key, meta in packages.items():
        if key == "" or not meta.get("version"):
            continue
        name = key.split("node_modules/")[-1]
        out.append(_dep("npm", name, meta["version"], name in root_deps))
    return out


def parse_pip(path: Path) -> list[dict]:
    """requirements.txt: `pkg==x` (pin) ou `pkg>=x` (piso). Ignora comentários."""
    out = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        m = re.match(r"^([A-Za-z0-9_.\-]+)\s*(?:==|>=|~=)\s*([0-9][\w.\-]*)", line)
        if m:
            out.append(_dep("pip", m.group(1), m.group(2), direct=True))
    return out


def parse_go(path: Path) -> list[dict]:
    """go.mod: linhas `require`. Direta = fora de bloco `// indirect`."""
    out = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip().removeprefix("require").strip()
        m = re.match(r"^([\w./\-]+)\s+v([0-9][\w.\-+]*)", line)
        if m and not line.rstrip().endswith("// indirect"):
            out.append(_dep("go", m.group(1), m.group(2), direct=True))
    return out


def parse_nuget(path: Path) -> list[dict]:
    """packages.lock.json: dependencies[tfm][pkg] = {type, resolved}."""
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for _tfm, pkgs in (data.get("dependencies") or {}).items():
        for name, meta in pkgs.items():
            ver = meta.get("resolved")
            if ver:
                out.append(_dep("nuget", name, ver,
                                direct=meta.get("type") == "Direct"))
    return out


class _NoEntityTarget(ET.TreeBuilder):
    """Recusa DTD/entity p/ bloquear XXE + billion-laughs no pom.xml do alvo.

    Mesma mitigação de `_coverage_parsers._NoEntityTarget`: desabilitar DOCTYPE no
    parser stdlib evita a dependência `defusedxml` (proibida — stdlib only).
    """

    def doctype(self, name: str, pubid: str, system: str) -> None:
        raise ValueError("DTD/DOCTYPE não permitido em pom.xml")


def _hardened_xml_root(text: str) -> ET.Element:
    """Parseia XML de arquivo não confiável com DOCTYPE/entity recusados (XXE).

    Remove um `xmlns` default (old-style csproj/pom declaram um) para as buscas
    por tag funcionarem sem prefixo de namespace.
    """
    text = re.sub(r'\sxmlns="[^"]+"', "", text, count=1)
    parser = ET.XMLParser(target=_NoEntityTarget())
    parser.feed(text)
    return parser.close()


def _csproj_ref_version(ref: ET.Element) -> str | None:
    """A versão de um <PackageReference>: atributo `Version` ou filho `<Version>`."""
    ver = ref.get("Version")
    if ver:
        return ver
    child = ref.findtext("Version")
    return child if child else None


def parse_nuget_config(path: Path) -> list[dict]:
    """packages.config legado: <package id="X" version="1.2.3" />. Todas diretas."""
    root = _hardened_xml_root(path.read_text(encoding="utf-8", errors="replace"))
    out = []
    for pkg in root.iter("package"):
        name, ver = pkg.get("id"), pkg.get("version")
        if name and ver:
            out.append(_dep("nuget", name, ver, direct=True))
    return out


def parse_csproj(path: Path) -> list[dict]:
    """*.csproj: <PackageReference Include="X" Version="1.2.3" /> (ou filho <Version>).

    Refs sem versão (modo Central Package Management) são puladas aqui — a versão
    vem do Directory.Packages.props via parse_cpm.
    """
    root = _hardened_xml_root(path.read_text(encoding="utf-8", errors="replace"))
    out = []
    for ref in root.iter("PackageReference"):
        name = ref.get("Include") or ref.get("Update")
        ver = _csproj_ref_version(ref)
        if name and ver:
            out.append(_dep("nuget", name, ver, direct=True))
    return out


def parse_cpm(path: Path) -> list[dict]:
    """Directory.Packages.props (CPM): <PackageVersion Include="X" Version="1.2.3" />."""
    root = _hardened_xml_root(path.read_text(encoding="utf-8", errors="replace"))
    out = []
    for pv in root.iter("PackageVersion"):
        name, ver = pv.get("Include"), pv.get("Version")
        if name and ver:
            out.append(_dep("nuget", name, ver, direct=True))
    return out


def parse_maven(path: Path) -> list[dict]:
    """pom.xml: <dependencies><dependency><artifactId><version>. Diretas.

    Namespace default removido do texto (o pom declara xmlns); parse endurecido
    contra XXE via `ET.XMLParser(target=_NoEntityTarget())` — o pom vem do
    projeto avaliado, não é confiável.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r'\sxmlns="[^"]+"', "", text, count=1)  # tira o namespace default
    root = ET.XMLParser(target=_NoEntityTarget())
    root.feed(text)
    out = []
    for dep in root.close().iter("dependency"):
        art = dep.findtext("artifactId")
        ver = dep.findtext("version")
        if art and ver and not ver.startswith("${"):
            out.append(_dep("maven", art, ver, direct=True))
    return out


def parse_gradle(path: Path) -> list[dict]:
    """*.gradle(.kts): `group:artifact:version` em implementation/api/etc."""
    out = []
    pat = re.compile(r"""['"]([\w.\-]+):([\w.\-]+):([0-9][\w.\-]*)['"]""")
    for g, art, ver in pat.findall(path.read_text(encoding="utf-8")):
        out.append(_dep("gradle", art, ver, direct=True))
    return out


_MANIFESTS = (
    ("package-lock.json", parse_npm),
    ("packages.lock.json", parse_nuget),
    ("packages.config", parse_nuget_config),
    ("Directory.Packages.props", parse_cpm),
    ("go.mod", parse_go),
    ("pom.xml", parse_maven),
)
_GLOB_MANIFESTS = (
    ("requirements*.txt", parse_pip),
    ("*.gradle", parse_gradle),
    ("*.gradle.kts", parse_gradle),
    ("*.csproj", parse_csproj),
)


def _iter_manifest_files(project_root: Path):
    """(arquivo, parser) de todo manifesto suportado, pulando SKIP_DIRS."""
    for name, parser in _MANIFESTS:
        for path in project_root.rglob(name):
            if SKIP_DIRS.isdisjoint(path.parts):
                yield path, parser
    for pattern, parser in _GLOB_MANIFESTS:
        for path in project_root.rglob(pattern):
            if SKIP_DIRS.isdisjoint(path.parts):
                yield path, parser


def discover_deps(project_root: Path) -> list[dict]:
    """Todas as deps de todos os manifestos, deduplicadas."""
    seen = {}
    for path, parser in _iter_manifest_files(project_root):
        try:
            for dep in parser(path):
                # Attach the manifest's project-relative POSIX path
                dep["manifest"] = path.relative_to(project_root).as_posix()
                key = (dep["ecosystem"], dep["name"], dep["installed_version"])
                # prioriza `direct=True` quando a mesma dep vier de duas fontes
                if key not in seen or dep["direct"]:
                    seen[key] = dep
        except (OSError, ValueError, ET.ParseError):
            continue
    return list(seen.values())


def severity_from(vuln: dict) -> str:
    """Severidade do achado: GHSA textual > banda de CVSS numérico > medium."""
    text = (vuln.get("severity_text") or "").upper()
    if text in GHSA_SEVERITY:
        return GHSA_SEVERITY[text]
    score = vuln.get("cvss_score")
    if isinstance(score, (int, float)) and not isinstance(score, bool):
        for floor, label in CVSS_BANDS:
            if score >= floor:
                return label
        return "low"
    return "medium"


def _version_tuple(v: str) -> tuple:
    """Componentes numéricos iniciais de uma versão, para comparação grosseira."""
    parts = []
    for chunk in re.split(r"[.\-+]", v):
        if chunk.isdigit():
            parts.append(int(chunk))
        else:
            break  # para no primeiro componente não-numérico (ex.: '-rc1')
    return tuple(parts)


def _is_outdated(installed: str, latest: str) -> bool:
    """True quando `installed` é estritamente anterior a `latest` (compara numérico).

    Normaliza formatos diferentes de mesma versão ('1.0' vs '1.0.0' → iguais). Se a
    comparação numérica não decide (versão não-numérica, tupla vazia), retorna False
    — conservador: nunca marca um falso outdated.
    """
    ti, tl = _version_tuple(installed), _version_tuple(latest)
    if ti and tl:
        # iguala o comprimento com zeros à direita ('1.0' == '1.0.0')
        n = max(len(ti), len(tl))
        ti += (0,) * (n - len(ti))
        tl += (0,) * (n - len(tl))
        return ti < tl
    return False


def _dependency_block(dep: dict, tier: str, fixed=None, latest=None) -> dict:
    """O bloco `dependency` anexado ao finding (documentado no schema)."""
    return {
        "ecosystem": dep["ecosystem"], "name": dep["name"],
        "installed_version": dep["installed_version"],
        "fixed_version": fixed, "latest_version": latest,
        "direct": dep["direct"], "provenance_tier": tier,
    }


def _npm_declaration(lines: list[str], dep: dict) -> int | None:
    """Index of the `"node_modules/.../<name>": {` key whose block pins the installed version."""
    key = f'node_modules/{dep["name"]}":'
    version = f'"version": "{dep["installed_version"]}"'
    candidates = [i for i, line in enumerate(lines) if key in line]
    for i in candidates:
        if any(version in line for line in lines[i + 1:i + 4]):
            return i
    return candidates[0] if candidates else None


def locate_declaration(project_root: Path, dep: dict) -> tuple[int, str] | None:
    """(1-based line, stripped text) where the manifest declares dep, or None if absent."""
    try:
        lines = (project_root / dep["manifest"]).read_text(
            encoding="utf-8", errors="replace").splitlines()
    except (KeyError, OSError):
        return None
    if dep["ecosystem"] == "npm":
        index = _npm_declaration(lines, dep)
    else:
        word = re.compile(rf"(?<![\w.\-/]){re.escape(dep['name'])}(?![\w\-])", re.IGNORECASE)
        index = next((i for i, line in enumerate(lines) if word.search(line)), None)
    if index is None or not lines[index].strip():
        return None
    return index + 1, lines[index].strip()


def vuln_finding(dep: dict, vuln: dict, tier: str, fid: str, anchor: tuple[int, str]) -> dict:
    """Finding de dependência vulnerável. `category: security`.

    Sai SEM `refutation`: a severidade crit/high é barrada pelo schema até a F4.5
    avaliar a ALCANÇABILIDADE (um CVE em dep transitiva não usada pode ser
    refutado). `replication_steps` e `verification_method` são exigidos por
    _check_replication_steps/_check_verification para security crit/high; o
    `confirmed` é provado por `commands_run` (o lookup que casou a faixa).
    """
    vid = vuln.get("id", "?")
    coords = f"{dep['name']}@{dep['installed_version']} ({dep['ecosystem']})"
    fix = f"Atualizar para {vuln['fixed']} ou superior" if vuln.get("fixed") \
        else "Atualizar para uma versão sem o advisory / aplicar mitigação do fornecedor"
    finding = {
        "id": fid,
        "severity": severity_from(vuln),
        "category": "security",
        "finding_type": "risk",
        "file": dep.get("manifest", dep["ecosystem"]),
        "line": anchor[0],
        "evidence": f"line {anchor[0]}: {anchor[1]}",
        "impact": f"Dependência com vulnerabilidade reportada ({vid}): "
                  + (vuln.get("summary") or "ver advisory."),
        "root_cause_hypothesis": "Versão em uso está dentro da faixa afetada pelo "
                                 "advisory; a dependência não foi atualizada.",
        "recommendation": fix,
        "replication_steps": f"Instalar/restaurar as dependências do projeto traz "
                             f"{coords}; o advisory {vid} se aplica a essa versão. "
                             "A alcançabilidade do trecho vulnerável é avaliada na F4.5.",
        "false_positive_risk": "low",
        "status": "open",
        "source": SOURCE,
        "verification_status": "confirmed",
        "verification_method": f"lookup OSV ({tier}): a versão instalada "
                               f"{dep['installed_version']} casa a faixa afetada de {vid}"
                               + (f" (corrigido em {vuln['fixed']})." if vuln.get("fixed") else "."),
        "commands_run": [f"osv-lookup[{tier}] {dep['ecosystem']}:{dep['name']}@{dep['installed_version']}"],
        "cwe": vuln.get("cwe"),
        "cvss_vector": vuln.get("cvss_vector"),
        "cvss_score": vuln.get("cvss_score"),
        "references_advisory": vuln.get("references") or [],
        "dependency": _dependency_block(dep, tier, fixed=vuln.get("fixed")),
    }
    return {k: v for k, v in finding.items() if v is not None}


def outdated_finding(dep: dict, latest: str, tier: str, fid: str, anchor: tuple[int, str]) -> dict:
    """Finding informativo de dependência defasada. Nunca bloqueia o veredito."""
    return {
        "id": fid,
        "severity": "low",
        "category": "maintainability",
        "finding_type": "informational",
        "file": dep.get("manifest", dep["ecosystem"]),
        "line": anchor[0],
        "evidence": f"line {anchor[0]}: {anchor[1]}",
        "impact": "Dependência atrás da versão mais recente. Sem CVE conhecido, "
                  "mas acumula débito de atualização e risco futuro.",
        "root_cause_hypothesis": "Dependência não acompanhou os releases upstream.",
        "recommendation": f"Avaliar atualização de {dep['name']} para {latest}.",
        "false_positive_risk": "low",
        "status": "open",
        "source": SOURCE,
        "verification_status": "confirmed",
        "verification_method": f"comparação de versão ({tier}): "
                               f"{dep['installed_version']} < {latest}.",
        "commands_run": [f"version-check[{tier}] {dep['ecosystem']}:{dep['name']}"],
        "dependency": _dependency_block(dep, tier, latest=latest),
    }


def audit(project_root: Path, tier: str, snapshot_path, ecosystems,
          vuln_of=None, latest_of=None) -> dict:
    """Auditoria completa: deps -> findings (vuln + outdated) + bloco de postura.

    `vuln_of(eco, name, version) -> list[vuln]` e `latest_of(eco, name) -> str|None`
    são injetáveis (teste / escolha de tier). O default liga no _osv_source pelo tier.
    """
    if vuln_of is None:
        vuln_of = _vuln_resolver(tier, snapshot_path)
    deps = [d for d in discover_deps(project_root)
            if not ecosystems or d["ecosystem"] in ecosystems]
    findings, table, unanchored = [], [], 0
    for dep in deps:
        vulns = vuln_of(dep["ecosystem"], dep["name"], dep["installed_version"]) or []
        latest = latest_of(dep["ecosystem"], dep["name"]) if latest_of else None
        outdated = bool(latest and _is_outdated(dep["installed_version"], latest) and not vulns)
        anchor = locate_declaration(project_root, dep) if vulns or outdated else None
        if (vulns or outdated) and anchor is None:
            unanchored += 1
        elif vulns:
            for vuln in vulns:
                findings.append(vuln_finding(dep, vuln, tier, f"DEP-{len(findings) + 1:03d}", anchor))
        elif outdated:
            findings.append(outdated_finding(dep, latest, tier, f"DEP-{len(findings) + 1:03d}", anchor))
        table.append({**dep, "vulns": [v.get("id") for v in vulns], "latest": latest})
    summary = {
        "total": len(deps),
        "vulnerable": sum(1 for r in table if r["vulns"]),
        "outdated": sum(1 for r in table
                        if r["latest"] and not r["vulns"]
                        and _is_outdated(r["installed_version"], r["latest"])),
        # False quando nenhum `latest_of` foi injetado (ex.: tier t3 offline) —
        # "defasada" só é checada no caminho online (t2), então offline não é
        # honesto reportar 0.
        "outdated_assessed": latest_of is not None,
        "unanchored": unanchored,
    }
    return {"findings": findings,
            "posture": {"tier": tier, "table": table, "summary": summary}}


def _vuln_resolver(tier: str, snapshot_path):
    """Liga o resolver de vuln ao _osv_source conforme o tier escolhido."""
    if tier == "t2-osv-api":
        return lambda eco, n, v: osv.query_api(eco, n, v)
    if tier == "t3-offline-snapshot" and snapshot_path:
        return lambda eco, n, v: osv.query_snapshot(eco, n, v, snapshot_path)
    return lambda eco, n, v: []  # sem fonte disponível -> nada (limitação)


# Tiers que o CLI de fato sabe rodar (I1). t1-native segue no enum do schema
# (_check_dependency_block) por compatibilidade futura, mas o script não tem
# resolver pra ele — aceitá-lo aqui reintroduziria o mesmo silêncio que este
# fix elimina para os tokens curtos t1/t2/t3.
KNOWN_TIERS: frozenset[str] = frozenset({"t2-osv-api", "t3-offline-snapshot"})


def _validate_tier(tier: str) -> None:
    """Sai com erro claro em stderr quando `tier` não é um token conhecido."""
    if tier not in KNOWN_TIERS:
        sys.stderr.write(
            f"error: --tier desconhecido: {tier!r}; use um de "
            + ", ".join(sorted(KNOWN_TIERS)) + "\n")
        sys.exit(1)


def _flag(argv, name, default=None):
    prefix = f"--{name}="
    return next((a[len(prefix):] for a in argv if a.startswith(prefix)), default)


def main() -> None:
    """Entry point: dependency_audit.py <root> [--tier] [--snapshot] [--ecosystems]."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: dependency_audit.py <project_root> [--tier=] "
                         "[--snapshot=] [--ecosystems=]\n")
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    tier = _flag(sys.argv[2:], "tier", "t3-offline-snapshot")
    _validate_tier(tier)
    snapshot = _flag(sys.argv[2:], "snapshot")
    ecos_arg = _flag(sys.argv[2:], "ecosystems")
    ecosystems = ecos_arg.split(",") if ecos_arg else []
    latest_of = latest_src.latest_of if tier == "t2-osv-api" else None
    result = audit(root, tier, snapshot, ecosystems, latest_of=latest_of)
    sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()

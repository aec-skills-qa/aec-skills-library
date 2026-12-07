#!/usr/bin/env python3
"""Self-check do dependency_audit (F3.8). `python3 tests/test_dependency_audit.py`."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import dependency_audit as da  # noqa: E402


def _tmp(files: dict) -> Path:
    """Cria um projeto temporário com os arquivos dados (path->conteúdo)."""
    root = Path(tempfile.mkdtemp())
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


def test_parse_npm_lock_v3_direct_and_transitive():
    lock = json.dumps({"packages": {
        "": {"dependencies": {"foo": "^1.0.0"}},
        "node_modules/foo": {"version": "1.0.0"},
        "node_modules/bar": {"version": "2.5.0"},
    }})
    deps = da.parse_npm(_tmp({"package-lock.json": lock}) / "package-lock.json")
    by = {d["name"]: d for d in deps}
    assert by["foo"]["installed_version"] == "1.0.0" and by["foo"]["direct"]
    assert by["bar"]["installed_version"] == "2.5.0" and not by["bar"]["direct"]
    assert all(d["ecosystem"] == "npm" for d in deps)


def test_parse_pip_requirements_pins():
    root = _tmp({"requirements.txt": "Django==4.2.1\nrequests>=2.0  # comment\n"})
    deps = da.parse_pip(root / "requirements.txt")
    by = {d["name"]: d["installed_version"] for d in deps}
    assert by["Django"] == "4.2.1"
    assert by["requests"] == "2.0"  # floor da faixa como versão instalada


def test_parse_go_mod_requires():
    root = _tmp({"go.mod": "module x\n\nrequire (\n\tgithub.com/a/b v1.4.0\n)\n"})
    deps = da.parse_go(root / "go.mod")
    assert deps[0]["name"] == "github.com/a/b"
    assert deps[0]["installed_version"] == "1.4.0"
    assert deps[0]["ecosystem"] == "go"


def test_parse_nuget_packages_lock():
    lock = json.dumps({"dependencies": {"net8.0": {
        "Newtonsoft.Json": {"type": "Direct", "resolved": "13.0.1"},
        "System.Buffers": {"type": "Transitive", "resolved": "4.5.1"},
    }}})
    deps = da.parse_nuget(_tmp({"packages.lock.json": lock}) / "packages.lock.json")
    by = {d["name"]: d for d in deps}
    assert by["Newtonsoft.Json"]["installed_version"] == "13.0.1"
    assert by["Newtonsoft.Json"]["direct"]
    assert not by["System.Buffers"]["direct"]


def test_discover_walks_multiple_manifests():
    root = _tmp({
        "requirements.txt": "flask==3.0.0\n",
        "go.mod": "module x\nrequire github.com/a/b v1.0.0\n",
        "node_modules/pkg/package.json": '{"name":"pkg","version":"9"}',  # deve ser ignorado
    })
    ecos = {d["ecosystem"] for d in da.discover_deps(root)}
    assert ecos == {"pip", "go"}  # node_modules não é varrido


def test_parse_maven_extracts_artifact_version():
    pom = """<?xml version="1.0"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <dependencies>
    <dependency>
      <groupId>com.example</groupId>
      <artifactId>mylib</artifactId>
      <version>1.2.3</version>
    </dependency>
    <dependency>
      <groupId>com.other</groupId>
      <artifactId>propver</artifactId>
      <version>${project.version}</version>
    </dependency>
  </dependencies>
</project>"""
    root = _tmp({"pom.xml": pom})
    deps = da.parse_maven(root / "pom.xml")
    by = {d["name"]: d for d in deps}
    assert by["mylib"]["installed_version"] == "1.2.3"
    assert by["mylib"]["ecosystem"] == "maven"
    assert by["mylib"]["direct"]
    # Property references are skipped
    assert "propver" not in by


def test_parse_maven_rejects_doctype():
    pom_with_doctype = """<?xml version="1.0"?>
<!DOCTYPE foo [<!ENTITY xxe "attack">]>
<project>
  <dependencies>
    <dependency>
      <artifactId>test</artifactId>
      <version>1.0</version>
    </dependency>
  </dependencies>
</project>"""
    root = _tmp({"pom.xml": pom_with_doctype})
    try:
        da.parse_maven(root / "pom.xml")
        assert False, "Should have raised ValueError for DOCTYPE"
    except ValueError as e:
        assert "DTD/DOCTYPE" in str(e)


def test_parse_gradle_extracts_coordinates():
    gradle = """
plugins {
    id 'java'
}
dependencies {
    implementation 'com.google.guava:guava:31.1-jre'
    api "org.slf4j:slf4j-api:2.0.0"
}
"""
    root = _tmp({"build.gradle": gradle})
    deps = da.parse_gradle(root / "build.gradle")
    by = {d["name"]: d for d in deps}
    assert by["guava"]["installed_version"] == "31.1-jre"
    assert by["guava"]["ecosystem"] == "gradle"
    assert by["slf4j-api"]["installed_version"] == "2.0.0"


def test_severity_from_ghsa_text():
    assert da.severity_from({"severity_text": "CRITICAL"}) == "critical"
    assert da.severity_from({"severity_text": "MODERATE"}) == "medium"
    assert da.severity_from({"severity_text": None, "cvss_score": 7.5}) == "high"
    assert da.severity_from({"severity_text": None, "cvss_score": None}) == "medium"


def test_vuln_finding_is_security_without_refutation():
    dep = da._dep("npm", "foo", "1.0.0", True)
    vuln = {"id": "GHSA-x", "severity_text": "CRITICAL", "cwe": "CWE-94",
            "cvss_vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
            "cvss_score": None, "fixed": "1.2.3",
            "references": ["https://a"], "summary": "RCE"}
    f = da.vuln_finding(dep, vuln, tier="t2-osv-api", fid="DEP-001", anchor=(1, "x"))
    assert f["category"] == "security" and f["severity"] == "critical"
    assert "refutation" not in f            # barrado até a F4.5
    assert f["replication_steps"].strip()   # exigido p/ security crit/high
    assert f["verification_method"].strip()
    assert f["commands_run"]                # prova do `confirmed`
    assert f["cwe"] == "CWE-94"
    assert f["dependency"]["provenance_tier"] == "t2-osv-api"
    assert f["dependency"]["fixed_version"] == "1.2.3"
    assert f["source"] == "wbqa-dependency-audit"
    assert "sweep_id" not in f              # dep não é sweep


def test_outdated_finding_is_informational_low():
    dep = da._dep("npm", "bar", "1.0.0", True)
    f = da.outdated_finding(dep, latest="3.0.0", tier="t3-offline-snapshot", fid="DEP-010", anchor=(1, "x"))
    assert f["finding_type"] == "informational" and f["severity"] == "low"
    assert f["category"] == "maintainability"
    assert "refutation" not in f and "replication_steps" not in f


def test_vuln_finding_passes_the_real_schema():
    """O finding de vuln deve validar no schema real, exceto pela refutation ausente."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import validate_report_schema as schema
    dep = da._dep("pip", "flask", "1.0.0", True)
    vuln = {"id": "GHSA-y", "severity_text": "HIGH", "cwe": "CWE-79",
            "cvss_vector": None, "cvss_score": None, "fixed": "2.0.0",
            "references": [], "summary": "XSS"}
    f = da.vuln_finding(dep, vuln, tier="t3-offline-snapshot", fid="DEP-002", anchor=(1, "x"))
    fields = [v["field"] for v in schema.validate([f])]
    assert fields == ["refutation"], fields  # a ÚNICA violação é a refutation da F4.5


def test_audit_uses_injected_vuln_source_and_builds_posture():
    root = _tmp({"requirements.txt": "flask==1.0.0\nsafe==9.9.9\n"})
    fake_db = {("pip", "flask", "1.0.0"): [{"id": "GHSA-y", "severity_text": "HIGH",
              "cwe": None, "cvss_vector": None, "cvss_score": None,
              "fixed": "2.0.0", "references": [], "summary": "XSS"}]}
    result = da.audit(root, tier="t3-offline-snapshot", snapshot_path=None,
                      ecosystems=["pip"],
                      vuln_of=lambda eco, n, v: fake_db.get((eco, n, v), []))
    ids = [f["id"] for f in result["findings"]]
    assert any(f["dependency"]["name"] == "flask" for f in result["findings"])
    assert result["posture"]["summary"]["total"] == 2
    assert result["posture"]["summary"]["vulnerable"] == 1
    assert result["posture"]["tier"] == "t3-offline-snapshot"
    assert len(ids) == len(set(ids))  # ids únicos


def test_audit_without_latest_of_marks_outdated_not_assessed():
    """I2: sem latest_of injetado, outdated nunca foi checado -> honesto, não 0."""
    root = _tmp({"requirements.txt": "flask==1.0.0\n"})
    result = da.audit(root, tier="t3-offline-snapshot", snapshot_path=None,
                      ecosystems=["pip"], vuln_of=lambda eco, n, v: [])
    assert result["posture"]["summary"]["outdated_assessed"] is False
    assert result["posture"]["summary"]["outdated"] == 0


def test_audit_with_latest_of_marks_outdated_assessed():
    """A seam continua funcionando quando alguém injeta latest_of."""
    root = _tmp({"requirements.txt": "flask==1.0.0\n"})
    result = da.audit(root, tier="t3-offline-snapshot", snapshot_path=None,
                      ecosystems=["pip"], vuln_of=lambda eco, n, v: [],
                      latest_of=lambda eco, n: "3.0.0")
    assert result["posture"]["summary"]["outdated_assessed"] is True
    assert result["posture"]["summary"]["outdated"] == 1
    assert any(f["finding_type"] == "informational" for f in result["findings"])


def test_is_outdated_numeric_compare():
    assert da._is_outdated("1.2.3", "1.3.0") is True
    assert da._is_outdated("2.0.0", "1.9.9") is False   # instalada mais nova
    assert da._is_outdated("1.2.3", "1.2.3") is False   # igual
    assert da._is_outdated("1.0", "1.0.0") is False     # mesma versão, formatos diferentes


def test_audit_with_latest_of_emits_outdated_and_marks_assessed():
    root = _tmp({"requirements.txt": "flask==1.0.0\n"})
    result = da.audit(root, tier="t2-osv-api", snapshot_path=None, ecosystems=["pip"],
                      vuln_of=lambda e, n, v: [],
                      latest_of=lambda e, n: "2.0.0")
    assert result["posture"]["summary"]["outdated_assessed"] is True
    assert result["posture"]["summary"]["outdated"] == 1
    f = [x for x in result["findings"] if x["finding_type"] == "informational"][0]
    assert f["dependency"]["latest_version"] == "2.0.0"


def test_audit_latest_equalish_not_flagged():
    root = _tmp({"requirements.txt": "flask==2.0.0\n"})
    result = da.audit(root, tier="t2-osv-api", snapshot_path=None, ecosystems=["pip"],
                      vuln_of=lambda e, n, v: [], latest_of=lambda e, n: "2.0.0")
    assert result["posture"]["summary"]["outdated"] == 0


def test_validate_tier_rejects_short_and_unknown_tokens():
    for bogus in ("t1", "t2", "t3", "t1-native", "bogus"):
        try:
            da._validate_tier(bogus)
            assert False, f"esperava SystemExit para --tier={bogus}"
        except SystemExit as exc:
            assert exc.code != 0


def test_validate_tier_accepts_known_long_tokens():
    da._validate_tier("t2-osv-api")           # não deve lançar
    da._validate_tier("t3-offline-snapshot")  # não deve lançar


def test_parse_nuget_config_legacy():
    xml = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<packages>\n'
           '  <package id="Newtonsoft.Json" version="12.0.3" targetFramework="net472" />\n'
           '  <package id="EntityFramework" version="6.4.4" />\n'
           '</packages>\n')
    deps = da.parse_nuget_config(_tmp({"packages.config": xml}) / "packages.config")
    by = {d["name"]: d for d in deps}
    assert by["Newtonsoft.Json"]["installed_version"] == "12.0.3"
    assert by["EntityFramework"]["installed_version"] == "6.4.4"
    assert all(d["ecosystem"] == "nuget" and d["direct"] for d in deps)


def test_parse_csproj_packagereference_inline_and_child():
    xml = ('<Project Sdk="Microsoft.NET.Sdk">\n'
           '  <ItemGroup>\n'
           '    <PackageReference Include="Serilog" Version="2.10.0" />\n'
           '    <PackageReference Include="Dapper"><Version>2.0.90</Version></PackageReference>\n'
           '    <PackageReference Include="NoVersionPkg" />\n'
           '  </ItemGroup>\n'
           '</Project>\n')
    deps = da.parse_csproj(_tmp({"App.csproj": xml}) / "App.csproj")
    by = {d["name"]: d["installed_version"] for d in deps}
    assert by["Serilog"] == "2.10.0"
    assert by["Dapper"] == "2.0.90"
    assert "NoVersionPkg" not in by  # sem versão (modo CPM) -> coberto por Directory.Packages.props


def test_parse_cpm_directory_packages_props():
    xml = ('<Project>\n'
           '  <ItemGroup>\n'
           '    <PackageVersion Include="Polly" Version="8.2.0" />\n'
           '  </ItemGroup>\n'
           '</Project>\n')
    deps = da.parse_cpm(_tmp({"Directory.Packages.props": xml}) / "Directory.Packages.props")
    assert deps[0]["name"] == "Polly" and deps[0]["installed_version"] == "8.2.0"
    assert deps[0]["ecosystem"] == "nuget"


def test_nuget_legacy_xml_rejects_doctype():
    evil = ('<?xml version="1.0"?>\n<!DOCTYPE packages [<!ENTITY x "y">]>\n'
            '<packages><package id="X" version="1.0.0" /></packages>\n')
    root = _tmp({"packages.config": evil})
    raised = False
    try:
        da.parse_nuget_config(root / "packages.config")
    except ValueError:
        raised = True
    assert raised, "DOCTYPE deve ser recusado no XML NuGet legado (XXE guard)"


def test_discover_finds_legacy_nuget_without_lockfile():
    root = _tmp({
        "Legacy/packages.config": '<packages><package id="A" version="1.0.0" /></packages>',
        "Src/App.csproj": ('<Project><ItemGroup>'
                           '<PackageReference Include="B" Version="2.0.0" /></ItemGroup></Project>'),
    })
    deps = da.discover_deps(root)
    got = {(d["name"], d["installed_version"]) for d in deps if d["ecosystem"] == "nuget"}
    assert ("A", "1.0.0") in got and ("B", "2.0.0") in got
    assert all("manifest" in d for d in deps)  # manifesto anexado como nas demais



_LOCK_WITH_NESTED_WS = json.dumps({"packages": {
    "": {"dependencies": {"ws": "^8.0.0"}},
    "node_modules/a/node_modules/ws": {"version": "7.0.0"},
    "node_modules/ws": {"version": "8.0.0"},
}}, indent=2)


def _ws_vuln(eco, name, version):
    if name != "ws":
        return []
    return [{"id": "GHSA-x", "severity_text": "LOW", "cwe": None, "cvss_vector": None,
             "cvss_score": None, "fixed": "8.17.1", "references": [], "summary": "DoS"}]


def test_vuln_finding_ancorado_passa_no_gate_literal():
    import verify_evidence_literal as vel
    root = _tmp({"package-lock.json": _LOCK_WITH_NESTED_WS})
    result = da.audit(root, tier="t3-offline-snapshot", snapshot_path=None,
                      ecosystems=["npm"], vuln_of=_ws_vuln)
    lines = (root / "package-lock.json").read_text(encoding="utf-8").splitlines()
    by_version = {f["dependency"]["installed_version"]: f for f in result["findings"]}
    assert lines[by_version["8.0.0"]["line"] - 1].strip() == '"node_modules/ws": {'
    assert lines[by_version["7.0.0"]["line"] - 1].strip() == '"node_modules/a/node_modules/ws": {'
    assert vel.integrity_failures(result["findings"], root) == []
    assert result["posture"]["summary"]["unanchored"] == 0


def test_dependencia_sem_linha_sai_dos_findings():
    root = _tmp({"package-lock.json": _LOCK_WITH_NESTED_WS})
    original = da.locate_declaration
    da.locate_declaration = lambda project_root, dep: None
    try:
        result = da.audit(root, tier="t3-offline-snapshot", snapshot_path=None,
                          ecosystems=["npm"], vuln_of=_ws_vuln)
    finally:
        da.locate_declaration = original
    assert result["findings"] == []
    assert result["posture"]["summary"]["unanchored"] == 2
    assert result["posture"]["summary"]["vulnerable"] == 2  # a tabela continua completa


def test_locate_declaration_pip_e_go():
    root = _tmp({"requirements.txt": "# deps\nDjango==4.2.1\n",
                 "go.mod": "module x\n\nrequire (\n\tgithub.com/a/b v1.4.0\n)\n"})
    pip = {**da._dep("pip", "Django", "4.2.1", True), "manifest": "requirements.txt"}
    go = {**da._dep("go", "github.com/a/b", "1.4.0", True), "manifest": "go.mod"}
    assert da.locate_declaration(root, pip) == (2, "Django==4.2.1")
    assert da.locate_declaration(root, go) == (4, "github.com/a/b v1.4.0")



def test_relatorio_lista_dependencias_sem_ancora():
    import _report_data as rd
    assert rd._unanchored_limitation({"posture": {"summary": {"unanchored": 3}}})[0].startswith("3 dependência")
    assert rd._unanchored_limitation({"summary": {"unanchored": 0}}) == []
    assert rd._unanchored_limitation(None) == []


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

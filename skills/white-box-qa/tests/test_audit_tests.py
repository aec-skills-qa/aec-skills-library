#!/usr/bin/env python3
"""Self-check for the assertion census (PR-2).

Sem framework: `python3 tests/test_audit_tests.py`. Exit 0 = tudo passa.

O censo existe para matar três mentiras que a cobertura conta sozinha:

1. "80% coberto" num arquivo de teste **sem uma única asserção** — o código roda,
   a linha conta como coberta, e nada é verificado.
2. Testes desligados (`skip`/`xfail`/`@Disabled`) que ninguém vê no verde do CI.
3. Um `it.only` esquecido, que não desliga *um* teste: desliga **todos os outros**.
   A suíte de 400 vira 1, e o pipeline continua verde.
"""

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import audit_tests  # noqa: E402


def _project(files: dict[str, str]) -> Path:
    """Materializa um projeto temporário {caminho relativo: conteúdo}."""
    root = Path(tempfile.mkdtemp(prefix="wbqa_census_"))
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return root


def _census(files: dict[str, str]) -> dict:
    root = _project(files)
    try:
        return audit_tests.build_census(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_arquivo_de_teste_sem_assercao_e_denunciado():
    census = _census({
        "tests/test_real.py": "def test_soma():\n    assert 1 + 1 == 2\n",
        "tests/test_teatro.py": "def test_roda():\n    minha_funcao()\n",
    })

    assert census["files_without_assertions"] == ["tests/test_teatro.py"], \
        "um teste que só executa e não asserta infla cobertura sem verificar nada"
    assert census["test_files"] == 2
    assert census["assertions_total"] == 1


def test_only_e_separado_de_skip_porque_o_estrago_e_outro():
    census = _census({
        "src/__tests__/cart.test.ts": (
            "describe('cart', () => {\n"
            "  it.only('soma', () => { expect(total()).toBe(10) })\n"
            "  it.skip('desconto', () => { expect(x).toBe(1) })\n"
            "})\n"
        ),
    })

    assert len(census["focused"]) == 1, "it.only desliga TODO o resto da suíte"
    assert census["focused"][0]["line"] == 2
    assert len(census["skips"]) == 1, "it.skip desliga só a si mesmo"
    assert census["skips"][0]["line"] == 3


def test_skips_carregam_arquivo_e_linha_nao_so_um_numero():
    census = _census({
        "tests/test_flaky.py": (
            "import pytest\n"
            "\n"
            "@pytest.mark.skip(reason='quebrado desde 2023')\n"
            "def test_pagamento():\n"
            "    assert cobrar(100) == 100\n"
        ),
    })

    (skip,) = census["skips"]
    assert skip["file"] == "tests/test_flaky.py" and skip["line"] == 3, \
        "'5 testes pulados' não é acionável; file:line é"


def test_asserções_poliglotas_sao_reconhecidas():
    census = _census({
        "tests/test_a.py": "def test_a():\n    assert x\n",
        "src/b.test.js": "it('x', () => { expect(y).toBe(1) })\n",
        "pkg/c_test.go": "func TestX(t *testing.T) {\n\tt.Errorf(\"boom\")\n}\n",
        "src/DTest.java": "class DTest { @Test void t() { assertEquals(1, 2); } }\n",
        "spec/e_spec.rb": "it 'x' do\n  expect(y).to eq 1\nend\n",
    })

    assert census["test_files"] == 5, f"esperava 5, veio {census['test_files']}"
    assert census["files_without_assertions"] == [], \
        "cada uma dessas linguagens asserta do seu jeito; todas contam"


def test_helper_sem_teste_nao_e_acusado_de_nao_assertar():
    # Regressão de um falso positivo achado rodando o censo no repo real do CLI:
    # ele acusava test/helpers/fake-git-store.js de "não assertar nada". Verdade —
    # e irrelevante: um helper não declara teste, então não deveria estar no censo.
    census = _census({
        "test/commands.test.js": "it('x', () => { expect(run()).toBe(0) })\n",
        "test/helpers/fake-git-store.js": (
            "export class FakeGitStore {\n"
            "  constructor(head) { this.head = head }\n"
            "  async pull() { return this.head }\n"
            "}\n"
        ),
    })

    assert census["files_without_assertions"] == [], \
        "helper sem asserção é normal — acusá-lo queima a credibilidade da seção"
    assert census["test_files"] == 1
    assert census["helpers_excluded"] == ["test/helpers/fake-git-store.js"], \
        "excluído, mas listado: quem esperava 2 arquivos merece saber para onde foi o outro"


def test_asserção_comentada_nao_conta():
    census = _census({
        "tests/test_morto.py": (
            "def test_x():\n"
            "    # assert cobrar(100) == 100\n"
            "    // assert isso tambem nao\n"
            "    cobrar(100)\n"
        ),
    })

    assert census["files_without_assertions"] == ["tests/test_morto.py"], \
        "asserção comentada é asserção que não roda"


def test_node_modules_nao_entra_no_censo():
    census = _census({
        "tests/test_meu.py": "def test_meu():\n    assert 1\n",
        "node_modules/lib/__tests__/vendor.test.js": "it('x', () => expect(1).toBe(1))\n",
    })

    assert census["test_files"] == 1, "a suíte de teste de uma dependência não é a nossa"
    assert all("node_modules" not in f["path"] for f in census["by_file"])


def test_fixture_json_dentro_de_tests_nao_e_arquivo_de_teste():
    census = _census({
        "tests/test_x.py": "def test_x():\n    assert 1\n",
        "tests/fixtures/payload.json": '{"a": 1}',
        "tests/__snapshots__/x.snap": "exports[`a`] = `b`;",
    })

    assert census["test_files"] == 1, \
        "fixture/snapshot sob tests/ não é teste — contaria como 'arquivo sem asserção'"


def test_projeto_sem_teste_nenhum_declara_a_limitacao():
    census = _census({"src/app.py": "def f(): pass\n"})

    assert census["test_files"] == 0
    assert census["limitation"] == "no test files found"
    assert census["files_without_assertions"] == []



def test_chamada_de_metodo_nao_e_declaracao_de_teste():
    # Visto num backend real: `regex.test(s)` num helper virou "teste sem asserção".
    for line in ("if (/a/.test(s)) {}", "obj.it(1)", "const ok = pattern.test(value);"):
        assert not audit_tests._TEST_DECL_RE.search(line), line
    for line in ('describe.each([1])("x", () => {})', 'it.only("x", () => {})',
                 'test("x", () => {})', "  it('y', async () => {", "it 'z' do"):
        assert audit_tests._TEST_DECL_RE.search(line), line


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

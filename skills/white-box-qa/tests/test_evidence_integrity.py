#!/usr/bin/env python3
"""Self-check for verify_evidence_literal — a evidência tem que existir no arquivo.

Sem framework: `python3 tests/test_evidence_integrity.py`. Exit 0 = tudo passa.

O validator de evidências (F4.x) prova a mentira mais barata de um relatório: um
achado que cita `file`/`evidence` onde aquele trecho nunca esteve. Isto é o
checador mecânico — distinto do schema gate, que só olha o SHAPE do campo.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import verify_evidence_literal as ver  # noqa: E402


def _projeto(**arquivos) -> Path:
    """Cria um projeto temporário com os arquivos dados (nome -> conteúdo)."""
    root = Path(tempfile.mkdtemp(prefix="wbqa_ev_"))
    for nome, conteudo in arquivos.items():
        (root / nome).write_text(conteudo, encoding="utf-8")
    return root


def test_evidencia_que_existe_no_arquivo_passa():
    root = _projeto(**{"app.py": "def login(name):\n    query = \"SELECT * FROM u WHERE n='\" + name\n"})
    finding = {"id": "F1", "file": "app.py",
               "evidence": "line 2: query = \"SELECT * FROM u WHERE n='\" + name"}
    assert ver.locate_evidence(finding, root) is None


def test_evidencia_fabricada_falha():
    root = _projeto(**{"app.py": "def login(name):\n    return name\n"})
    finding = {"id": "F2", "file": "app.py",
               "evidence": "os.system(user_input)  # nunca esteve aqui"}
    assert ver.locate_evidence(finding, root) is not None


def test_arquivo_inexistente_falha():
    root = _projeto(**{"app.py": "x = 1\n"})
    finding = {"id": "F3", "file": "outro.py", "evidence": "x = 1"}
    reason = ver.locate_evidence(finding, root)
    assert reason is not None and "não existe" in reason


def test_indentacao_diferente_nao_derruba():
    # normalização de whitespace: casa mesmo com indentação diferente
    root = _projeto(**{"a.py": "if True:\n        secret = 'abc123'\n"})
    finding = {"id": "F4", "file": "a.py", "evidence": "secret = 'abc123'"}
    assert ver.locate_evidence(finding, root) is None


def test_prefixo_line_e_removido_antes_de_casar():
    root = _projeto(**{"a.py": "token = 'zzz'\n"})
    finding = {"id": "F5", "file": "a.py", "evidence": "line 1: token = 'zzz'"}
    assert ver.locate_evidence(finding, root) is None


def test_lista_de_falhas_agrega_so_os_ruins():
    root = _projeto(**{"a.py": "real = 1\n"})
    findings = [
        {"id": "ok", "file": "a.py", "evidence": "real = 1"},
        {"id": "ruim", "file": "a.py", "evidence": "fabricado = 2"},
    ]
    falhas = ver.integrity_failures(findings, root)
    assert [f[0] for f in falhas] == ["ruim"]


def test_line_declarada_que_nao_bate_falha():
    # evidence existe no arquivo, mas não na linha alegada → cai
    root = _projeto(**{"a.py": "l1\nl2\nsecret = 'x'\n"})
    finding = {"id": "F6", "file": "a.py", "line": 1, "evidence": "secret = 'x'"}
    reason = ver.locate_evidence(finding, root)
    assert reason is not None and "linha" in reason


def test_line_declarada_que_bate_passa():
    root = _projeto(**{"a.py": "l1\nl2\nsecret = 'x'\n"})
    finding = {"id": "F7", "file": "a.py", "line": 3, "evidence": "secret = 'x'"}
    assert ver.locate_evidence(finding, root) is None


def test_line_fora_de_range_falha():
    root = _projeto(**{"a.py": "so uma linha\n"})
    finding = {"id": "F8", "file": "a.py", "line": 99, "evidence": "so uma linha"}
    reason = ver.locate_evidence(finding, root)
    assert reason is not None and "range" in reason


def test_sem_line_mantem_o_comportamento_de_substring():
    # sem `line`, o check é o de PR-A: substring no arquivo inteiro
    root = _projeto(**{"a.py": "l1\nl2\ntoken = 'z'\n"})
    finding = {"id": "F9", "file": "a.py", "evidence": "token = 'z'"}
    assert ver.locate_evidence(finding, root) is None


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

#!/usr/bin/env python3
"""O teste gerado declara de onde veio o esperado: da regra ou do próprio código.

Sem framework: `python3 tests/test_generated_oracle.py`.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import write_generated_test as wgt  # noqa: E402


def test_valores_de_oraculo():
    assert wgt.valid_oracle("implementation")
    assert wgt.valid_oracle("rule:BR-001")
    for ruim in ("", "rule:", "regra:BR-1", "rule:BR 1", "implementation;rm"):
        assert not wgt.valid_oracle(ruim), ruim


def test_header_declara_oraculo_sem_perder_o_sentinela():
    texto = wgt.header("20260916-000000", "apply_discount", "rule:BR-001")
    linhas = texto.splitlines()
    assert linhas[0].startswith(wgt.SENTINEL)
    assert "# oracle: rule:BR-001" in linhas


def test_header_default_e_implementation():
    assert "# oracle: implementation" in wgt.header("20260916-000000", None).splitlines()


def test_cli_recusa_oraculo_invalido_antes_de_tocar_o_projeto():
    root = Path(tempfile.mkdtemp(prefix="wbqa_gen_"))
    content = root / "body.txt"
    content.write_text("def test_x():\n    assert True\n", encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "write_generated_test.py"), str(root),
         "--path=tests/test_x.py", "--test-root=tests", f"--content-file={content}",
         "--timestamp=20260916-000000", "--oracle=palpite"],
        capture_output=True, text=True)
    assert proc.returncode == 1, proc.stderr
    assert "oracle" in proc.stderr
    assert not (root / "tests" / "test_x.py").exists()


if __name__ == "__main__":
    for nome, t in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        t()
        print(f"  ok  {nome}")
    print("\nok")

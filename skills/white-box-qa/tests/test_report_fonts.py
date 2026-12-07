#!/usr/bin/env python3
"""Self-check do embedding de fontes do relatório (portabilidade do PDF).

Sem framework: `python3 tests/test_report_fonts.py`. Exit 0 = tudo passa.

O PDF usava as core-14 não-embutidas (Helvetica/Courier); num viewer sem uma boa
Helvetica WinAnsi, glifos acentuados/traços renderizam errado. Registrar um TTF
sob os mesmos nomes embute subset sem tocar os ~20 call sites — mas o registro tem
que degradar gracioso quando nenhum TTF existe, senão a skill quebra num host sem
as fontes.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import _report_fonts as rf  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402


def test_dir_sem_ttf_degrada_para_vazio_sem_quebrar():
    # A propriedade de segurança: host sem as fontes → [] e nenhuma exceção,
    # o render segue com as core-14 built-in.
    vazio = tempfile.mkdtemp(prefix="wbqa_fonts_")
    assert rf.ensure_embedded_fonts(font_dirs=[vazio]) == []


def test_dir_inexistente_nao_quebra():
    assert rf.ensure_embedded_fonts(font_dirs=["/nao/existe/em/lugar/nenhum"]) == []


def test_embute_quando_ha_ttf_no_sistema():
    # Best-effort: se o host tem as fontes (Windows/Arial, Linux/Liberation), os
    # nomes registrados viram TTFont de verdade. Sem fontes, a lista é vazia e o
    # teste não afirma nada além de "não quebrou" (já coberto acima).
    nomes = rf.ensure_embedded_fonts()
    assert isinstance(nomes, list)
    for nome in nomes:
        fonte = pdfmetrics.getFont(nome)
        assert isinstance(fonte, TTFont), f"{nome} deveria ser um TTF embutível"


def test_idempotente():
    # Chamar duas vezes não pode explodir (registro sobrescreve).
    a = rf.ensure_embedded_fonts()
    b = rf.ensure_embedded_fonts()
    assert a == b


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

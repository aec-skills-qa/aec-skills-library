#!/usr/bin/env python3
"""Self-check: URLs de advisory não são segredo, mas segredo dentro delas continua sendo.

Sem framework: `python3 tests/test_redaction_advisory_urls.py`. Exit 0 = tudo passa.

Numa avaliação real, o padrão de entropia redigiu 15 URLs de advisory que a própria
F3.8 emite, e o `high_risk` resultante bloqueou SARIF e PDF.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import redact_secrets as rs  # noqa: E402

GHSA = "https://github.com/advisories/GHSA-3h5v-q93c-6h6q"
OSV = "https://osv.dev/vulnerability/GHSA-3h5v-q93c-6h6q"
NVD = "https://nvd.nist.gov/vuln/detail/CVE-2024-37890"
COMMIT = "a3f5c9e1b2d4f6a8c0e2b4d6f8a0c2e4b6d8f0a2"


def _redact(value: str) -> tuple:
    finding = {"references_advisory": [value]}
    state = rs.redact([finding])
    return finding["references_advisory"][0], state


def test_urls_de_advisory_passam_intactas():
    for url in (GHSA, OSV, NVD):
        out, state = _redact(url)
        assert out == url, out
        assert state["high_risk"] is False, url


def test_hash_de_commit_passa_intacto():
    out, state = _redact(COMMIT)
    assert out == COMMIT and state["high_risk"] is False


def test_chave_aws_dentro_da_url_continua_redigida():
    out, state = _redact(GHSA + "?k=AKIAIOSFODNN7EXAMPLE")
    assert "AKIAIOSFODNN7EXAMPLE" not in out and state["high_risk"] is True


def test_token_na_query_da_url_continua_redigido():
    out, _ = _redact(GHSA + "?token=s3cr3tV4lu3Xy")
    assert "s3cr3tV4lu3Xy" not in out, out


def test_token_aleatorio_fora_de_url_continua_redigido():
    out, state = _redact("chave Zq8vK2mP9xR4tL7wN3bJ6hF1cY5dG0sA")
    assert "[REDACTED-ENTROPY]" in out and state["high_risk"] is True



def test_segredo_colado_depois_da_url_continua_redigido():
    for text in ("[GHSA](https://osv.dev/vulnerability/GHSA-3h5v-q93c-6h6q)Zq8vK2mP9xR4tL7wN3bJ6hF1cY5dG0sAz",
                 GHSA + ";Zq8vK2mP9xR4tL7wN3bJ6hF1cY5dG0sAz",
                 "https://github.com/advisories/ghp_Zq8vK2mP9xR4tL7wN3bJ6hF1cY5dG0sAzQ"):
        out, state = _redact(text)
        assert "Zq8vK2mP9xR4tL7wN3bJ6hF1cY5dG0sA" not in out and state["high_risk"] is True, out



def test_token_que_comeca_no_id_e_passa_do_fim_continua_redigido():
    out, state = _redact(GHSA + "-Zq8vK2mP9xR4tL7wN3bJ6hF1cY5dG0sAz")
    assert "Zq8vK2mP9xR4tL7wN3bJ6hF1cY5dG0sA" not in out and state["high_risk"] is True, out


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for name, func in tests:
        func()
        print(f"ok  {name}")
    print(f"{len(tests)} testes passaram")

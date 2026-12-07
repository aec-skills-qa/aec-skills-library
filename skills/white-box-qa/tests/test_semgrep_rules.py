#!/usr/bin/env python3
"""Self-check for the semgrep taint rules (PR-7).

Sem framework: `python3 tests/test_semgrep_rules.py`. Exit 0 = tudo passa.
Sem semgrep instalado, os checks empíricos são **pulados com aviso** — nunca
reportados como verdes.

**Cada regra é testada dos dois lados, e o lado seguro importa mais.**

Uma regra que acha a vulnerabilidade e também grita em cima de código correto é
pior que regra nenhuma: o leitor aprende a ignorar a seção inteira, e o achado
verdadeiro morre junto com o ruído. Por isso todo fixture vulnerável tem um par
seguro — literal constante, valor coagido para número, query parametrizada,
`shlex.quote`, `basename`, allowlist.

É também o motivo de as regras usarem `mode: taint` e não `patterns`. Um `pattern`
casa `eval($X)` sem saber de onde $X veio; o taint só alerta quando o dado **flui**
de uma fonte externa até o sink sem passar por um sanitizador. A diferença não é
estilística: sem ela, `eval("1+1")` vira um `critical` no relatório.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RULES_DIR = Path(__file__).resolve().parent.parent / "references" / "semgrep-rules"
SEMGREP = shutil.which("semgrep")


def _scan(code: str, suffix: str, rules_file: str) -> list[dict]:
    """Run semgrep with our rules over a snippet; return the findings."""
    with tempfile.TemporaryDirectory(prefix="wbqa_taint_") as tmp:
        target = Path(tmp) / f"sample{suffix}"
        target.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            [SEMGREP, "scan", "--config", str(RULES_DIR / rules_file),
             "--json", "--quiet", str(target)],
            capture_output=True, text=True, timeout=180,
        )
    if not proc.stdout.strip():
        raise AssertionError(f"semgrep não produziu saída: {proc.stderr[:300]}")
    return json.loads(proc.stdout).get("results", [])


def _ids(findings: list[dict]) -> set[str]:
    return {f["check_id"].split(".")[-1] for f in findings}


def _falsos_positivos(achados: list[dict]) -> str:
    return ", ".join(
        f"{f['check_id'].split('.')[-1]}@linha{f['start']['line']}" for f in achados)


# ── Python ───────────────────────────────────────────────────────────────────

PY_VULNERAVEL = '''
from flask import request
import os

def executar():
    cmd = request.args.get("cmd")
    return eval(cmd)

def buscar(cur):
    uid = request.args.get("id")
    cur.execute("SELECT * FROM users WHERE id = " + uid)

def pingar():
    host = request.form.get("host")
    os.system("ping " + host)

def baixar():
    nome = request.args.get("file")
    return open("/uploads/" + nome).read()
'''

PY_SEGURO = '''
from flask import request
import os, shlex

OPERACOES = {"soma", "media"}

def literal():
    return eval("1+1")

def por_allowlist():
    op = request.args.get("op")
    if op in OPERACOES:
        return eval(op)

def coagido():
    n = int(request.args.get("n"))
    return eval(str(n))

def parametrizado(cur):
    uid = request.args.get("id")
    cur.execute("SELECT * FROM users WHERE id = ?", (uid,))

def escapado():
    host = request.form.get("host")
    os.system("ping " + shlex.quote(host))

def com_basename():
    nome = request.args.get("file")
    return open("/uploads/" + os.path.basename(nome)).read()
'''


def test_python_acha_os_quatro_fluxos_tainted():
    achados = _ids(_scan(PY_VULNERAVEL, ".py", "python-taint.yml"))

    assert "wbqa-py-taint-eval" in achados, "request.args → eval é RCE"
    assert "wbqa-py-taint-sql" in achados, "request.args → SQL concatenado é injection"
    assert "wbqa-py-taint-shell" in achados, "request.form → os.system é command injection"
    assert "wbqa-py-taint-path" in achados, "request.args → open() é path traversal"


def test_python_NAO_alerta_em_codigo_correto():
    # O teste mais importante do arquivo. Uma regra que grita em cima de código
    # correto ensina o leitor a ignorar a seção — e aí o achado real morre no ruído.
    achados = _scan(PY_SEGURO, ".py", "python-taint.yml")

    assert achados == [], f"FALSO POSITIVO em código seguro: {_falsos_positivos(achados)}"


def test_python_literal_constante_nao_e_rce():
    # Exatamente o caso que um `pattern` comum erraria: eval("1+1") casa `eval($X)`,
    # mas nenhum dado externo flui até ele.
    assert _scan('resultado = eval("1+1")\n', ".py", "python-taint.yml") == []


# ── JavaScript ───────────────────────────────────────────────────────────────

JS_VULNERAVEL = '''
const cp = require("child_process");
const fs = require("fs");

app.get("/a", (req, res) => {
  const code = req.query.code;
  res.send(eval(code));
});

app.get("/b", (req, res) => {
  const id = req.params.id;
  db.query("SELECT * FROM users WHERE id = " + id);
});

app.get("/c", (req, res) => {
  const host = req.body.host;
  cp.exec("ping " + host);
});

app.get("/d", (req, res) => {
  const f = req.query.file;
  fs.readFileSync("/uploads/" + f);
});
'''

JS_SEGURO = '''
const cp = require("child_process");
const fs = require("fs");
const path = require("path");

app.get("/a", (req, res) => {
  res.send(eval("1+1"));
});

app.get("/a2", (req, res) => {
  const n = parseInt(req.query.n, 10);
  res.send(eval(String(n)));
});

app.get("/b", (req, res) => {
  const id = req.params.id;
  db.query("SELECT * FROM users WHERE id = ?", [id]);
});

app.get("/c", (req, res) => {
  const n = Number(req.body.count);
  cp.exec("sleep " + n);
});

app.get("/d", (req, res) => {
  const f = req.query.file;
  fs.readFileSync("/uploads/" + path.basename(f));
});
'''


def test_javascript_acha_os_quatro_fluxos_tainted():
    achados = _ids(_scan(JS_VULNERAVEL, ".js", "javascript-taint.yml"))

    assert "wbqa-js-taint-eval" in achados, "req.query → eval é RCE"
    assert "wbqa-js-taint-sql" in achados, "req.params → SQL concatenado é injection"
    assert "wbqa-js-taint-shell" in achados, "req.body → child_process.exec"
    assert "wbqa-js-taint-path" in achados, "req.query → fs.readFileSync é traversal"


def test_javascript_NAO_alerta_em_codigo_correto():
    achados = _scan(JS_SEGURO, ".js", "javascript-taint.yml")

    assert achados == [], f"FALSO POSITIVO em código seguro: {_falsos_positivos(achados)}"


def test_query_parametrizada_nao_e_achado():
    # A forma correta não é "sanitizada": ela simplesmente não é um sink. O dado
    # viaja como parâmetro, nunca como texto do comando.
    codigo = (
        'app.get("/x", (req, res) => {\n'
        '  db.query("SELECT * FROM u WHERE id = ?", [req.params.id]);\n'
        "});\n"
    )
    assert _scan(codigo, ".js", "javascript-taint.yml") == []


# ── C# ─────────────────────────────────────────────────────────────────────

CS_VULNERAVEL = '''
using System.Diagnostics;
using System.Data.SqlClient;
using System.IO;

public class C {
    public void Buscar(HttpRequest request, SqlConnection conn) {
        var id = request.Query["id"];
        var cmd = new SqlCommand("SELECT * FROM users WHERE id = " + id, conn);
    }
    public void Pingar(HttpRequest request) {
        var host = request.Form["host"];
        Process.Start("ping", host);
    }
    public string Baixar(HttpRequest request) {
        var nome = request.Query["file"];
        return File.ReadAllText("/uploads/" + nome);
    }
}
'''

CS_SEGURO = '''
using System.Diagnostics;
using System.Data.SqlClient;
using System.IO;

public class C {
    public void Buscar(HttpRequest request, SqlConnection conn) {
        var id = request.Query["id"];
        var cmd = new SqlCommand("SELECT * FROM users WHERE id = @id", conn);
        cmd.Parameters.AddWithValue("@id", id);
    }
    public void Pingar() {
        Process.Start("ping", "localhost");
    }
    public string Baixar(HttpRequest request) {
        var nome = request.Query["file"];
        return File.ReadAllText("/uploads/" + Path.GetFileName(nome));
    }
}
'''


def test_csharp_acha_os_fluxos_tainted():
    achados = _ids(_scan(CS_VULNERAVEL, ".cs", "csharp-taint.yml"))
    assert "wbqa-cs-taint-sql" in achados, "request.Query -> SqlCommand concatenado"
    assert "wbqa-cs-taint-shell" in achados, "request.Form -> Process.Start"
    assert "wbqa-cs-taint-path" in achados, "request.Query -> File.ReadAllText"


def test_csharp_NAO_alerta_em_codigo_correto():
    achados = _scan(CS_SEGURO, ".cs", "csharp-taint.yml")
    assert achados == [], f"FALSO POSITIVO em C# seguro: {_falsos_positivos(achados)}"


# ── As regras em si (rodam mesmo sem semgrep) ────────────────────────────────

def test_toda_regra_usa_taint_e_nao_pattern_matching():
    # A regressão que este arquivo existe para impedir. Uma regra sem `mode: taint`
    # não sabe de onde o dado veio: ela casa `eval($X)` e alerta em `eval("1+1")`.
    # É um grep com passos extras, e produz exatamente o ruído que faz o leitor
    # parar de confiar no relatório.
    for arquivo in sorted(RULES_DIR.glob("*.yml")):
        texto = arquivo.read_text(encoding="utf-8")
        regras = re.findall(r"^  - id: (\S+)", texto, re.MULTILINE)
        taints = re.findall(r"^    mode: taint$", texto, re.MULTILINE)
        fontes = re.findall(r"^    pattern-sources:$", texto, re.MULTILINE)
        sinks = re.findall(r"^    pattern-sinks:$", texto, re.MULTILINE)

        assert regras, f"{arquivo.name} não declara regra nenhuma"
        assert len(taints) == len(regras), \
            f"{arquivo.name}: {len(regras)} regras, só {len(taints)} com mode:taint"
        assert len(fontes) == len(regras), f"{arquivo.name}: regra sem pattern-sources"
        assert len(sinks) == len(regras), f"{arquivo.name}: regra sem pattern-sinks"


def test_todo_achado_carrega_cwe():
    # O SARIF usa o CWE para ranquear o alerta no GitHub Code Scanning.
    for arquivo in sorted(RULES_DIR.glob("*.yml")):
        texto = arquivo.read_text(encoding="utf-8")
        ids = len(re.findall(r"^  - id: ", texto, re.MULTILINE))
        cwes = len(re.findall(r"^      cwe: ", texto, re.MULTILINE))
        assert ids == cwes, f"{arquivo.name}: {ids} regras, {cwes} CWEs"


ESTATICOS = ("test_toda_regra_usa_taint_e_nao_pattern_matching", "test_todo_achado_carrega_cwe")

if __name__ == "__main__":
    todos = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    if SEMGREP is None:
        print("  AVISO: semgrep não instalado. Os checks EMPÍRICOS foram PULADOS —")
        print("  as regras não foram executadas nesta máquina. Não afirme que funcionam.")
        todos = [(k, v) for k, v in todos if k in ESTATICOS]
    for nome, t in todos:
        t()
        print(f"  ok  {nome}")
    print(f"\n{len(todos)} checks, todos passaram")

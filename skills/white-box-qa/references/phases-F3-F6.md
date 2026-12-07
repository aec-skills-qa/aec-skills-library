# Phases F3–F6 — Execution, Diagnosis, Report, Validation

## Sanctioned write interface (S3)

The agent has **no Write/Edit tool**. Every planned write into `evidence/<ts>/` goes through a flow script, each path-guarded by the shared `_evidence_paths.py` (rejects absolute paths, `..` traversal and symlink escape):

| Script | Writes | Note |
|---|---|---|
| `write_evidence.py <dir> <relpath> --content-file <src>` | `plan.md`, `plan_commands.json`, `report.md`, `coverage.json`, `inventory/*` | allowlisted relpaths only; refuses `metadata.json`/`findings.json`/`exec_log.jsonl`/`redaction_report.json`/`artifacts/` (each has a dedicated script) |
| `write_findings.py <dir> --content-file <payload>` | `findings.json` | validates the schema **before** replacing (atomic); invalid → exit 1, file unchanged |
| `append_exec_log.py <dir> --entry-file <entry>` | `exec_log.jsonl` | append-only; never truncates |
| `update_metadata.py <metadata.json> --set k=v` | `metadata.json` | allowlisted keys only |
| `capture_artifacts.py <dir> <plan_commands.json>` | `artifacts/*.zip` + `artifacts_manifest.json` | see F3 capture |

> **Constrained helpers, not a sandbox.** These scripts standardize and validate the sanctioned writes, but the agent still has **Bash** and is not technically prevented from writing elsewhere. Staying inside `evidence/<ts>/` and writing only through these scripts is a **contractual** obligation; a direct Bash write outside `evidence/<ts>/` is a policy violation.

### Evidence root — canonical artifacts only (B4)

`evidence/<ts>/` is **not the agent's scratch area**. Its contents are a closed allowlist of **canonical artifacts** — only what the flow scripts write:

- Root: `metadata.json`, `plan.md`, `plan_commands.json`, `coverage.json`, `exec_log.jsonl`, `findings.json`, `report.md`, `redaction_report.json`, `report-technical.pdf`, `report-management.pdf`, `dependency_audit.json`, `logic_context.json`, `rules_catalog.json`, `logic_validation.json`.
- Subdirs: `inventory/*`, `artifacts/*` (`*.zip` + `artifacts_manifest.json`) and `logs/*` — tool-native capture written by the runner itself (`<tool>.json` + `<tool>.stderr.log` + `<tool>.stdout.log`, e.g. SAST; see "SAST capture" in F3). `logs/` is the sanctioned home for the `stdout_path`/`stderr_path` an exec_log entry references.

**Forbidden inside `evidence/<ts>/`:**

- Ad-hoc generated scripts (`*.py`, `*.sh`, `*.ps1`, `*.bat`, `*.cmd`) — e.g. a `gen_findings.py` to assemble a payload. Building content is the agent's reasoning, not a loose script in the evidence dir.
- Intermediate payloads / sources (`findings_payload.json`, `report_src.md`, `cov.tmp` and the like). The `--content-file <src>` source is **scratch and lives outside** `evidence/<ts>/` (e.g. the OS temp dir); only the canonical artifact produced by `write_findings.py` / `write_evidence.py` lands in the evidence dir.

`findings.json` only via `write_findings.py`; `report.md` only via `write_evidence.py`. Any non-canonical file under `evidence/<ts>/` is a **policy violation** — fixable by contract/test today; a `validate_evidence_artifacts.py` that audits the root is a future improvement, out of v1 scope.

## F3 — Execution

**Precondition:** `metadata.json` must carry `f2_gate: "APPROVED"` (set in F2 via `update_metadata.py` after the user approves `plan.md`) and `validate_plan.py` must have exited `0`. If `f2_gate` is still `PENDING`, F3 is blocked.

**Approval must be direct, and the executor owns F3 (official model).** `f2_gate=APPROVED` is valid only from a **direct human confirmation in the executor's own context** — relayed/coordinator consent is invalid (see "Who approves and who executes" in F0–F2). When the white-box-qa-specialist runs as a Task subagent without a direct user channel, it stops at a validated F0–F2 plan + F4 diagnosis (consultant role); the **orchestrator holding the human approval** runs F3–F6 via the flow scripts.

Run **only** the commands approved in `plan.md` (all from the allowlist). For each command, append one JSON line to `exec_log.jsonl` via `append_exec_log.py <evidence_dir> --entry-file <entry.json>` (append-only; base required keys `phase`, `command`, `started_at` — `exit_code` is conditional on `status`, see protocol below).

Todos os subprocessos de tooling externo passam exclusivamente por `_safe_runner.run_argv` (`shell=False`; resolve `npm`→`npm.cmd` no Windows via `shutil.which`; timeout→exit 124, permissão→exit 126, executável ausente→exit 127). Tanto `prepare_tooling.py` quanto `install_tools.py` delegam a `_safe_runner`.

**Exact-command rule (no append, no substitution).** F3 must execute the command **string byte-for-byte as it appears in `plan_commands.json`**. Appending a flag, substituting an "equivalent variant", or silently adjusting the command in F3 is **forbidden** — even a reasonable flag like `--browsers=ChromeHeadless`. If a flag is required (e.g. a headless browser for non-interactive CI), it must already be in the F2 plan, classified by `classify_command.py` and re-validated by `validate_plan.py`. A command that needs adjustment goes back to F2, never patched at execution time.

> Enforcement note: there is no deterministic Bash wrapper intercepting execution, so this rule is **contractual on the agent**. The real guard is F2 completeness — the approved command must already be the final executable string (see the Angular/Karma rule in F2).

Any command whose plan.md row has `modifies_state: true` (`requires_extra_confirmation: true`) requires an **individual extra confirmation** before it runs — the F2 plan approval alone is not sufficient for state-mutating commands. `npx <tool>` to bypass a missing tool is forbidden: record a `limitation_if_missing` instead of installing/executing.

`exec_log.jsonl` line protocol (one object per line):

```json
{"phase": "F3", "command": "pytest --cov", "exit_code": 0, "started_at": "2026-06-17T12:00:00Z", "duration_s": 8.4, "artifact": "coverage.xml"}
```

Base required keys: `phase`, `command`, `started_at` (enforced by `append_exec_log.py`). Optional: `duration_s`, `ended_at`, `stdout_path`, `stderr_path`, `artifact`, `notes`, `limitation`.

Toda entrada com `status: "executed"` no `exec_log.jsonl` carrega `started_at` **e** `finished_at` (ISO-8601 UTC); `duration_s` é opcional e não substitui `finished_at`. Entradas sem `status` explícito são tratadas como `executed` por compatibilidade retroativa (não exigem `finished_at`). Entradas que usam o runner (`_safe_runner`) registram adicionalmente `original_executable`, `resolved_executable` e `platform`.

**`status` and `exit_code` (CA-52).** `status` is optional and ∈ `executed | skipped | failed_to_start`. A legacy entry without `status` is read as `executed` (backward-compat).
- `executed` — command ran; `exit_code` is **mandatory** (non-null).
- `skipped` — command was **planned but not executable** (a precondition or tool was missing, e.g. `node_modules/` absent so eslint cannot run). `exit_code` may be `null`, but a `limitation` explaining why is **required**. Do **not** force a fake `exit_code: -1`.
- `failed_to_start` — the runner could not launch the command (binary not found, spawn error); `exit_code` may be `null` but `limitation` or `notes` is **required**.

```json
{"phase": "F3", "command": "eslint .", "status": "skipped", "exit_code": null, "started_at": "2026-06-17T12:01:00Z", "limitation": "node_modules missing; eslint not executed"}
```

After test runs, call `normalize_coverage.py <evidence_dir> <stack>` to standardize coverage. It **prints the descriptor to stdout — it never writes a file.** To make coverage available to F6 (`build_pdf_spec.py` reads `coverage_pct` from `evidence/<ts>/coverage.json`), persist that stdout to a **scratch file outside** `evidence/<ts>/` (e.g. `<scratch>/cov.tmp` in the OS temp dir, never inside the evidence dir — see B4), then `write_evidence.py <evidence_dir> coverage.json --content-file <scratch>/cov.tmp` (`coverage.json` is allowlisted). Skipping this step is not an error — the managerial PDF degrades to `Cobertura de linhas: n/a`. A missing report yields `limitation: "no coverage report found"` — proceed without coverage; it is not an error.

**dotnet — dinâmico é SDK-only.** Só `dotnet test` (projeto SDK-style) entra no
allowlist de F3. Um projeto **.NET Framework clássico** não roda dinamicamente —
sem `msbuild`/`vstest.console` no allowlist, o runner fica `skipped` com a
limitação genérica "runner não executado", e a avaliação segue estática (varredura
autônoma F3.5) + SAST via `semgrep` (regras C#). Cobertura, quando houver, vem de
`coverage.cobertura.xml` (coverlet).

### Detalhe por linha — o que sustenta o resto (PR-0)

O `coverage.json` carrega, além dos percentuais agregados, um array `files` com o
detalhe por arquivo: `missed_lines` (as linhas que **nunca executaram**) e
`partial_branch_lines` (as linhas onde **uma das condições nunca foi tomada**). É
esse detalhe — não o percentual — que permite ranquear risco e, na leva seguinte,
gerar o teste que fecha a branch.

**Contrato de nulos, e ele é obrigatório:** `missed_lines: null` significa *"este
formato não diz"* (é o caso do Istanbul `json-summary`, que só traz percentual por
arquivo). `missed_lines: []` significa *"diz, e está tudo coberto"*. Colapsar um no
outro faz uma função aparecer como coberta porque o relatório simplesmente ficou
calado. **Nunca** trate `null` como `[]`.

### Complexidade e hotspots — o denominador da cobertura (PR-3)

"80% coberto" numa função com CCN 3 e "80%" numa com CCN 40 não são a mesma frase:
a primeira tem um caminho sem teste, a segunda tem oito. Sem complexidade, cobertura
não tem escala.

1. `lizard --csv <dir_fonte>` — read-only, não escreve nada, **precisa estar no
   `plan_commands.json`** como qualquer outro comando. Ausente → limitação
   registrada, sem instalar por conta própria (é candidato de install gated, ver
   `plan_tools.py`).
2. `parse_complexity.py <lizard.csv> <project_root>` → `complexity.json`.
3. `rank_risk.py <coverage.json> <complexity.json>` → **`hotspots.json`**, ordenado
   por `risco = CCN × fração da função nunca executada`.

O `hotspots.json` é a **fila de trabalho** das fases seguintes: é para o topo dela
que a F3.5 olha primeiro, e é dela que sai o `severity_reference` quando você
precisa justificar por que uma cobertura é ou não aceitável.

Três `basis` possíveis, e o relatório **precisa** saber distingui-los:

| `basis` | Significa |
|---|---|
| `line-detail` | contamos as linhas descobertas da própria função. Confiável. |
| `file-pct` | o formato não deu detalhe por linha; o % do arquivo inteiro serve de proxy. **Grosso.** |
| `not_in_coverage_report` | o arquivo nem aparece no relatório. Pode ser 0% (ninguém importou) **ou** exclusão por config — é **candidato**, confirme lendo, exatamente como um hit de `Grep` na F3.5. |

**Observed-stdout coverage (provenance).** When no machine-readable report exists (`coverage_pct: null`) but the test runner printed a text-summary number (e.g. Karma/Istanbul prints `Statements : 4.29%` to stdout), the orchestrator may add a **non-canonical** `observed_stdout` block to the `coverage.json` it persists, so the managerial reader does not lose the only coverage figure available:

```json
{"coverage_pct": null, "limitation": "no machine-readable coverage report found",
 "observed_stdout": {"coverage_pct": 4.29, "source": "ng test stdout text-summary", "confidence": "low"}}
```

`coverage_pct` stays the **canonical machine-readable** field; `observed_stdout.coverage_pct` is an **observed**, low-confidence read the orchestrator parses from captured stdout (`normalize_coverage.py` is **not** changed — it never parses stdout). `build_pdf_spec.py` passes both through; the managerial PDF renders the canonical pct when present, otherwise `<n>% observada via stdout` + `Fonte estruturada: indisponível`, otherwise `n/a`. It never presents the observed value as canonical coverage.

**Angular/Karma coverage (S1):** prefer a **machine-readable** report. `normalize_coverage.py` parses `lcov.info` (`lcovonly` reporter) and `coverage-summary.json` (Istanbul `json-summary` reporter), including the nested `coverage/<project>/` layout. It does **not** parse the HTML report (`coverage/**/index.html`) — HTML is a fragile fallback we deliberately do not implement. If F1 inventory shows the project's `karma.conf.js`/`angular.json` `coverageReporter` emits **only** `html`, coverage normalization degrades to a documented limitation. The skill never edits the target project to add a reporter; configuring `json-summary`/`lcovonly` is the project's responsibility (record it as a recommendation, not an action).

**Artifact capture (B3).** A state-changing command writes `coverage/`, `.angular/`, `dist/`, `node_modules/` in the **target project root**, outside `evidence/`. After such commands run, call `capture_artifacts.py <evidence_dir> evidence/<ts>/plan_commands.json` to zip a **copy** of each declared `writes_to` path into `evidence/<ts>/artifacts/` so the evidence stays self-contained. Policy:

- **Sources only from `writes_to`** in `plan_commands.json` — never arbitrary paths.
- **zip/copy** — the originals are **never moved or deleted**; `cleanup` is out of scope here (a future opt-in action with individual confirmation).
- **25 MB cap per artifact** — above it, `captured: false` + `limitation: "artifact too large; not captured"` (so `node_modules/`/large `dist/` degrade cleanly instead of bloating evidence).
- **No symlink follow** — symlinks under a source are skipped and counted (`skipped_symlinks`); a source path that escapes the project root is refused.
- **allow_missing** — a declared path that does not exist yields `exists: false` / `captured: false` + limitation, never a failure.
- Every outcome is recorded in `evidence/<ts>/artifacts/artifacts_manifest.json` (`source`, `destination`, `exists`, `captured`, `size_bytes`, `file_count`, `mode`, `cleanup_performed`, `skipped_symlinks`, `limitation`).

**SAST capture (B3/L2).** semgrep prints progress to **stderr** and the report to stdout — piping `2>&1` into the JSON file corrupts it with progress text and breaks the parse. Capture each stream separately, never mixed:

```
semgrep --json --output evidence/<ts>/logs/semgrep.json <targets> > evidence/<ts>/logs/semgrep.stdout.log 2> evidence/<ts>/logs/semgrep.stderr.log
```

- `--json --output <file>` makes semgrep write **pure JSON** to `logs/semgrep.json`; stderr (progress) goes to `logs/semgrep.stderr.log`; any stdout to `logs/semgrep.stdout.log`. **Never `2>&1` into the JSON.**
- `logs/` is a canonical evidence subdir (see "Sanctioned write interface"); the exec_log entry sets `stdout_path`/`stderr_path` to these files.
- Then `parse_semgrep.py evidence/<ts>/logs/semgrep.json` prints a deterministic summary (`results_count`, `errors_count`, `errors[]`, `limitation`) — it always exits 0 and degrades cleanly when the report is absent/unreadable (it never parses stderr).
- **`errors[]` handling:** when `errors_count > 0`, record the `limitation` in the exec_log entry (semgrep ran but parsing/rules partially failed → results may be incomplete). Optionally raise one `info` finding per error with `source=semgrep-error` in F4. A missing/unreadable report is a documented limitation, not a failure.
- `semgrep` absent → `limitation_if_missing` (never install; `npx` forbidden).

If `--no-exec`, skip F3 entirely and rely on static review only.

## F3.5 — Autonomous sweep (ALWAYS runs)

The full protocol is in **`sweep-matrix.md`**. Read it; do not improvise a grep.

This phase exists because the tools are not enough: `semgrep` may not be installed
(and `npx` is forbidden), `bandit` only sees Python, `eslint` only sees what its
rules cover, and none of them knows this project's own conventions. **F3.5 is the
agent hunting with `Grep`/`Read` on its own.**

- Runs **always** — including under `--no-exec`, and including when every external
  tool failed. It is the one phase that no missing tooling can skip.
- A `Grep` hit is a **candidate**, not a finding. What promotes it is the matrix's
  *confirm by reading* column: open the file, read the surrounding context, answer
  the question. A candidate that fails it **dies there** and never reaches
  `findings.json`.
- Findings born here carry `source: wbqa-sweep` and `sweep_id: <matrix row>`.
- Write the summary to `evidence/<ts>/inventory/sweep.md` via `write_evidence.py`:
  per sweep, pattern run, candidates, confirmed, discarded — **and why the discarded
  ones died**. A sweep that finds nothing is a result: record `0 candidates`
  explicitly, never silence.
- Log the phase in `exec_log.jsonl` (`phase: "F3.5"`, `command: "sweep:<ID>"`).

Além do sweep por leitura (S1–S14), a F3.5 roda `python3 scripts/scan_build_artifacts.py
<project_root>` quando a F1 descobriu pacotes de distribuição (`.nupkg`/`.jar`/`.war`/
`.aar`/`.zip`). Os findings emitidos (secrets em artefato empacotado, `sweep_id: S1`,
`CWE-798`) entram via `write_findings.py`, como qualquer outro achado da sweep.
Registre no `exec_log.jsonl` (`phase: "F3.5"`, `command: "scan_build_artifacts"`).
Explícito: **sem decompile de binário** — o script só varre conteúdo textual do
pacote.

### Taint tracking com o semgrep (PR-7)

A F3.5 acha `eval(x)` com `Grep`, mas para saber se `x` vem de um request ela depende
do seu julgamento. É opinião informada, não análise. As regras em
`references/semgrep-rules/` fecham isso:

```
semgrep scan --config <skill>/references/semgrep-rules/python-taint.yml --json <src>
```

Elas usam **`mode: taint`**, não `patterns` — e a diferença não é estilística. Um
`pattern` casa `eval($X)` sem saber de onde $X veio, e alerta em `eval("1+1")`. O
taint só dispara quando o dado **flui** de uma fonte externa (`request.args`,
`sys.argv`, `process.env`, `req.body`) até um sink, **sem passar por um sanitizador**
(`int()`, `shlex.quote`, `os.path.basename`, query parametrizada, allowlist).

Cobrem S2 (execução dinâmica), S3 (SQL), S8 (path traversal) e command injection, em
Python e JS/TS. **Não é poliglota** — outras linguagens continuam só com a F3.5.

A F3.5 **continua rodando** (é o fallback quando o semgrep não existe). Quando os
dois acham a mesma coisa, a regra de merge da F4 sobe a confiança para `high`.

## F3.6 — Geração de testes (SÓ com `--write`)

É a fase que muda a natureza da entrega: de *"a cobertura do módulo de pagamento é
46%"* para *"…era 46%, aqui estão os testes que a levaram a 100%, e eles rodam"*.
Sem ela, o relatório aponta o buraco e vai embora.

**Só existe com `--write`**, e depende de F2.5 (branch), PR-0 (linhas descobertas) e
PR-3 (`hotspots.json`).

### O ciclo

```
hotspots.json → pegue o topo (maior CCN × fração não executada)
  → Read a função + as uncovered_lines / uncovered_branch_lines dela
  → derive DO PREDICADO a entrada que alcança cada branch
     (`elif tipo == "debito"` nunca executou → o caso de teste é tipo="debito")
  → com rules_catalog.json: o ESPERADO vem DA REGRA (não do código) e o teste leva
     --oracle=rule:<id>; sem regra, --oracle=implementation (teste de caracterização)
  → escreva NA CONVENÇÃO DO PRÓPRIO PROJETO (a F1/S10 já extraiu os padrões)
  → write_generated_test.py   (o único script que escreve no projeto)
  → verify_generated.py       (RODE. Um teste que não roda não é entregável.)
  → re-rode a cobertura (o MESMO comando aprovado, byte-a-byte)
  → coverage_delta.py         (a prova: antes → depois, e quais linhas)
  → commit_workspace.py       (na branch wbqa/, sem push)
```

**Oráculo do teste gerado (`--oracle`).** Um teste cujo esperado vem do próprio código só
prova que o código faz o que faz — é teste de **caracterização** e sai declarado como tal
(`# oracle: implementation`). Quando a regra está no `rules_catalog.json`, o esperado vem
**dela** (`--oracle=rule:BR-001`): se esse teste falha, é candidato a `rule_violation`
(bloco `logic`, F3.9) e vai à F4.5 como qualquer achado.

### O teste gerado que falha — o caso interessante

`verify_generated.py` força o resultado em três caixas. **Não há uma quarta, e
nenhuma delas é "parece certo".**

| | |
|---|---|
| `passed` | Cobre um caminho que a suíte nunca alcançou. Mantenha, commite, e deixe o delta provar que valeu. |
| `failed` | **O código discorda do teste.** Ou você acabou de achar um **bug real** — a coisa mais valiosa que esta skill produz — ou o teste gerado está errado. **Leia o código para decidir.** Bug suspeito vira achado e vai para a **F4.5** ser refutado como qualquer outro. **Nunca entregue um teste vermelho.** |
| `error` | Nem rodou (import, sintaxe, fixture). É defeito **nosso**. Descarte. Não é achado sobre o projeto. |

### O runner tem que ser o do projeto, não um que você inventou

`python -m pytest` **não é o mesmo comando** que `pytest`: a forma de módulo põe o
cwd no `sys.path`, o console script não. Num projeto com imports enraizados no repo
(`from src.pay import ...` — o layout mais comum), o mesmo teste **passa** sob um e
**nem coleta** sob o outro. Use o comando que já está no `plan_commands.json`.

### O que a escrita não consegue fazer

`write_generated_test.py` é o **único** script que escreve dentro do projeto, e cada
regra abaixo é recusa, não aviso:

- **Nunca escreve código-fonte.** Só arquivo com nome de teste (`test_*.py`,
  `*.test.ts`, `*Test.java`…). Esta avaliação diagnostica; não conserta seu código.
- **Nunca sobrescreve um teste escrito por uma pessoa.** Arquivo gerado carrega um
  sentinel no cabeçalho; sem o sentinel, é de gente, e é intocável. (Pode
  sobrescrever a própria geração anterior — rodar duas vezes não explode.)
- **`conftest.py` não é arquivo de teste.** Sobrescrevê-lo quebraria a suíte inteira.
- Sem path absoluto, sem `..`, sem escapar da raiz do projeto, e **só em branch
  `wbqa/*`**.

E `commit_workspace.py` **jamais** usa `git add -A`: isso varreria o `.env` e os
rascunhos não commitados do usuário para dentro do nosso commit. Ele estagia os
arquivos que nós escrevemos, **por nome**, e nada mais.

## F3.7 — Mapa de superfície e taint (surface-mapper)

Despache `wbqa-surface-mapper` com o inventário F1 e os candidatos confirmados da
F3.5. Ele devolve, por candidato: `reachable`, `exploitability` (`likely` ou
`theoretical` — **nunca** `proven` aqui), `attack_path[]` e `suggested_severity`.

Funda a saída em `findings.json` com `source: wbqa-surface`. Um candidato
`reachable: false` (cadeia morre em constante) **não** vira achado de risco —
registra-se como `finding_type: informational` ou some. Registre a fase no
`exec_log.jsonl` (`phase: "F3.7"`, `command: "wbqa-surface-mapper"`, `dispatch:
"agent"` — ou `"inline"` se você mesmo fez a passada; ver o contrato de dispatch
na F4).

É read-only e roda sempre que houver candidatos de segurança — não depende de
`--write` nem de `--exploit`. A limitação vale a mesma da sweep: taint é
**raciocínio por leitura**, não análise de fluxo de dados sã; cadeia que não pôde
ser lida inteira sai `theoretical`, não `likely`.

## F3.8 — Auditoria de dependências (dependency-auditor)

Despache `wbqa-dependency-auditor` com o inventário F1 (lockfiles/manifests por
ecossistema: npm, NuGet, Maven, Gradle, pip, Go). Em toda run ele responde:

- **É vulnerável?** — há CVE/GHSA conhecido para a versão instalada. É esta que
  pode virar achado grave, e é a checagem que sempre roda.
- **Está defasada?** — versão instalada vs. versão mais recente do ecossistema.
  Sozinha, nunca é `critical`/`high` — sairia `finding_type: informational`. No
  tier online (T2), o CLI resolve "latest" por registry (`_latest_source.latest_of`,
  ligado em `main()`) e a checagem é real. Offline (T3), `latest_of=None` e a
  postura mostra "não avaliada" em vez de um "0" que nunca foi checado (ver §19 e
  o resumo gerencial). Limitação: para Maven o registry busca só por artifactId
  (o inventário não guarda groupId) — best effort, pode ficar ambíguo ou vazio.
  Limitação: para NuGet, "latest" é a última versão estável — prereleases
  (ex.: `-preview`) são ignoradas.

### Cascata de tiers e consentimento de rede

O auditor roda `python3 scripts/dependency_audit.py --tier=<t2-osv-api|t3-offline-snapshot>
[--snapshot <osv_snapshot_path>] [--ecosystems npm,nuget,maven,gradle,pip,go]` por
ecossistema declarado. `--tier` só aceita os tokens LONGOS acima — um token curto
(`t2`, `t3`) ou desconhecido é rejeitado com erro em stderr e saída não-zero, nunca
silenciosamente vira zero achados. A cascata é **T2 OSV API → T3 snapshot offline**
(o OSV já cobre todos os ecossistemas desta fase; ferramenta nativa por-ecossistema
é um possível enrich futuro, não uma tier hoje), e a decisão de qual tier usar
acontece **no gate F2**, junto com o resto do plano — não em silêncio no meio da F3.8:

| Tier | O que faz | Precisa de rede? |
|---|---|---|
| `t2-osv-api` | Consulta a OSV.dev API diretamente. | **Sim** — só com consentimento (`--deps-online` ou `deps_online: true` no `wbqa.config.json`, confirmado no gate). |
| `t3-offline-snapshot` | Lê um snapshot OSV local (`osv_snapshot_path`). | Não. |

**Offline (T3) é o padrão.** Sem consentimento de rede — nem a flag, nem a config,
nem confirmação explícita no gate — a F3.8 nunca sobe para T2. **A F3.8 roda
sempre**, mesmo sem nenhum consentimento e sem snapshot: nesse caso ela inventaria
as dependências e registra `limitation: "vulnerability check could not run"`, do
mesmo jeito que a F3.5 nunca fica sem rodar por falta de tooling.

`t1-native` segue reservado no enum de `provenance_tier` do schema (forward-compat,
harmless) mas não tem resolver no script — não é uma tier utilizável hoje.

### Proveniência por achado

Cada achado carrega o `dependency` block (`ecosystem`, `name`, `installed_version`,
`direct`, `provenance_tier`, `fixed_version`, `latest_version`) — `provenance_tier`
∈ `{t1-native, t2-osv-api, t3-offline-snapshot}` identifica **de qual tier** veio o
dado, para que o relatório nunca misture "OSV confirmou" com "snapshot local, pode
estar desatualizado" sob a mesma confiança.

Achados nascidos aqui carregam `source: wbqa-dependency-audit` — **sem `sweep_id`**:
a F3.8 não é uma linha da matriz de varredura da F3.5 (`sweep-matrix.md`), é uma
auditoria dedicada com o próprio agent e o próprio script.

### Vulnerabilidade crítica/alta vai ao refuter, sem `refutation` própria

Um achado de dependência vulnerável com severidade `critical`/`high` (derivada de
CVSS/GHSA) segue o **mesmo caminho de qualquer outro achado grave**: entra em
`findings.json` **sem** o campo `refutation` preenchido pelo auditor, e só a F4.5
(`wbqa-refuter`) decide `survived`/`refuted`/`inconclusive`. O `wbqa-dependency-
auditor` não se auto-valida — a proveniência (comando rodado / tier consultado) só
sustenta o achado; não substitui a refutação adversarial.

Dependência **defasada** (sem CVE) nunca chega à F4.5: sai direto como
`finding_type: informational`, mesmo princípio dos achados de manutenibilidade (P3).

### Artefato

A saída bruta do `dependency_audit.py` é persistida em
`evidence/<ts>/dependency_audit.json` (via `write_evidence.py`) — é dela que a §19
do relatório (posture de dependências) lê tier usado, contagem por severidade e a
tabela de dependências auditadas. Registre a fase no `exec_log.jsonl`
(`phase: "F3.8"`, `command: "wbqa-dependency-auditor"`, `dispatch: "agent"|"inline"`).

**O parse de manifesto é assistido, não exaustivo:** `parse_pip` cobre pins `==`,
pisos `>=`/`~=`; `parse_gradle` exige literal de versão inline no `.gradle(.kts)`
(sem version catalogs); `parse_maven` remove só o namespace `xmlns` default do
`pom.xml`. NuGet cobre `packages.lock.json` e, sem lockfile, os manifestos
legados `packages.config`, `*.csproj` (`PackageReference`) e
`Directory.Packages.props` (Central Package Management). Um manifesto fora
desses formatos passa sem gerar dependência.

**Explícito: a F3.8 nunca atualiza nem corrige dependência.** É diagnóstico —
detecta e reporta desatualização/vulnerabilidade, nunca roda `npm update`/`nuget
update`/equivalente, nunca edita lockfile ou manifest. O mesmo limite de
read+diagnose que vale para o resto da skill.

## F3.9 — Validação de regras e lógica (logic-validator)

Cobertura diz o que executou, não se está certo. A F3.9 compara o código com as regras
de negócio — e diz de onde cada regra veio. Read-only, **roda sempre** (inclusive com
`--no-exec`: sem hotspots, os alvos vêm de `critical_paths`). Protocolo por eixo:
`references/logic-matrix.md`.

1. **Monte o contexto (determinístico):**
   `python3 scripts/build_logic_context.py <evidence_dir> <project_root> --config=<wbqa.config.json>`
   → grave a saída como `logic_context.json` via `write_evidence.py`. Ele cruza
   `hotspots.json`, `coverage.json`, `mutation.json` (sobreviventes),
   `inventory/test_census.json` e `findings.json`; artefato ausente vira `limitation`,
   nunca erro.
2. **Despache `wbqa-logic-validator`** via Task com: `logic_context.json`,
   `business_rules` e `business_rules_sources` do config, contexto do gate F2, escopo do
   `plan.md` e os candidatos descartados da F3.5.
3. **Persista o catálogo:** `rules_catalog` da resposta → `rules_catalog.json` via
   `write_evidence.py`; valide com
   `python3 scripts/validate_rules_catalog.py <evidence_dir> <project_root>`. Exit 1 =
   catálogo inválido: corrija a entrada ou remova a regra sem fonte — nunca siga com ela.
4. **Funda os achados** com `write_findings.py` (`source: wbqa-logic`,
   `category: business-logic`, bloco `logic`). O writer recusa `rule_violation` cuja
   regra não está no catálogo ou cuja proveniência não bate.
5. **Grave `logic_validation.json`** via `write_evidence.py`:
   `{"rules_total", "rules_by_source": {"config", "doc", "test", "code"},
   "targets_analyzed", "axis_counts", "untested_files", "external_oracle",
   "limitations"}` — `external_oracle` é `true` quando `config + doc > 0`;
   `untested_files` vem do `logic_context.json`; `axis_counts` sempre com L1–L8.
6. **Registre** no `exec_log.jsonl`: `phase: "F3.9"`, `command: "wbqa-logic-validator"`,
   `dispatch: "agent"` (ou `"inline"`), `artifact` com a saída bruta em
   `chat-session-resources/wbqa-logic-validator-output`.

Sem regra de fonte `config`/`doc`, a F3.9 roda assim mesmo, mas só produz
`internal_inconsistency` e `logic_gap` — e o relatório (§20) e o F7 declaram a
ausência de oráculo externo. Críticos e altos seguem para F4.4 e F4.5 como qualquer
outro achado.

## F4 — Diagnosis

Delegate via Task in **DIAGNOSTICS_ONLY** mode, each with `hard_constraints`: no Write/Edit, no fix, no commit.

- `security-auditor` — STRIDE/OWASP, vulnerable patterns.
- `wbqa-code-reviewer` — code risks, test coverage gaps.

Optionally invoke `autoresearch:security` for an extra STRIDE/OWASP pass.

### F4.1 — Auditoria `aec-security-audit` (padrão; `--no-cloudflare` pula)

Roda junto com o `security-auditor`, no mesmo escopo do `plan.md`. A skill é derivada de
`cloudflare/security-audit-skill` (ver `skills/aec-security-audit/NOTICE.md`) e exige `Task` e Node.
O `security-auditor` é read-only e não a executa: quem executa é o orquestrador.

1. Execute `aec-security-audit` em **modo de auditoria completa** (a chamada da F4 já é o pedido explícito), sempre com o perfil **`quick`** e um `budget` gravado em `run-metadata.json`: **10** agents até 100 arquivos de código em escopo, **14** até 500, **20** acima disso. A skill reserva 6 antes de qualquer hunter (4 de recon, 1 critic, 1 verifier), então sobram 4, 8 e 14 hunters. Em repo com menos de ~30 arquivos de código, prefira `--no-cloudflare`.
   - **Quem grava os relatórios é o orquestrador** (loop principal): `REPORT.md`, `FINDINGS-DETAIL.md` e `run-metadata.json` são escritos a partir do que os subagents devolvem como texto. Subagent não grava relatório.
   - **Saída de agent:** extraia o único bloco JSON da resposta e descarte a prosa ao redor. Zero ou dois ou mais blocos JSON = resultado inválido: redespache a unidade uma vez; se falhar de novo, marque-a `deferred` com o motivo `invalid_agent_output`. Recalcule `reviewed_paths` como a união das checks antes de atualizar o ledger da skill.
   - Guarde o diretório de saída da skill fora do alvo e **copie `findings.json`, `coverage-ledger.json` e `run-metadata.json` para `chat-session-resources/aec-security-audit/` dentro do evidence dir** (o ledger só aceita `artifact` ali; o relatório lê o `run_status` dessa cópia).
2. Valide: `node validate-coverage-ledger.cjs <coverage-ledger.json>` e `node validate-findings.cjs <findings.json>`. Os validadores desta cópia funcionam no Windows; falha de validação **derruba a etapa** — não use achado não validado.
3. Converta: `python3 cloudflare_findings_adapter.py <findings.json> <project_root> <payload.json>`. Só `confirmed` vira achado de segurança; `needs_validation` vira `info`/`unverified`; `rejected` é descartado; achado cuja linha não existe no projeto sai em `skipped` no resumo — cite-o no relatório.
4. Funda o payload com o do `security-auditor` pela regra de merge abaixo. O `source` já é `security-auditor`; a prova de proveniência é a entrada do `security-auditor` no ledger.
5. Registre no `exec_log.jsonl` via `append_exec_log.py`: `phase: "F4.1"`, `command: "aec-security-audit"`, `dispatch: "agent"` (ou `"inline"`), `artifact` = a cópia do `findings.json` no evidence dir, `exit_code` do último validador. Como os demais subagents, `append_exec_log.py` rejeita a entrada `executed` sem artefato existente ou com duração zero. **Sem sandbox imposto pelo SO** (ex.: Windows sem Docker), a skill não consegue promover nada a `confirmed`: grave na mesma entrada `limitation: "sem sandbox do SO: F4.1 entrega no máximo needs_validation"`; o relatório repete essa linha nas limitações.
6. **Só conta como executada com `run_status: "complete"`.** Se a cópia de `run-metadata.json` faltar ou disser `incomplete`, o relatório sai com o banner **AVALIAÇÃO PARCIAL** citando o `incomplete_reason`.
7. **Não rodou** por falta de `Task`/Node, validador reprovado ou erro da skill: registre `status: skipped` com `limitation`; o relatório sai com o banner **AVALIAÇÃO PARCIAL** (`assessment_degradation` deriva isso do ledger). Com `--no-cloudflare`: registre `skipped` com `limitation: "--no-cloudflare"` e **não** marque PARCIAL.

Achados `critical`/`high` desta etapa seguem para F4.4 e F4.5 como qualquer outro.

> **A F4 é obrigatória e não pode ser pulada em silêncio.** Ela É o diagnóstico —
> sem ela a avaliação é só a saída crua das ferramentas. Num harness que não roteia
> um subagent **nomeado** (visto no GitHub Copilot, onde o alias `agent` pode não
> despachar um agent específico), o dispatch via Task **não** é o único caminho:
> execute você mesmo a **mesma** passada, **inline**, aplicando o critério de cada
> reviewer (o conteúdo de `security-auditor` e de `wbqa-code-reviewer`), com os
> mesmos `hard_constraints`. Registre no ledger como `status:"executed"`,
> `command:"security-auditor"` / `command:"wbqa-code-reviewer"`, **e
> `dispatch:"inline"`** — `append_exec_log.py` rejeita uma passada de subagent sem
> `dispatch`. A via inline é legítima; o que o ledger não pode é registrar
> `dispatch:"agent"` para uma passada que o harness nunca despachou. Só marque
> `status:"skipped"` (com `limitation`) se, por nenhuma via — nem dispatch nem
> inline — a passada rodou; nesse caso `assessment_degradation` marca a avaliação
> como **PARCIAL** e o aviso sobe ao topo do relatório e dos dois PDFs. O relatório
> nunca sai como completo quando um reviewer não rodou.

### Dispatch contract — what the reviewer receives

A free-form prompt gets a free-form answer. Every dispatch carries, explicitly:

1. **Scope** — the file list from the approved `plan.md`, never "the project".
2. **What already ran** — the `exec_log.jsonl` commands and their exit codes, so
   the reviewer does not re-derive what the tools already said.
3. **Machine findings** — `logs/semgrep.json` results, `logs/npm-audit.json`
   counts, `coverage.json`. The reviewer's job is what the tools *cannot* do.
4. **The F3.5 candidates you discarded, and why.** Without this the reviewer
   re-raises exactly what you already refuted by reading.
5. **The architecture context from the F2 gate** — `repo_kind`,
   `server_side_authz`, `has_unit_tests`. A reviewer that does not know the backend
   enforces authz will report every client-side control as critical.
6. **`hard_constraints`** — read-only, no fix, no commit, output as JSON.
7. **Persistência da saída** — grave a resposta bruta do reviewer em
   `chat-session-resources/<reviewer>-output` dentro do evidence dir e cite esse
   caminho no campo `artifact` da entrada de ledger. `append_exec_log.py` rejeita
   uma entrada de subagent sem `artifact` existente: sem a saída persistida não há
   como distinguir um reviewer que rodou de um que foi apenas declarado.
8. **Resultados da F3.9** — `logic_context.json`, `rules_catalog.json` e os achados
   `source: wbqa-logic`. O reviewer cruza (risco de código num alvo com mutante
   sobrevivente ou ramo não coberto ganha confiança) e não re-relata o que a F3.9 já
   registrou.

### Merge rule — deterministic, not a judgement call

Two reviewers will report the same thing in different words, and will disagree on
severity. Resolve it mechanically, never by "picking the better one":

- **Identity:** same `file` + same `line` + same `category` = the same finding.
  When `line` is null on both, same `file` + `category` + overlapping `evidence`.
- **Severity:** the **highest** of the two. Downgrading is what F4.5 is for, and it
  needs an argument — a merge is not the place to lose a `critical`.
- **Confidence:** both reviewers agree → `high`. Only one raised it → `medium`.
  They disagree on severity → `medium`, and **record the disagreement** in
  `root_cause_hypothesis`. A silent disagreement is information destroyed.
- **`source`:** all contributing reviewers, comma-separated. Provenance is per
  source, so every one of them must be proven to have run.

## F4.6 — Validação de exploit em sandbox (SÓ com `--exploit`)

Prova, com PoC real, que um candidato `likely` da F3.7 é explorável — **dentro de
um container Docker isolado, nunca no host**. Gated por três vias (bloco
`exploit_scope` no `wbqa.config.json` + flag `--exploit` + opt-in por classe;
`authz_escalation` tem toggle próprio). Falta qualquer uma → o candidato é pulado.

Config exigida:

```jsonc
"exploit_scope": {
  "target_build":  "docker build -t wbqa-target .",  // como CONSTRUIR a imagem
  "target_image":  "wbqa-target",                     // qual imagem RODAR
  "classes":       ["rce", "sqli", "path_traversal"], // opt-in por classe
  "authz_escalation": true                            // toggle próprio p/ priv-esc
}
```

Despache `wbqa-exploit-runner`, que chama `run_exploit_poc.py`:
- Sobe a imagem com `docker run -d --network none --rm` — o PoC **não alcança a rede
  real**; o FS é efêmero; o teardown é **garantido** (`finally`), inclusive em
  exceção.
- Dispara o `probe_command` do candidato (payload benigno que devolve um `marker`
  único **dentro do container**). Marker de volta → `exploitability: proven` +
  `poc_evidence` redigido.
- Grava `{"phase":"F4.6","command":"wbqa-exploit-runner","status":"executed"}` no
  `exec_log.jsonl` — **essa entrada é a proveniência que o `write_findings` exige
  para aceitar um `proven`**. Sem Docker/gate → `status:"skipped"`, o achado fica
  `likely`, e `assessment_degradation` sobe o banner "exploitabilidade não foi
  validada".

Priv-esc é **nível-aplicação** (forjar role/JWT → rota admin na app dentro do
container). Nunca escala no SO do host. Vem **antes** da F4.4 para que o `proven`
passe pelo mesmo gate de validação e refutação que qualquer achado.

## F4.4 — Validação de evidências (evidence-validator), antes de refutar

Antes do refuter, rode o gate de integridade mecânico e despache o validador:

1. `python3 scripts/verify_evidence_literal.py evidence/<ts>/findings/findings.json <project_root>`
   — qualquer achado cujo `evidence` não exista no arquivo citado **cai aqui**.
2. Despache `wbqa-evidence-validator` com `findings.json` e o `exec_log.jsonl`. Ele
   aplica os quatro checks (integridade, proveniência, coerência, higiene) e
   devolve `pass`/`drop`/`downgrade` por achado.
3. Registre a fase no `exec_log.jsonl` (`phase: "F4.4"`,
   `command: "wbqa-evidence-validator"`, `dispatch: "agent"|"inline"`). **Essa
   entrada é a prova da fase**: sem ela o `self_assess.py` marca
   `integridade_evidencia` como N/A — um `validator_drops` autodeclarado não vale
   nota (na run 20260721-080923 a fase não rodou e ainda assim levou 20 dos 85
   pontos aplicáveis). A F4.4 também entra na lista de fases obrigatórias do
   scorer: puli-la derruba `completude_fases`, não a melhora.

Achado `drop` é **removido** antes do refuter e do relatório. `exploitability:
proven` sem entrada `executed` do `wbqa-exploit-runner` no ledger é rebaixado —
nunca chega ao relatório como `proven`. Só então segue para a F4.5 (refutação
adversarial).

## F4.5 — Adversarial refutation (MANDATORY for critical/high)

Finding a bug and then agreeing with yourself is not verification. Every
`critical`/`high` finding is dispatched — **one finding per dispatch** — to
`wbqa-refuter` via Task, whose entire job is to **destroy it**.

The refuter attacks in a fixed order: is the code even reachable · is there an
upstream guard the author missed · does the framework already mitigate this in the
version actually installed · is the input really external · is this a production
path or a dev/test one · does the *severity* hold even if the finding does.

What comes back lands in the finding's `refutation` object:

```json
"refutation": {
  "verdict": "survived | refuted | inconclusive",
  "by": "wbqa-refuter",
  "argument": "what was tried to knock it down, and what happened"
}
```

- **The refuter's default is `refuted`.** A finding survives only if a real attempt
  failed to break it. "I didn't find anything against it" after a glance is
  `inconclusive`, not `survived`.
- A **`refuted`** finding may not keep shipping as `critical`/`high` — downgrade it
  or withdraw it. `validate_report_schema.py` rejects the file otherwise.
- `survived` is the strongest proof of confirmation the assessment can produce: it
  alone satisfies the `confirmed` proof rule (below).
- An `inconclusive` verdict is honest, and it caps the finding at
  `partially_verified` — it must say **what was missing** to judge.

Log each refutation dispatch in `exec_log.jsonl` (`phase: "F4.5"`,
`command: "wbqa-refuter"`), same ledger as every other dispatch.

**Record each reviewer dispatch in the ledger.** When you dispatch a reviewer above, append an F4 entry to `exec_log.jsonl` via `append_exec_log.py` — `{"phase":"F4","command":"<reviewer-name>","started_at":"<ts>","status":"executed","exit_code":0}` (use `status:"skipped"` + `limitation` if it did not run). This is the durable, auditable proof that the reviewer ran.

### Achados de cobertura — determinísticos, não a olho (PR-4)

Rode `coverage_findings.py <evidence_dir> <coverage.json> --census=<test_census.json>
--config=<wbqa.config.json>` e **funda a saída** com os achados dos reviewers antes
do `write_findings.py`. Você **não** classifica cobertura à mão — mesmo princípio do
`classify_command.py`: onde a regra é mecânica, quem decide é o script.

Ele emite três coisas que a cobertura sozinha esconde:

- **arquivo de caminho crítico abaixo da meta** → `high` (ou `critical` a 0%), pela
  tabela do veredito em F5. Sem `critical_paths` declarado: `info`.
- **teste focado** (`it.only`, `fdescribe`) → `high`. Ele não desliga *um* teste:
  desliga **todos os outros**. A suíte de 400 vira 1 e o pipeline continua verde.
  Isto **não** é rebaixado por `has_unit_tests: false` — a declaração explica a
  *ausência* de teste, não um teste que existe e sabota os demais.
- **arquivo de teste sem asserção alguma** → `medium`. Executa o código e não
  verifica nada; infla a cobertura sem proteger contra regressão.

Esses achados saem com `verification_status: confirmed` (a prova é o `commands_run`
— os números vieram de um comando que rodou) e **sem `refutation`**. Um `critical`/
`high` de cobertura é barrado pelo `validate_report_schema.py` no F6 até passar pela
F4.5, igual a qualquer outro. **O script propõe a severidade; ele não a ratifica.**

### Achados de manutenibilidade — informativos (P3)

Depois que `complexity.json` estiver disponível (PR-3, ver F3), rode
`python3 scripts/maintainability_findings.py <evidence_dir> <complexity.json>` e
grave a saída em `findings.json` via `write_findings.py`, junto com os achados dos
reviewers. Registre no `exec_log.jsonl` (`phase: "F4"`,
`command: "maintainability_findings"`).

São achados **determinísticos** (long-method/high-complexity a partir do
`complexity.json` medido) e saem sempre com `finding_type: informational` /
`severity: low` — não pesam no veredito GO/NO-GO. Os smells que exigem leitura
(God Class, Feature Envy, Data Clumps, violações SOLID) não vêm daqui; são
guidance do `wbqa-code-reviewer` (ver o agent), com o mesmo `category:
maintainability` / `finding_type: informational`.

Consolidate every finding into `findings.json` following `findings-schema.md`, writing it via `write_findings.py <evidence_dir> --content-file <src> [--reviewer <name> ...]`. A finding whose `source` is an F4 reviewer (`wbqa-code-reviewer` / `security-auditor` / `error-diagnostician-specialist` / `autoresearch:security`) is **rejected unless that reviewer is proven to have run** — proof is the union of the **exec_log F4 dispatch ledger** (preferred, registered) **and** any `--reviewer` declaration. Never attribute a finding to a reviewer that did not run. Tool sources (e.g. `bandit`, `semgrep`, `semgrep-error`) need no proof. Schema- **and** provenance-validated before it lands.

**Verification contract.** A finding is **not** a bare hypothesis. Every finding must carry a `verification_status` (`confirmed` | `partially_verified` | `not_reproduced` | `unverified`) reached through a real cycle: detect → investigate in the code → try to reproduce/confirm → classify `confidence` → report. Schema rules (`validate_report_schema.py`, enforced by `write_findings.py`):

- `verification_status` is **required** and from the allowed set.
- A **critical/high** finding must document a verification *attempt* in `verification_method` — it may never ship as a bare hypothesis.
- A `not_reproduced`/`unverified` finding must explain `why_not_fully_verified`.
- `confidence` (`high`/`medium`/`low`), `replication_steps`, `commands_run` are optional supporting fields.

**`confirmed` costs proof, not a sentence.** The contract used to check only that
`verification_method` was *filled in* — so the same agent that raised the finding
could declare it confirmed in prose and the gate waved it through. Now
`verification_status: confirmed` is accepted only with at least one of:

- **`commands_run`** — a command ran and its output backs the claim; or
- **a located literal** — a real source `line` (an int, never the fabricated
  `line: 1`) plus the `evidence` snippet found there. This is what proves a
  statically-read finding, like a hardcoded secret; or
- **a survived refutation** — `refutation.verdict == "survived"` (F4.5).

Without any of the three, the honest status is `partially_verified`.
`validate_report_schema.py` enforces this, so a self-declared `confirmed` fails
the F6 gate and nothing is written.

Investigate before reporting: a CVE inferred from `package.json` alone is at most `partially_verified` until `npm audit` confirms it; an XSS should validate source→sink + missing sanitizer; "0 tests" should attempt real discovery. A critical/high finding still left `unverified` is a **confidence risk** in the report, not a strong final recommendation. `false_positive_risk` stays — the assessment is assisted (non-exhaustive) — but it no longer stands alone.

**Line discipline (L3).** Set `line` only when you know the real source line. When the line is unknown — typical for static/semgrep findings reported at file granularity — omit it or set `line: null`; **never fabricate `line: 1`** as a placeholder. The mandatory `evidence` snippet/pattern is what locates such a finding. The technical PDF renders `file:line` when a line exists and `file` alone when it is null.

**Embasamento de severidade (`severity_reference`).** Todo achado deve carregar o lastro que justifica a severidade atribuída: norma oficial, ISO, CVE, CWE ou regra de negócio identificada no projeto. Registre em `severity_reference` (string, campo opcional). Quando não houver lastro identificado, omita o campo ou defina como `null` — o relatório exibirá automaticamente "não identificado — severidade a confirmar". Nunca invente uma referência; se o embasamento não puder ser confirmado neste ciclo, deixe o campo ausente/null e detalhe o achado no `evidence`/`root_cause_hypothesis`. O enum `severity` permanece intacto — apenas `severity_reference` sinaliza a confiança no enquadramento.

**Achados de cobertura e `has_unit_tests`.** Leia `metadata.has_unit_tests` antes de consolidar findings de cobertura. Quando o valor é `"false"` (time declarou no gate F2 que não mantém testes unitários), achados de `category: coverage` referentes especificamente à ausência ou baixa cobertura de **testes unitários** devem ser classificados com `severity: info`. Achados `info` são informativos — não disparam NO-GO nem "GO com ressalvas" na heurística de veredito. A cobertura continua sendo mapeada normalmente; apenas a severidade reflete a decisão de projeto registrada no gate. Achados de outros tipos de cobertura (branches, integração) ou de outros `category` não são afetados por este flag.

### Flaky — a suíte que passa verde tendo falhado (PR-9)

A suíte roda **uma vez**. Um teste que passa 1 em cada 3 execuções entra no relatório
como verde, e nem a cobertura nem o veredito o pegam.

Rode a suíte N vezes (o **mesmo** comando aprovado, byte-a-byte) guardando cada
junit-xml, e cruze:

```
python3 scripts/detect_flaky.py <run1.xml> <run2.xml> <run3.xml>
python3 scripts/flaky_findings.py <flakiness.json>   →  achados `category: flaky`, medium
```

Três distinções que o script faz e você não deve desfazer:

- **Falhar sempre não é flaky.** É um teste quebrado — um bug conhecido. Flaky é o que
  **oscila**, e é invisível justamente por isso.
- **`skipped` não é falha.** É ausência de resultado. Um teste pulado no Windows e
  executado no Linux não é flaky; contá-lo como falha inventaria um achado.
- **Menos de 2 rodadas → limitação declarada**, nunca "0 flaky". "Não medi" e "medi e
  não achei" são coisas diferentes, e o relatório precisa dizer qual das duas.

Custo: N× o tempo da suíte. Por isso é opt-in, não default.

### Diff, baseline e o contrato de CI (PR-8)

Sem isto, o primeiro run despeja 200 alertas no Code Scanning e ninguém olha o 201º.

| | |
|---|---|
| `scope_diff.py --base=<ref>` | Escopo = `git diff --name-only <base>...HEAD` (**três** pontos: merge-base). **Nunca chuta a base** — sem `--base` e sem upstream configurado, ele **recusa**. Chutar `origin/main` avaliaria o escopo errado em silêncio. |
| `baseline.py <findings.json> --baseline=<anterior.json>` | Suprime achado pré-existente. Fingerprint por `(file, category, cwe, hash do evidence normalizado)` — **nunca pela linha**, que desloca no primeiro refactor e invalidaria o baseline inteiro. **Suprimido não é sumido:** o sumário diz quantos e quais. |
| `ci_exit.py <findings.json>` | `0` GO · `10` GO com ressalvas · `20` NO-GO · `2` erro interno. |

O `ci_exit` **não recalcula o veredito** — importa o de `_report_model`, o mesmo que
os PDFs usam. Duas implementações da mesma regra não divergem no dia em que você
escreve a segunda; divergem meses depois, quando alguém mexe em `residual_severity`
num lado só. E aí o pipeline diz GO enquanto o PDF entregue ao PO diz NO-GO.

Um `findings.json` corrompido é **exit 2**, nunca `0`. O pior modo de falha possível
seria o pipeline promover para produção porque o arquivo estava ilegível.

## F5 — Report

Generate `report.md` from `findings.json`, writing it via `write_evidence.py <evidence_dir> report.md --content-file <src>`. Both are canonical sources of truth. Use `report-template.md` for structure. The report header must state **"Avaliação Assistida"** plus the non-guarantee note.

**Veredito Go/No-Go (regra canônica).** O `report.md` deve incluir no `## Resumo executivo` a linha `**Status:**` com o veredito derivado exclusivamente de `findings.json`: `critical > 0 → NO-GO`; senão `high > 0 → GO com ressalvas`; caso contrário `GO`. Não recomputar em outras seções — um único bloco `**Status:**` no resumo executivo é a fonte canônica para todo o documento. Esta regra é idêntica à usada pelos PDFs (`_verdict()` em `_report_model.py`).

**Cobertura no veredito (PR-4).** A regra acima continua sendo **a única** — o veredito lê `findings.json` e nada mais. O que mudou é que a cobertura agora **produz achado** (`coverage_findings.py`, ver F4), então ela pesa pelo mesmo caminho que todo o resto, sem regra paralela.

A escalada é destravada por **declaração humana, nunca por inferência**:

| Situação | Severidade |
|---|---|
| `critical_paths` **não declarado** no `wbqa.config.json` | `info` — não sabemos o que importa aqui, e não chutamos. Veredito não muda. |
| arquivo em `critical_paths` com **0%** | `critical` |
| arquivo em `critical_paths` **abaixo da meta** (`thresholds.lines_pct`) | `high` |
| `has_unit_tests: false` no gate F2 | rebaixa **só** os achados de *ausência* de cobertura para `info` |

Um módulo de pagamento a 0% de cobertura trava o release. Um botão sem teste, não — e sem a declaração do time, o script não tem como saber a diferença. É o mesmo princípio do `server_side_authz`: **sem declaração, `unknown`**.

**Seção informativa de unit tests.** Quando `metadata.has_unit_tests` for `"false"`, adicionar ao `report.md` a seção `## Cobertura de Testes Unitários (Informativo)` (ver `report-template.md`) com os achados de cobertura de unit test rebaixados a `info`. Esses achados não aparecem na contagem de severidades acionáveis do resumo executivo — são separados explicitamente como informativos. Inclua a nota de que a classificação `info` reflete a decisão registrada no gate F2, não uma ausência de relevância técnica.

**Cover gate (before F5/F6).** The cover (capa) is a **mandatory** part of the report — a run is not "complete" with an incomplete cover. Collect the **11 canonical cover fields** pelo **canal de perguntas** (`phases-F0-F2.md`) **in the main loop** and persist with `set_governance.py` (`metadata.governance`). The fields are tiered:

- **Always required** (block BOTH reports): `product_squad`, `qa_responsible`, `classification`, `assessment_objective`.
- **Managerial-required** (block when the managerial report is built): `sprint_release`, `approvers`, `expected_decision`.
- **Derivable** (auto-filled by `build_pdf_report.py` from run metadata, traceable, never asked, never block): `report_id` = `<project>-<timestamp>`, `report_date`/`period` = the run date. A user-supplied value always wins.
- **"Não aplicável" allowed** (must be present, but an explicit "Não aplicável" is valid; never a silent empty): `target_environment`.

`build_pdf_report.py` derives the derivable fields, then **blocks** (exit 0, `blocked: true`, reason naming the missing keys) when any required field for the built profiles is absent — so no complete report ships with an incomplete cover. A **cover field is never empty, `{{...}}`, `{{--}}` or `preencher`**: required fields are gated, derivable are filled, the rest is an explicit "Não aplicável". An important managerial field must be **asked**, not silently degraded to "Não informado". Running as a Task subagent with no direct user channel cannot collect the required fields → block and hand back to the main loop.

## F6 — Validation + Redaction + Delivery

Strict order:

1. `validate_report_schema.py <findings_json>` — exit 0 = valid; exit 1 = violations (fix before continuing).
2. `redact_secrets.py <findings_json> <evidence_dir>` — recursively redacts secrets in every string at any depth (dicts/lists); `redacted_fields` records the nested path (e.g. `details.token`); writes `redaction_report.json`.
3. `build_sarif.py <evidence_dir>` — derives `findings.sarif` (SARIF 2.1.0), the format GitHub Code Scanning ingests. Uploaded to the repo, every finding becomes an alert in the Security tab and **inline on the pull request** — where a developer actually reads it, instead of in a PDF attached to a ticket. Runs **after** redaction, never before: the SARIF carries the `evidence` snippet, and an un-redacted snippet is the very secret you were hiding. `safe_to_export: false` → nothing written (`blocked: true`, exit 0). A finding whose `refutation.verdict` is `refuted`, or whose `status` is `withdrawn`, is **excluded**: an alert the assessment itself knocked down has no business paging anyone. `security-severity` is set per severity so GitHub ranks the alerts instead of dumping them in one bucket.
4. If `safe_to_export: true` **and** the required governance is filled → derive **two PDFs** with `build_pdf_report.py <evidence_dir> [--profile both|technical|managerial]`. It collects the evidence data, builds the per-profile content model and renders `report-technical.pdf` (dev team) and `report-management.pdf` (PO/SM) directly via ReportLab — no intermediate spec JSON, no Deno. ReportLab is **auto-installed** into a controlled skill dir when absent (see PDF rules) — it is not a precondition you must satisfy by hand.

Two audiences:

- **`report-technical.pdf`** — every finding with severity, `file:line` (or `file` alone when `line` is null, L3/CA-53), **redacted** evidence, repro, fix; exec/limitations. For the development team.
- **`report-management.pdf`** — executive summary, severity counts, coverage, test outcome, top risks in plain language, go/no-go heuristic (`critical → NO-GO`, `high → GO com ressalvas`, else `GO`). **No code or evidence.** For PO/SM.

PDF rules:

- Both PDFs are **always derived** from `findings.json` / coverage / metadata — never a canonical source. The pipeline is `_report_data.collect` → `_report_model.build_*_model` (pure content model) → `render_report.render_pdf` (ReportLab), orchestrated by `build_pdf_report.py`.
- The **managerial model carries no code/evidence by construction** — governance is the dict shape (the model never holds `evidence`/`file`/`line`/etc.), not a runtime filter.
- **No raw `{{placeholder}}` in `report-management.pdf`.** It is a published deliverable: an optional/unfilled value degrades to honest managerial text ("Não informado" / "A definir"), never an editable `{{...}}` gap (those stay only in the technical draft). Required governance still **blocks** F6, so the managerial PDF never ships missing a required field.
- **§2.2 "Principais riscos" is a paginable table** (severidade · confiança · risco), not per-risk bars — a long risk label wraps inside its cell instead of overflowing the left margin, and the list stays legible with many risks. It summarizes **only confirmed/partially-verified** findings, each tagged with confidence; an unverified hypothesis is not a managerial risk.
- `build_pdf_report.py` honors the gate: `safe_to_export: false` (JWT/AWS/GCP/high-entropy match), **a missing `redaction_report.json`**, **or incomplete required governance** blocks **both** PDFs (exit 0, `blocked: true` — not an error; the reason names what to fix).
- **ReportLab absent → auto-installed** into a controlled skill dir (`ensure_reportlab.py`: `pip install --target skills/white-box-qa/.runtime/site-packages "reportlab>=4.0"`, never global/`--user`/the analyzed project; argv carries no project path, cwd is the controlled dir). The install is **bounded by a 300s timeout** so a hung/networkless pip can never block F6 forever. The attempt is recorded in `exec_log.jsonl` (`phase: F6`, `command: install-reportlab`, `status: executed`, real `exit_code` — `124` with `details: "timeout…"` on timeout). A **failed install — including a timeout — fails the run** (exit 2, `failed: true`) — never masked as success, never a `limitation`. ReportLab is the skill's own renderer, so this differs from the project-verifier rules (semgrep/eslint) and from `install_tools.py` (which targets the *project's* scope).
- Dynamic text (evidence/impact/repro/… may carry `< > &`) is XML-escaped before ReportLab's `Paragraph` markup.
- F6 grava `evidence/<ts>/artifacts_manifest.json` (via `write_manifest.py`) com `sha256` por artefato recomputado após a escrita final. PDF só é válido se produzido pelo pipeline oficial; sobrescrita por script externo não registrado é detectada por divergência de hash vs `artifacts_manifest.json` e classificada como **não-canônica** (PARCIAL/FALHA DE CONTRATO).
- The shared `skills/pdf-generator` (Deno/pdf-lib) is **untouched** — other agents (`qa-analyst-yes`, `vault-analyst-wam`) still use it; only the wbqa PDF path moved to ReportLab.

### Contrato de páginas e quality gate obrigatório (PR-B)

Os dois PDFs produzidos por `build_pdf_report.py` seguem um **contrato de páginas fixo**:

- **Página 1** — Capa gráfica oficial (`BaseDocTemplate`, sem header/footer), com título por perfil (`TITLE_BY_PROFILE`), fundo navy/cyan, círculos decorativos, badge e "Objetivo do documento".
- **Página 2** — "Controle do Documento" (heading + `NextPageTemplate`/`PageBreak`).
- **Página 3+** — Conteúdo do relatório (seções técnicas ou gerenciais, com header/footer).

Após `write_manifest.py`, antes de declarar sucesso, `build_pdf_report.py` chama **obrigatoriamente** `validate_pdf_output.py`. Este gate:

1. Extrai texto de cada PDF via **pypdf** (dependência controlada — ver abaixo).
2. Verifica `%PDF` (cabeçalho válido).
3. Exige **≥ 3 páginas**.
4. Verifica marcadores de capa na página 1: título por perfil (`TITLE_BY_PROFILE`) e "Objetivo do documento".
5. Verifica "Controle do Documento" na página 2.
6. Garante **zero placeholder** em qualquer página (`{{`, `{{--}}`, `preencher` etc.).
7. Aplica **denylist gerencial**: termos técnicos proibidos no gerencial (`.jsx`, `src/`, `HASH_KEY`, `jwt.sign` e similares).
8. Aplica **allowlist executiva**: termos obrigatórios no gerencial (`SUMÁRIO GERENCIAL`, `Decisão recomendada`, `Risco geral`, `Principais riscos`, `Recomendação executiva`).
9. Verifica ausência de marcadores de secret cru (padrões de redaction não aplicados).
10. Verifica stale/sobrescrita: sha256 dos PDFs recalculado vs `artifacts_manifest.json` — divergência → gate falha.

**Se o gate falha:** os PDFs são removidos, o manifest é re-escrito (estado consistente sem PDFs), e F6 falha com **exit 2**. O gate nunca é omitido nem tratado como optional.

O resultado do gate é persistido em `evidence/<ts>/report_quality.json`:

```json
{
  "textual_validation": "passed",
  "visual_smoke": {"status": "skipped"},
  "pypdf_install": {"outcome": "already_available" | "installed" | "failed"}
}
```

`textual_validation: "passed"` é **obrigatório** para que F6 declare sucesso.

### pypdf — dependência controlada

pypdf é a biblioteca usada pelo gate de qualidade para extração de texto. Ela é **controlada** da mesma forma que ReportLab:

- Instalada por `ensure_pypdf.py` em `.runtime/site-packages` (`pip install --target`, `shell=False`), **nunca global/`--user`/projeto**.
- A tentativa de instalação é registrada no `exec_log.jsonl` como entrada `phase: F6`, `command: install-pypdf`, com o mesmo protocolo de status/exit_code do `install-reportlab`.
- **pypdf ausente e não-instalável → F6 falha** (exit 2) — nunca tratado como limitação tolerada.

## F7 — Auto-avaliação (meta)

Ao fim, pontua a **qualidade da execução do wbqa** (não o alvo — isso é o
veredito). `self_assess.assess(data)` computa um score `/100` por rubrica
determinística de 6 dimensões, dos artefatos que a run já produziu:

| Dimensão | Peso | N/A quando |
|---|---|---|
| Completude de fases (`executed` vs `skipped`) | 25 | — |
| Integridade de evidência (sobreviventes do validator) | 20 | sem telemetria de drops |
| Profundidade de verificação (critical/high confirmados) | 20 | sem critical/high |
| Validação de exploit (`likely`→`proven`) | 15 | sem `--exploit` |
| Cobertura medida | 10 | — |
| Disciplina de FP (taxa de `refuted`) | 10 | sem refutações |

**Renormalização:** dimensões N/A saem e o peso redistribui sobre as aplicáveis —
uma run sem `--exploit` não é penalizada por não provar exploit. O scorecard
registra quais foram N/A e por quê.

O score é computado no build do relatório e aparece como **"Confiança da
avaliação: NN/100"** no resumo executivo. Um score `< 60` **reforça** o banner
`assessment_degradation`. **Nunca** entra no cálculo GO/NO-GO — o veredito continua
derivando só de `findings.json`.

`persist_self_eval.py` grava o `scorecard.json` no evidence-dir, **acumula** o
histórico em `.wbqa/self_eval.json` do repo-alvo e alimenta o store global
`~/.wbqa/learnings.jsonl` (por-máquina; aprendizados redigidos por `redact_secrets`).
Escrita best-effort: caminho sem permissão é pulado, nunca derruba a entrega.

**Fechando o loop:** o **F0** roda `load_prior_learnings.py <project_root>`, que
devolve `project_history` (como este repo pontuou antes) e `blind_spots` (dimensões
que recorrem em ≥3 entradas globais — o que o wbqa erra repetidamente). O agent
sobe isso como **ênfase**, nunca muta threshold em silêncio.

**Enriquecimento gated (opcional):** com `autoresearch` presente, o F7 invoca
`autoresearch:learn` (aprendizados mais ricos) e `autoresearch:improve`, que
**propõe** um patch da skill em `.wbqa/improve_proposals.md` — **humano aprova**,
nunca auto-aplica. Com o vault presente, espelha via `obsidian-topic-updater`.
Ausentes → o score + aprendizados nativos saem mesmo assim; nada falha.

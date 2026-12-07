# Phases F0–F2 — Setup, Inventory, Plan Gate

## O canal de perguntas

Duas fases precisam falar com o humano: o **gate F2** (contexto de arquitetura) e
a **capa** do relatório (F5). Nenhuma ferramenta de pergunta é universal —
`AskUserQuestion` é do Claude Code, `vscode_askQuestions` é do Copilot/VS Code, e
o Codex não tem nenhuma. Amarrar o fluxo a uma delas trava a skill num harness só.

Use a primeira fonte que existir, nesta ordem:

**1. `wbqa.config.json` na raiz do projeto-alvo.** Leia com `Read`. É a fonte
preferida: versionável, revisável em PR, e a segunda rodada não repergunta nada.

```json
{
  "has_unit_tests": false,
  "repo_kind": "frontend-only",
  "server_side_authz": "true",
  "critical_paths": ["src/payments/**", "src/auth/**"],
  "business_rules": [{"id": "BR-001", "statement": "Desconto nunca excede 30% do subtotal", "applies_to": ["src/pricing/**"]}],
  "business_rules_sources": ["docs/regras/**"],
  "governance": {
    "product_squad": "Squad Pagamentos",
    "qa_responsible": "Anderson Costa",
    "classification": "Interno",
    "assessment_objective": "Gate de release da v2.4",
    "sprint_release": "Sprint 31",
    "approvers": ["PO", "Tech Lead"],
    "expected_decision": "GO/NO-GO para produção",
    "target_environment": "Não aplicável"
  }
}
```

Campo presente na config **não é perguntado**. Campo ausente cai para o passo
seguinte. A config **nunca** aprova o gate por si só: `f2_gate=APPROVED` continua
exigindo o "sim" humano direto (ver "Aprovação do gate F2").

**`governance` — preencha, ou o PDF gerencial não sai.** O F6 exige a capa completa.
Os campos `report_id`, `report_date` e `period` são **derivados** (nunca perguntados).
Os demais precisam de resposta:

| Bloqueia | Campos |
|---|---|
| **qualquer** relatório | `product_squad` · `qa_responsible` · `classification` · `assessment_objective` · `target_environment` (`"Não aplicável"` é resposta válida) |
| só o **gerencial** | `sprint_release` · `approvers` · `expected_decision` |

**O bloqueio é por perfil.** Um `sprint_release` em branco — campo do PO — **não**
derruba o PDF técnico, que é o do dev e não o contém. O que dá para construir, é
construído; o resto diz o que falta. Declarar tudo no `wbqa.config.json` é a forma de
nunca mais ver esse bloqueio: é versionável, e a segunda rodada não repergunta nada.

**`critical_paths` — o campo que transforma cobertura em gate.** Globs dos módulos
onde uma regressão dói de verdade. Um arquivo que casa e está abaixo da meta vira
achado `high`; a 0%, `critical` (ver F5). **Sem este campo, toda cobertura continua
`info` e não afeta o veredito** — porque não temos como saber se o módulo descoberto
é a cobrança ou um botão, e **inferir isso do código é proibido**, exatamente como em
`server_side_authz`. Pergunte no gate F2: *"quais caminhos, se quebrarem, quebram o
negócio?"*. Um `**` atravessa diretórios; um `*` não.

**`business_rules` / `business_rules_sources` — o oráculo da F3.9.** Pergunte no gate
F2: *"há regras de negócio documentadas? onde?"*. Regras ditas pelo time entram em
`business_rules` (`id`, `statement`, `applies_to`); arquivos que as documentam entram em
`business_rules_sources` (globs). Sem nenhum dos dois a F3.9 roda assim mesmo, mas não
pode afirmar violação de regra — o relatório (§20) e o F7 declaram a falta de oráculo
externo.

**2. A ferramenta de pergunta do harness**, se houver: `AskUserQuestion` (Claude
Code) · `vscode_askQuestions` (Copilot/VS Code).

**3. Pergunta em texto puro**, e aguarde a resposta. Funciona em qualquer harness,
inclusive nos que não têm ferramenta nenhuma.

Sem nenhum dos três — você é um subagent sem canal humano — **bloqueie** e devolva
ao orquestrador. Nunca preencha um campo de governança com "Não informado" para
seguir em frente: o campo existe porque alguém precisa responder por ele.

**Nunca infira a arquitetura do código.** Uma site key de reCaptcha não prova que
existe um backend impondo authz. Sem declaração, `server_side_authz` é `unknown` e
**nada** é mitigado — default seguro.

**Mas procure antes de assumir.** Se o alvo é `frontend-only`, liste os diretórios
irmãos do projeto (`<project_path>/..`) atrás de um repositório de backend do mesmo
produto — nome irmão (`*_backend`, `*-api`, `*.API`), ou um `*.sln`/`pom.xml`/
`manage.py` num diretório vizinho. Achou? **Pergunte ao usuário** se aquele é o
backend deste frontend e se pode ser lido para resolver `server_side_authz`. A
resposta vira `true` (o backend impõe authz, com prova `arquivo:linha`) ou
`false` (não impõe); registre a prova `arquivo:linha` no próprio achado/relatório.

Isso não é opcional por conveniência: nas runs 20260721-173653 e 20260721-104409 o
backend estava no diretório irmão e as duas rodaram com `unknown`, inflando ~6
achados. `unknown` continua sendo o default correto quando não há resposta — o que
não pode é ser adotado em silêncio com a resposta ao alcance.

## F0 — Setup

1. Run `detect_stack.py <project_path>` → capture the stack descriptor JSON.
2. Run `init_evidence_dir.py <project_path>` → capture `evidence_dir` + `timestamp`.
3. Update `metadata.json` (`stack`, `scope`) to reflect the detected stack and the requested `--scope`. Registre em `stack` a lista **completa** de stacks detectadas por `detect_stack.py` (campo `detected_stacks`), unidas por vírgula, seguidas dos `frameworks` entre parênteses quando houver — ex.: `"dotnet, nodejs (angular)"`. Nunca registre só a `primary_stack`: §8 do relatório lista o que estiver aqui, e uma lista parcial faz o report parecer que a avaliação ignorou parte do repo.
4. Run `load_prior_learnings.py <project_path> --evidence-dir <evidence_dir>` →
   `{project_history, blind_spots, recorded}`. The `--evidence-dir` is what stamps
   `prior_learnings` into `metadata.json` — without it the bundle carries no proof
   that F0 consumed the loop at all, and the improvement is unauditable after the run.
   Surface it as **emphasis**: `project_history` is how this repo scored before;
   `blind_spots` are the dimensions the wbqa recurrently misses (≥3 global entries).
   Use it to prioritize attention — **never** to mutate thresholds silently. A real
   change goes through the gated `improve_proposals.md`, not F0. Absent stores
   (first run on a fresh repo) → proceed normally.

The evidence dir is the only writable surface. `init_evidence_dir.py` creates **7 initial artifacts**:

| Item | Role | Created at |
|---|---|---|
| `metadata.json` | run metadata (project, timestamp, branch, commit, env, stack, scope, phase) | F0 |
| `inventory/` | inventory artifacts (structure, configs, CI) | F1 |
| `plan.md` | execution plan + scope (GATE) | F2 |
| `exec_log.jsonl` | one JSON line per executed command | F3 |
| `findings.json` | canonical findings list | F4 |
| `report.md` | canonical human report | F5 |
| `redaction_report.json` | redaction outcome + `safe_to_export` | F6 |

`report.pdf` is an **optional derived artifact**, NOT one of the 7 initial items. It is produced in F6 only when `safe_to_export` is true and Deno is available, and is always derived from the canonical `report.md` / `findings.json`. `init_evidence_dir.py` never creates it.

## F1 — Inventory

Map the project with Read / Grep / Glob (no execution yet):

- Directory structure, entry points, modules.
- Build/test/lint configs (per the stack matrix).
- For node/typescript stacks, read `detect_stack.py`'s `node_tooling` block (B1/B2): a verifier whose `local_bin.<tool>` is `false` (or with `node_modules` absent) is **not executable** — surface that as a limitation here, before F2 plans anything.
- CI definitions (`.github/workflows`, `.gitlab-ci.yml`, `Jenkinsfile`, `bitbucket-pipelines.yml`).
- Optionally invoke `graphify-codebase-map` for a dependency map.

Write inventory artifacts into `evidence/<ts>/inventory/` via `write_evidence.py <evidence_dir> inventory/<file> --content-file <src>`. The agent has no Write tool, so every sanctioned write goes through a flow script (see "Sanctioned write interface" in F3–F6).

F1 grava o inventário canônico em `inventory/inventory.md` (validado por `validate_evidence_artifacts.py`). Um `inventory/summary.md` pode existir como derivado/auxiliar, nunca como substituto.

> **Foco da varredura (VS Code):** para a sweep F3.5 e o inventário não se perderem em artefato gerado, recomende ao usuário excluir `evidence/`, `node_modules/`, `dist/`, `.angular/`, `coverage/` do `search.exclude`/`files.exclude` do workspace (best practice VS Code: excluir arquivos gerados/ruidosos para o grep do agent focar no source). No Claude Code, o mesmo efeito vem de não varrer esses diretórios na F3.5.

## F2 — Plan (BLOCKING GATE)

Generate `plan.md`. **F3 does not start until `plan.md` is approved.** This gate is blocking.

`plan.md` must contain a command table — every command must be in the agent's allowlist. Each row carries the full per-command schema:

| Field | Meaning |
|---|---|
| `command` | the exact command to run (allowlist only) |
| `category` | `test` · `lint` · `typecheck` · `sast` · `script` |
| `allowlisted` | `true`/`false` — must be `true` to appear; `false` rows are rejected |
| `modifies_state` | `true` if the command mutates the project filesystem (writes coverage/, dist/, node_modules/, etc.) |
| `requires_extra_confirmation` | `true` when `modifies_state` is `true` — each such command needs its own confirmation in F3 |
| `writes_to` | **descriptive** side effect on the analyzed project's filesystem (e.g. `coverage/`, `dist/`, `node_modules/`). NOT a write grant to the agent — the agent's only writable surface stays `evidence/<ts>/` |
| `limitation_if_missing` | what is recorded if the tool is absent (a documented limitation — never an install) |

Example:

| command | category | allowlisted | modifies_state | requires_extra_confirmation | writes_to | limitation_if_missing |
|---|---|---|---|---|---|---|
| `pytest --cov` | test | true | true | true | `coverage.xml`, `.coverage` | no coverage report — proceed without coverage |
| `ng test --code-coverage` | test | true | true | true | `coverage/` | no coverage report — proceed without coverage |
| `ruff check .` | lint | true | false | false | — | lint skipped — record as limitation |
| `bandit -r src` | sast | true | false | false | — | SAST skipped — record as limitation |

Rules:

- Only allowlisted commands may appear. Any command outside the allowlist is rejected.
- A command with `modifies_state: true` requires individual extra confirmation before it runs in F3.
- `npx <tool>` to work around a missing tool is **forbidden** — an absent tool becomes a `limitation_if_missing`, never an automatic install/execution.
- `writes_to` is purely descriptive of the command's effect on the analyzed project; it grants the agent no write access. The agent writes only to `evidence/<ts>/`.
- The plan's `scope` defines the effective assessment boundary — not "the whole project".
- If `--dry-run`, stop after F2 (plan only, no execution); set `f2_gate` to `SKIPPED_DRY_RUN` via `update_metadata.py`.

### Node tool preflight (B1/B2)

`detect_stack.py` reports a `node_tooling` block for node/typescript stacks: `node_modules_present`, `local_bin` (per-tool existence in `node_modules/.bin` for `eslint`/`jest`/`tsc`, plus `ng` when Angular is detected), `missing_bins` (the unplannable tools) and a `limitation`. The probe counts the POSIX symlink and the Windows shim (`.cmd`/`.ps1`). For non-node stacks `node_tooling` is `null`. Use it to keep the plan honest:

- **F2 decides per command, by `local_bin.<tool>` — never by the global `limitation`.** `local_bin` is the source of truth: a node verifier enters `plan.md` **only** when its `local_bin.<tool>` is `true`. A tool in `missing_bins` (or any `local_bin.<tool>` `false`, or `node_modules_present` `false`) is **not planned**. The `limitation`/`missing_bins` fields are informational — a present tool (`eslint: true`) is still plannable even while the run carries a global limitation because `jest`/`tsc` are absent.
- Record the limitation **already in F1/F2** (e.g. `lint not executed: dependencies not installed`), never as a late F3 surprise. This is the bug B1/B2 reopened: an optimistic plan with `eslint` in a project whose dependencies were never installed.
- `npx <tool>` to work around the missing binary stays **forbidden** — an absent tool is a documented limitation, never an install.

**Gated project-tooling preparation.** For a true white-box assessment an absent `node_modules` must NOT silently end test/lint/typecheck/audit — F2 plans a controlled prepare step instead of giving up. The sanctioned path is `prepare_tooling.py` (the only one; same ADR-0044 discipline as `install_tools.py`, but for the project's own deps):

- **F2 plans it.** `prepare_tooling.py <evidence_dir> --plan` is read-only and returns the decision: `needed`, the exact `command` (`npm ci --ignore-scripts` when a lockfile — `package-lock.json`/`npm-shrinkwrap.json` — exists, else `npm install --ignore-scripts`), and `writes_to`. Put that command verbatim in `plan.md` + `plan_commands.json` so `classify_command.py` marks it `modifies_state: true` / `requires_extra_confirmation: true` (both `npm ci` and `npm install` are forced state-changers). A populated `node_modules` or a non-Node dir → `needed: false`, no step planned.
- **One gate.** Because it is a state-changer, the human approves it once (pelo **canal de perguntas** (ver abaixo)/the F2 gate); `prepare_tooling.py <evidence_dir>` then enforces both hard pre-conditions (`f2_gate=APPROVED` **and** the command verbatim in `plan_commands.json`) before any process runs.
- **`--ignore-scripts` by default — no arbitrary code on install.** A plain `npm ci`/`npm install` runs the analyzed project's (and its deps') `preinstall`/`install`/`postinstall` lifecycle hooks, which can execute arbitrary code. For an audit tool that is the wrong default, so prepare always runs `npm ci --ignore-scripts` / `npm install --ignore-scripts`. "Never touches source/config" is therefore the script's intent **and** technically enforced against the npm ecosystem's hooks. If a project legitimately needs lifecycle scripts (native binaries, a legit postinstall), that is a **second, explicit gate** — ask the user "permitir execução de lifecycle scripts npm?" and only then plan the command without `--ignore-scripts`. This script never runs lifecycle scripts on its own.
- **Time-bounded.** prepare is capped at **600s** and audit at **300s** (`subprocess.run(timeout=…)`), so a hung registry/proxy/corrupt-lock can never block F3 forever — the same discipline as the ReportLab auto-install. A timeout maps to exit `124`: a **prepare timeout → `limitation`**; an **audit timeout → `prepared`** with `audit: {"unavailable": true, "reason": "timeout…"}`.
- **Local, no source/config mutation.** Runs with the project as cwd, `shell=False`. `npm ci` installs from the lockfile and never modifies it; `npm install --ignore-scripts` (sem lockfile) pode criar `package-lock.json` e `node_modules/`, mas não altera source/config intencionalmente — `writes_to = ["node_modules/", "package-lock.json"]`.
- **Audit + ledger + evidence.** After a successful prepare it runs `npm audit --json`; the high/critical/total counts are surfaced for F4 to turn into verified findings (a vuln is a finding, not a prepare failure). Each step's stdout/stderr is written under `logs/` — `logs/npm-audit.json` is the **F4 evidence artifact**, plus `logs/npm-prepare.stdout.log`/`*.stderr.log` — and both the prepare and the audit are appended to `exec_log.jsonl` (`phase: F3`, `status: executed`, real `exit_code`, `stdout_path`/`stderr_path`). A failed prepare (non-zero exit, incl. timeout `124`) degrades to a recorded `limitation` and `node_modules` stays absent — `jest`/`eslint`/`tsc`/`audit` then remain honest limitations.

Only after a successful prepare do the now-runnable `jest`/`eslint`/`tsc`/`npm audit` enter F3 execution and their findings the verification contract. With `node_modules` already present (or after prepare), the per-command `local_bin.<tool>` rule above governs as usual.

### Deterministic classification (mandatory — no hand-labelling)

The agent (an LLM) **must not** decide `modifies_state` / `requires_extra_confirmation` by hand — that is the bug #161 reopened at runtime. The booleans are **derived by a script**:

1. For every planned command, write a machine-readable sidecar `evidence/<ts>/plan_commands.json` — a JSON list of `{"command": ..., "writes_to": [...]}`. Write it (and `plan.md`) through `write_evidence.py` (both are allowlisted relpaths); the agent has no Write tool.
2. Run `classify_command.py --batch evidence/<ts>/plan_commands.json`. Copy each command's `allowlisted` / `modifies_state` / `requires_extra_confirmation` / `writes_to` **verbatim** into both the sidecar and the `plan.md` table. Never override the script's output.
3. **Gate self-check:** run `validate_plan.py evidence/<ts>/plan_commands.json`. It re-derives every row and exits `1` on any drift. **F2 cannot close — and F3 cannot start — until it exits `0`.** The gate trusts the sidecar, never the Markdown table.

Rode também `python3 scripts/validate_gate_metadata.py <evidence_dir>`. Ele exige
que `repo_kind`, `server_side_authz` e `has_unit_tests` estejam preenchidos antes
de `f2_gate` virar `APPROVED`. Esses três calibram a severidade de todo achado que
depende de mitigação externa: `server_side_authz=unknown` significa "nada é
mitigado no servidor" e sozinho eleva achados de medium para high. Exit≠0 mantém a
F3 bloqueada.

Derivation rule enforced by the classifier (single safety invariant):

> If a command's `writes_to` points **anywhere outside `evidence/<ts>/`**, then `modifies_state: true` **and** `requires_extra_confirmation: true`. `writes_to` empty or inside `evidence/<ts>/` may be `false` — unless the command is an explicit state-changer (`npm ci`, `ng build`, `ng test --code-coverage`), which is always `true`. `npx <tool>` is never allowlisted.

`writes_to` is a **list** — a state-changer may touch several project paths. The classifier returns the conservative observed surface: `npm ci → ["node_modules/"]`, `ng build → ["dist/", ".angular/"]`, `ng test --code-coverage → ["coverage/", ".angular/", "dist/"]`. The per-command F3 confirmation must surface the full list so the user knows a test/build run can create cache and build artifacts (`.angular/`, `dist/`) besides coverage.

### Pré-autorização — o que evita a avaliação virar só análise estática

Numa execução real, o prompt de confirmação foi **pulado**. Sem confirmação
individual, `npm run build` e `npm test --code-coverage` foram **skipped** — e com
eles foram embora a cobertura, os hotspots, a mutação e a geração de testes. A
avaliação inteira virou `npm audit`, mas o relatório ainda estampou "GO com
ressalvas". Uma execução que não roda os testes do projeto **não é uma execução
bem-sucedida com ressalvas — é uma avaliação parcial**, e tem que se anunciar como tal.

Duas defesas, e você deve conhecer as duas:

1. **`authorized_commands` no `wbqa.config.json`.** Uma lista dos comandos que o time
   pré-autoriza — os de build e teste, tipicamente. Rode
   `classify_command.py --batch <plan> --config <wbqa.config.json>`: cada comando
   declarado sai com `preauthorized: true`. **É consentimento que está escrito** —
   vive no repo, é revisado em PR, e a segunda rodada não repergunta. Mais forte que
   um "sim" apertado num prompt, não mais fraco.

   O que ela **não** faz: `preauthorized` **nunca** amplia a allowlist. Um comando
   fora da allowlist (`rm`, `npx`, qualquer coisa da denylist) não é pré-autorizável
   — o config concede consentimento, não capacidade. E o match é **byte-a-byte**:
   pré-autorizar `npm test` não libera `npm test --update-snapshots`.

2. **O aviso de avaliação parcial.** Se, apesar de tudo, os testes não rodarem, o
   `report.md`, o PDF técnico e o PDF gerencial **abrem** com um aviso em destaque,
   acima do veredito (`assessment_degradation` em `_report_model.py`). O veredito não
   é reescrito — mas ninguém consegue lê-lo sem ver que o código não foi verificado.

### F2 emits the final executable command (Angular/Karma)

The command written into `plan_commands.json` **is** the command F3 runs (no append in F3 — see F3 exact-command rule). So F2 must plan the **complete, CI-safe** string, including any flag the environment needs. For Angular/Karma the approved command is the non-interactive headless form:

```
ng test --watch=false --code-coverage --browsers=ChromeHeadless
```

`--browsers=ChromeHeadless` is part of the plan, not an execution-time adjustment. The previous failure happened because the approved command was incomplete for a headless environment and F3 patched it — that is now forbidden.

### Gate approval → metadata lifecycle

`metadata.json` ships with `f2_gate: "PENDING"` (from `init_evidence_dir.py`). When the user approves `plan.md`, record it **before F3** with:

```
python3 update_metadata.py evidence/<ts>/metadata.json --set f2_gate=APPROVED
```

`f2_gate` is an enum: `PENDING` · `APPROVED` · `SKIPPED_DRY_RUN`. F0 stack/scope are recorded the same way (`--set stack=...`, `--set scope=...`) — `stack` is the full comma-joined `detected_stacks` list plus `frameworks` in parentheses (see F0 step 3), never just `primary_stack`. The agent has no Write tool, so `update_metadata.py` is the only sanctioned mutator (restricted to `evidence/<ts>/metadata.json`, allowlisted keys only).

### Flag de testes unitários

**Antes de gravar `f2_gate=APPROVED`**, perguntar pelo **canal de perguntas** (ver abaixo) **no loop principal** (canal direto ao usuário):

> "O time mantém testes unitários neste projeto?"
> Opções: `Sim, o projeto tem testes unitários` / `Não, o projeto não tem testes unitários`

Gravar o resultado com:

```
python3 update_metadata.py evidence/<ts>/metadata.json --set has_unit_tests=true
# ou
python3 update_metadata.py evidence/<ts>/metadata.json --set has_unit_tests=false
```

`has_unit_tests` é enum `{true, false}`. Valor inválido → exit 1 (enum guard no script).

**Cobertura é mapeada normalmente em qualquer caso** — o flag não pula execução. Quando `has_unit_tests=false`, achados de cobertura de testes unitários recebem `severity: info` em F4 e são isolados numa seção informativa no `report.md`. A decisão fica registrada de forma rastreável no `metadata.json`.

### Flags de arquitetura

**Na mesma rodada de perguntas**, antes de `f2_gate=APPROVED`, coletar pelo **canal de perguntas** (ver abaixo) **no loop principal**:

> "Este repositório é front-end, back-end ou monorepo fullstack?"
> Opções: `frontend-only` / `backend-only` / `fullstack-monorepo`

> "A autorização (authn/authz) é imposta no servidor a cada endpoint?"
> Opções: `Sim, o backend valida` (`true`) / `Não` (`false`) / `Não sei` (`unknown`)

```
python3 update_metadata.py evidence/<ts>/metadata.json --set repo_kind=frontend-only --set server_side_authz=true
```

`repo_kind` ∈ `{frontend-only, backend-only, fullstack-monorepo}`; `server_side_authz` ∈ `{true, false, unknown}`. Valor inválido → exit 1 (enum guard).

**Por que isto existe.** Sem essa declaração a avaliação **infere** a arquitetura a partir de pistas do código (um site key de reCaptcha sugerindo um backend, por exemplo) e reporta como crítico todo controle client-side manipulável — guard de rota, objeto `user` em runtime, flag `isAuthenticated`, 2FA contornável no front. Num repo front-only cujo backend impõe a autorização, esses achados são verdadeiros como fato de código e irrelevantes como risco. Numa execução real, 5 de 8 achados foram descartados pelo time com a mesma frase: *"mas o back valida isso"*.

**O que o flag faz — e o que não faz.** Com `server_side_authz=true`, F4 pode atribuir a esses achados uma `residual_severity` menor **preservando a `severity` original** e nomeando a premissa em `mitigated_by_assumption` (ver `findings-schema.md` → "Mitigação por premissa"). Só o veredito GO/NO-GO e o bucket de recomendação consomem a residual. O achado **não some**, não perde evidência e continua na distribuição por severidade. Com `false` ou `unknown` — ou sem declaração — **nada é mitigado**: `unknown` é o default seguro.

`repo_kind` é registrado no relatório como contexto e delimita o escopo: quando não é `fullstack-monorepo`, o backend está **fora do escopo** e a avaliação não afirma nada sobre ele.

### Who approves and who executes (official orchestration model)

`f2_gate=APPROVED` is set **only** after **direct human confirmation in the executor's own context**. A coordinator/orchestrator **relaying** consent (an agent asserting "the user approved") is **not** user confirmation and never unblocks F3 — `f2_gate=APPROVED` is never written from a relayed claim. Consequence by invocation context:

- **Main loop (direct user channel):** the executor obtains approval pelo **canal de perguntas** (ver abaixo) and runs F0–F6 end-to-end.
- **Subagent via Task (no direct user channel):** it delivers F0–F2 (inventory + `plan.md`/`plan_commands.json`, `validate_plan.py` exit 0) and the F4 diagnosis as a **consultant**; it does **not** run F3 on relayed consent. The **orchestrator holding the direct human approval** executes F3–F6 through the flow scripts. This is the official model, not a workaround.

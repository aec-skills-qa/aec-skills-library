---
name: white-box-qa
description: "White-Box QA Assessment — avaliação assistida de qualidade interna de um projeto local com acesso ao código-fonte: inventário, plano gated, execução de testes/linters/SAST, varredura autônoma do código, refutação adversarial de cada achado grave, e relatório com evidências isoladas (Markdown, SARIF e dois PDFs). NÃO garante cobertura exaustiva nem auditoria formal certificada. Use quando o usuário pedir QA white-box, varredura de testes/cobertura/segurança ou avaliação de qualidade interna de um repositório. NÃO use para pentest caixa-preta sem código ou conformidade certificada."
argument-hint: "<project-path> [--dry-run] [--scope=<módulo>] [--no-exec] [--no-cloudflare] [--write]"
allowed-tools: Bash, Read, Grep, Glob, Task, AskUserQuestion, execute, shell, read, search, agent
requires: [white-box-qa-specialist, aec-security-audit]
---

# White-Box QA Assessment

> **Idioma:** responda **sempre em português** — todo o relatório, os achados, as
> perguntas do gate e as mensagens ao usuário. Independe do idioma em que este
> arquivo ou o harness estejam.
>
> **Isto é um fluxo com scripts, não uma revisão livre.** A **primeira** ação é
> criar o diretório de evidências (F0: `init_evidence_dir.py`). Se você não
> consegue executar shell (os scripts não rodam / vêm avisos de tool), **PARE e
> diga isso** — nunca substitua o fluxo por uma leitura de código ad-hoc. Um
> relatório sem `evidence/<ts>/`, sem plano gated e sem as fases F0–F6 **não é**
> uma avaliação white-box-qa; é outra coisa se passando por ela.
>
> Para orquestrar as 8 fases de ponta a ponta você precisa de um modelo capaz.
> Um modelo `mini`/pequeno não sustenta o fluxo (gate, ~46 scripts, subagentes,
> refutação) e degrada para revisão livre.

Avaliação **assistida** de qualidade interna de um projeto local. Orquestra o agent
`white-box-qa-specialist` em fases F0–F7 (com F3.5, F3.7, F4.4, F4.5 e F4.6), produzindo
evidências rastreáveis em um diretório isolado.

**A skill é um investigador, não um executor de scripts.** O agent varre o código
com as próprias mãos (F3.5, `Grep`/`Read`), correlaciona com o que as ferramentas
cospem, tenta reproduzir, e submete **todo achado grave a um refutador cuja função
é derrubá-lo** (F4.5). Os scripts coletam, normalizam, validam e persistem — não
julgam.

**Um achado não é hipótese solta nem veredicto certificado.** `verification_status:
confirmed` **exige prova**: um comando executado, ou linha real + trecho literal, ou
ter sobrevivido à refutação. Auto-declaração é rejeitada pelo
`validate_report_schema.py`.

> **Exemplo:** `/white-box-qa C:\projetos\minha-api --scope=auth` → detecta stack,
> inventaria, propõe `plan.md` (gate), executa o que foi aprovado, **varre o código
> por conta própria**, diagnostica, **refuta cada `critical`/`high`**, e entrega
> `report.md` + `findings.json` + `findings.sarif` + 2 PDFs em `evidence/<ts>/`.

## Quando usar

- Avaliar a qualidade interna de um repositório local com código acessível.
- Varrer testes, cobertura, lint e SAST antes de um release.
- Diagnosticar falhas de teste/lint com evidências rastreáveis.

## Quando não usar

- Pentest / caixa-preta **sem acesso ao código-fonte**.
- **Cobertura exaustiva garantida** ou **auditoria certificada** (SOC2/PCI).
- Aplicar correções — o fluxo é read+diagnose, **não escreve código do projeto**.

## Fluxo

| Fase | O que acontece |
|---|---|
| **F0** | Detecta stack, inicializa `evidence/<ts>/`. |
| **F1** | Inventário: estrutura, configs, CI — e os **padrões dominantes** do projeto. **Censo de testes** (`audit_tests.py`): 100% dos arquivos, não uma amostra. |
| **F2** | **Gate bloqueador.** Gera `plan.md`; coleta contexto de arquitetura e `critical_paths`. F3 não inicia sem aprovação humana direta. |
| **F2.5** | **Só com `--write`.** Cria a branch isolada `wbqa/<ts>`. Recusa em árvore suja. |
| **F3** | Executa **só** os comandos aprovados, byte-a-byte. Cobertura **por linha e por branch**; complexidade via `lizard` → **`hotspots.json`** (risco = CCN × não executado). Com `--write`: **mutação**. |
| **F3.5** | **Varredura autônoma.** O agent caça com `Grep`/`Read` (`references/sweep-matrix.md`). **Roda sempre** — inclusive com `--no-exec` e com toda ferramenta ausente. Inclui varredura de secrets em pacotes de build (`.nupkg`/`.jar`/…) via `scan_build_artifacts.py`, sem decompile. |
| **F3.6** | **Só com `--write`. Gera os testes que faltam** para as branches descobertas do topo do `hotspots.json`, **roda**, prova o delta de cobertura e commita na branch isolada. |
| **F3.7** | **Mapa de superfície e taint.** `wbqa-surface-mapper` traça `source → sink` por leitura → `attack_path[]` + `exploitability` (`likely`/`theoretical`, nunca `proven`). Read-only, roda sempre. |
| **F3.8** | **Auditoria de dependências.** `wbqa-dependency-auditor` lê o inventário F1 e, por ecossistema (npm/NuGet/Maven/Gradle/pip/Go), detecta dependências com CVE via cascata OSV (T2 OSV API → T3 snapshot offline). Offline por padrão; online só com consentimento no gate (`--deps-online`/`deps_online`). Vuln → severidade CVSS/GHSA (vai ao refuter F4.5) e roda sempre (T3 no mínimo). "Defasada" (versão vs. latest) é checagem real no tier online (T2, via `_latest_source`); offline (T3) a postura mostra "não avaliada", nunca 0. |
| **F3.9** | **Validação de regras e lógica.** `build_logic_context.py` cruza hotspots, ramos não cobertos, mutantes sobreviventes, censo de testes e achados anteriores; `wbqa-logic-validator` cataloga as regras de negócio com fonte (`rules_catalog.json`) e aplica a matriz L1–L8 (`references/logic-matrix.md`). "Viola a regra X" só com regra de fonte config/doc. Read-only, roda sempre. |
| **F4** | Diagnóstico via `security-auditor` + `wbqa-code-reviewer` (DIAGNOSTICS_ONLY), com contrato de payload e regra de merge determinística. Achados de cobertura saem determinísticos do `coverage_findings.py`, e achados informativos de manutenibilidade (long-method/complexidade) via `maintainability_findings.py`. |
| **F4.1** | **Auditoria `aec-security-audit`** (derivada da Cloudflare), junto com o `security-auditor`. Os achados `confirmed` entram via `cloudflare_findings_adapter.py`. Perfil `quick` com `budget` por tamanho; só conta com `run_status: complete`. `--no-cloudflare` pula; falha, run incompleta ou omissão sem a flag derruba a avaliação a PARCIAL. |
| **F4.6** | **Validação de exploit em sandbox (SÓ `--exploit`).** `wbqa-exploit-runner` roda PoC real em container Docker isolado (`--network none`, teardown garantido) → `exploitability: proven`. Sem Docker/gate → `likely` + banner "não foi validada". Priv-esc só nível-app. |
| **F4.4** | **Validação de evidências.** `verify_evidence_literal.py` + `wbqa-evidence-validator` (gate independente: integridade, proveniência, coerência, higiene). Achado reprovado **cai** antes do refuter. |
| **F4.5** | **Refutação adversarial.** Cada `critical`/`high` vai para o `wbqa-refuter`, cuja tarefa é **derrubá-lo**. Achado refutado não sai como grave. |
| **F5** | `report.md` + capa (11 campos). |
| **F6** | Valida schema → redata secrets → `findings.sarif` → 2 PDFs + gate de qualidade. |
| **F7** | **Auto-avaliação (meta).** Score /100 da execução (rubrica de 6 dimensões, N/A renormaliza) → "Confiança da avaliação"; score < 60 reforça o banner. **Nunca** toca o veredito. Scorecard + histórico em `.wbqa/self_eval.json` (a próxima run lê). |

## Antes de rodar: o `wbqa.config.json`

Um arquivo na raiz do projeto avaliado. **Sem ele a skill funciona** — mas ela vai
perguntar tudo a cada rodada, e o PDF gerencial fica bloqueado até a capa estar
completa. Com ele, a segunda rodada não repergunta nada.

```json
{
  "has_unit_tests": true,
  "server_side_authz": "true",
  "critical_paths": ["src/payments/**", "src/auth/**"],
  "authorized_commands": [
    "npm run build -- --configuration production",
    "npm test -- --watch=false --code-coverage --browsers=ChromeHeadless"
  ],
  "deps_online": true,
  "osv_snapshot_path": "C:/wbqa/osv-snapshot",
  "dep_ecosystems": ["npm", "nuget", "maven", "gradle", "pip", "go"],
  "governance": {
    "product_squad": "Squad Pagamentos",
    "qa_responsible": "Anderson Costa",
    "classification": "Interno",
    "assessment_objective": "Gate de release da v2.4",
    "target_environment": "Não aplicável",
    "sprint_release": "Sprint 31",
    "approvers": ["PO", "Tech Lead"],
    "expected_decision": "GO/NO-GO para produção"
  }
}
```

`deps_online`/`osv_snapshot_path`/`dep_ecosystems` governam a F3.8 — pré-aprovam a
consulta online (sem dispensar o gate), apontam o snapshot OSV offline e restringem
os ecossistemas checados.

**`authorized_commands` é o que evita a avaliação virar só `npm audit`.** Build e
teste com cobertura modificam o filesystem (escrevem `dist/`, `coverage/`), então
exigem confirmação individual antes de rodar. Se você pular esse prompt, eles são
**skipped** — e sem teste não há cobertura, sem cobertura não há hotspot nem geração
de teste. Declarar os comandos aqui é consentimento por escrito: eles rodam sem
reperguntar, e a próxima rodada também. O match é **byte-a-byte** e **nunca** amplia
o que a skill pode executar — um comando fora da allowlist não vira executável por
estar nesta lista.

Se, mesmo assim, os testes não rodarem, o relatório e os dois PDFs abrem com um
**aviso de avaliação parcial** acima do veredito: um "GO" sobre código cujos testes
nunca rodaram não pode ser lido sozinho.

Os três últimos campos de `governance` só bloqueiam o **PDF gerencial**. O técnico —
o do dev — sai mesmo sem eles.

## `--write` — a branch isolada e a mutação

**Por padrão a skill não escreve nada no seu projeto.** `--write` é o único jeito de
mudar isso, e ele existe por um motivo concreto: **a mutação reescreve o seu source
no lugar** e o reverte ao terminar. Se a ferramenta morrer no meio — timeout, crash,
Ctrl-C — a sua árvore fica mutada. Uma branch descartável torna isso reversível.

```
/white-box-qa C:\projetos\minha-api --write
```

O que acontece:

```
F2.5  → git checkout -b wbqa/20260714-153000     (recusa se a árvore estiver suja)
F3    → mutação roda; o finally descarta tudo e PROVA que a árvore voltou limpa
F3.6  → gera os testes que faltam, RODA, e prova o delta de cobertura
F6    → você fica na branch wbqa/. Nada foi enviado a lugar nenhum.
        para voltar:  git checkout main
        para apagar:  git branch -D wbqa/20260714-153000
```

A F3.6 é o que muda a entrega. Num exemplo real deste repositório:

```
hotspots.json  →  charge.py::calcular_taxa  CCN=8  risco=4.0
                  linhas nunca executadas: [4, 5, 6, 7, 9, 11, 13]

o agent lê o predicado:  `elif tipo == "debito"` nunca rodou
                         → o caso de teste é tipo="debito"

resultado:  src/payments/charge.py: 46.15% → 100%  (Δ +53.85)
            7 linhas que nunca haviam executado, agora executam
            1 arquivo commitado. Seu .env não commitado: intocado.
```

**O que a geração NÃO consegue fazer:** escrever código-fonte (só arquivo com nome de
teste), sobrescrever um teste escrito por uma pessoa (o gerado carrega um sentinel no
cabeçalho), tocar o `conftest.py`, ou varrer seus arquivos untracked para dentro do
nosso commit (`git add -A` é proibido — estagiamos por nome).

**Teste gerado que falha** ou achou um bug real (vira achado, vai para o refutador da
F4.5) ou está errado (é descartado). **Nunca sai um teste vermelho.**

Garantias, todas em código (`_git_workspace.py`), nenhuma no prompt:

| | |
|---|---|
| árvore suja | **recusa.** Sem baseline limpo o rollback apagaria o *seu* trabalho. |
| `git checkout -- .` | só em `wbqa/*`. Na sua branch é **recusa**, não aviso. |
| `push` · `merge` · `rebase` · `reset` · `clean` · `--force` · `--no-verify` | **nunca**, sob nenhuma flag. |
| sua branch original | nunca se move. |
| `mutmut` / `stryker` no Bash | **fora da allowlist.** A única porta é o `run_mutation.py`, que garante a limpeza. |

**O custo que você assume:** com `--write`, `git checkout -b`/`add`/`commit` entram na
allowlist. No Copilot, onde `allowed-tools` pré-aprova shell, isso amplia o alcance de
uma eventual injeção de prompt num repositório hostil. Mitigado pela árvore limpa +
branch nova + zero push — mas é um aumento real da superfície, e por isso é opt-in.

## Cobertura pesa no veredito — se você disser o que importa

A regra do veredito continua **uma só** (`critical > 0 → NO-GO`…), e ela lê
`findings.json`. O que mudou é que a cobertura agora **produz achado**, em vez de
virar rodapé no PDF gerencial.

A escalada é destravada por **declaração**, nunca por inferência. No
`wbqa.config.json`:

```json
{ "critical_paths": ["src/payments/**", "src/auth/**"] }
```

Um arquivo que casa e está a **0%** → `critical`. Abaixo da meta → `high`. **Sem o
campo declarado, tudo continua `info`** — a skill não tem como saber se o módulo
descoberto é a cobrança ou um botão, e chutar isso seria inventar arquitetura.

Duas coisas que nenhum percentual revela, e que o censo pega:

- **`it.only` / `fdescribe`** → `high`. Não desligam *um* teste: desligam **todos os
  outros**. Uma suíte de 400 vira 1, e o CI segue verde.
- **arquivo de teste sem uma asserção** → `medium`. Executa o código, não verifica
  nada, e **infla a cobertura**.

## Por que a F3.5 existe

As ferramentas não bastam. `semgrep` pode não estar instalado (e `npx` é
proibido), `bandit` só enxerga Python, `eslint` só enxerga o que suas regras
cobrem — e **nenhum deles conhece a convenção deste projeto**. Sem a F3.5, uma
avaliação sem tooling não acha nada.

Um hit de `Grep` é **candidato**, não achado: só vira achado depois de o agent
abrir o arquivo, ler o contexto e responder à pergunta de confirmação da matriz.
Candidato que não passa **morre** e não polui o relatório.

## Por que a F4.5 existe

Achar um bug e concordar consigo mesmo não é verificação. Um relatório cheio de
`critical` plausíveis mas falsos destrói a confiança na avaliação inteira mais
rápido do que um relatório que não achou nada. O `wbqa-refuter` é o custo que um
`critical` paga para sair — e o veredito dele (`survived`/`refuted`/`inconclusive`,
com o argumento) fica registrado no achado.

## Argumentos

| Argumento | Efeito |
|---|---|
| `<project-path>` | Repositório a avaliar (obrigatório). |
| `--dry-run` | Só F0–F2 (inventário + plano), sem executar comandos. |
| `--scope=<módulo>` | Restringe a avaliação a um módulo/diretório. |
| `--no-exec` | Pula F3. **A F3.5 continua rodando** — a varredura não depende de tooling. |
| `--no-cloudflare` | Pula a auditoria `aec-security-audit` (F4.1), que por padrão roda junto com o `security-auditor`. É escolha explícita: não torna a avaliação PARCIAL. Recomendado em repo com menos de ~30 arquivos de código. |
| `--deps-online` | Pré-consentimento p/ consultar fontes online de vulnerabilidade na F3.8 (envia a lista de dependências a osv.dev/GitHub). Sem ela, o auditor ainda pode propor online no gate; sem consentimento, a F3.8 fica offline (T3). |
| `--no-pdf` | **Legado.** Diagnóstico parcial; não produz entrega final. |

## Canal de perguntas

O gate F2 e a capa do relatório precisam falar com o humano. Nenhuma ferramenta de
pergunta é universal, então a ordem é: **`wbqa.config.json`** na raiz do projeto →
a ferramenta do harness (`AskUserQuestion` no Claude Code, `vscode_askQuestions` no
Copilot/VS Code) → **pergunta em texto puro**. Detalhe e schema da config em
`references/phases-F0-F2.md`.

A config **não** aprova o gate: `f2_gate=APPROVED` continua exigindo o "sim" humano
direto de quem vai executar F3.

## Dependências

- **`python3` (obrigatório)** — os scripts do fluxo.
- **ReportLab + pypdf (obrigatórios p/ a entrega)** — render e gate de qualidade dos
  PDFs em F6. Ausentes → **auto-instalados** em `.runtime/site-packages` da própria
  skill (`pip install --target`, nunca global/`--user`/projeto). Instalação falha →
  falha bloqueante (exit 2), nunca mascarada como sucesso.
- **`graphify-codebase-map`** (opcional) — mapa de dependências em F1.
- **`autoresearch:security`** (opcional) — STRIDE/OWASP extra em F4.
- **OSV (opcional, F3.8)** — a auditoria de dependências usa a OSV.dev API (online,
  sob consentimento) ou um snapshot OSV local (`osv_snapshot_path`, offline). Sem
  nenhum dos dois a F3.8 inventaria as dependências e registra a limitação de que a
  checagem de vulnerabilidade não pôde rodar. O snapshot **não** é versionado. A
  checagem de "defasada" (`_latest_source`) só roda no mesmo caminho online (T2);
  offline sai "não avaliada".

Verificador ausente (coverage/mutation/SAST) → instalar **local-only** via
`install_tools.py`, e **só** com `f2_gate=APPROVED` + o comando no
`plan_commands.json`. `node_modules` ausente → `prepare_tooling.py` (`npm ci
--ignore-scripts`), também gateado. Fora dessas duas exceções (ADR-0044), **nunca
instalar**. `npx` é proibido.

## Fallback

- **Ferramenta de stack ausente** → reportar limitação e seguir. **A F3.5 cobre o
  vazio**: a avaliação nunca fica sem achados por falta de tooling.
- **Coverage ausente** → seguir com `limitation` registrada.
- **ReportLab/pypdf não instaláveis** → F6 falha (exit 2). Não há entrega sem PDF.
- **Governança obrigatória ausente sem canal humano** → bloquear, nunca preencher
  com "Não informado".

## References

- `references/sweep-matrix.md` — a matriz da varredura autônoma (F3.5).
- `references/logic-matrix.md` — a matriz L1–L8 da validação de regras e lógica (F3.9).
- `references/phases-F0-F2.md` — canal de perguntas, setup, inventário, gate.
- `references/phases-F3-F6.md` — execução, contrato F4, refutação F4.5, entrega.
- `references/findings-schema.md` — schema do achado + a regra de prova do `confirmed`.
- `references/stack-detection-matrix.md` — 7 stacks, incl. dotnet (runners/linters/coverage/SAST).
- `references/report-template.md` — template do `report.md`.

## Segurança

- **Gate F2** — `plan.md` aprovado é pré-condição de qualquer execução.
- **Bash default-deny** — allowlist fechada; deleção, git de escrita, instalação
  direta, `sudo`, docker de estado, pipe-to-shell e DML/DDL são proibidos.

### `allowed-tools` — o que essa linha custa, e como pagar menos

O frontmatter declara uma **união de dois vocabulários**:
`Bash, Read, Grep, Glob, Task, AskUserQuestion, execute, shell, read, search, agent`.
As duas semânticas diferem, e **os nomes de tool também**: cada harness reconhece os
seus e **ignora** os do outro. Por isso a união funciona — não há como uma linha só
usar os mesmos nomes para os dois.

- **Claude Code** lê como uma **allowlist** e reconhece `Bash, Read, Grep, Glob,
  Task, AskUserQuestion`. Note o que **não** está lá — `Write` e `Edit`. A skill não
  escreve no código do projeto (escreve via scripts, sob a Bash Policy), e isso é
  restrição enforçada. Os nomes do Copilot (`execute`, `shell`, `search`, `agent`)
  são entradas inertes aqui — não existem como tools no Claude, então não concedem
  nada.
- **Copilot** lê como **pré-aprovação** e reconhece `execute`/`shell` (o shell que
  roda os scripts), `read`, `search`, `agent`. **É isto que faltava:** os nomes do
  Claude (`Bash`, `Grep`, `Task`…) são *ignorados* pelo Copilot, então declarar só
  eles pré-aprovava **nada** — cada um dos ~46 scripts pedia confirmação, o modelo
  travava nos avisos de tool e caía numa revisão livre, sem criar `evidence/`. Com
  `execute`/`shell` na lista, o shell finalmente roda sem confirmação a cada passo.

**Seja honesto sobre a troca.** A Bash Policy desta skill é **contratual**: não há
wrapper interceptando a execução. No Copilot, a confirmação por comando era o único
guard *duro* que existia, e pré-aprovar `Bash` o remove. A doc do GitHub avisa, e
o aviso é correto: pré-aprovar shell *"can allow attacker-controlled skills or
prompt injections to execute arbitrary commands in your environment"*.

**Recupere a barreira dura.** No Copilot CLI, regras de negação **sempre** vencem
as de permissão — inclusive um `--allow-all`. Rode a avaliação assim, e o
destrutivo volta a ser impossível, não apenas proibido no papel:

```bash
copilot \
  --available-tools='bash,read,search,agent' \
  --deny-tool='shell(rm), shell(rmdir), shell(del), shell(sudo), shell(chmod), shell(chown)' \
  --deny-tool='shell(git push), shell(git commit), shell(git reset), shell(git clean), shell(git checkout)' \
  --deny-tool='shell(pip install), shell(npm install), shell(yarn add), shell(apt), shell(brew)' \
  --deny-tool='shell(curl), shell(wget), shell(docker)'
```

`--available-tools` já tira `edit`/`write`/`web` do alcance do modelo — ele nem sabe
que existem. Os `--deny-tool` espelham a denylist desta skill, mas **enforçados pelo
runtime**, não pelo contrato.

As duas exceções sancionadas continuam funcionando: `install_tools.py` e
`prepare_tooling.py` chamam o gerenciador de pacotes **de dentro do Python**, não
como comando de shell digitado pelo agent — a negação de `shell(pip install)` não
os atinge, e é justamente essa a diferença que a política quer preservar.

**E é exatamente aí que está o limite da denylist, então não se iluda com ela.**
Ela impede o **agent** de digitar um comando destrutivo. Ela não impede um *script
da skill* de fazer o que quiser: o runtime vê `python3 build_pdf_report.py` e
aprova; o que aquele processo faz por dentro é invisível para ele. A fronteira real
de confiança é o **código-fonte desta skill** — que é precisamente o motivo de a
doc do GitHub condicionar a pré-aprovação a *"if you have reviewed this skill and
any referenced scripts, and you fully trust their source"*.

Consequência prática para a biblioteca: **um PR que altere `skills/white-box-qa/scripts/`
é uma mudança de superfície de segurança**, não um detalhe de implementação. Revise
como tal.
- **Evidence isolada** — escrita só em `evidence/<ts>/`; código-fonte e `.claude`
  (settings/hooks/plugins) são protegidos.
- **Redaction (F6)** — secrets redatados recursivamente antes de exportar.
  `safe_to_export: false` bloqueia **PDF e SARIF**.
- **Reviewers DIAGNOSTICS_ONLY** — `security-auditor` / `wbqa-code-reviewer` /
  `wbqa-refuter` só diagnosticam: não aplicam, não commitam, não escrevem.

## Testes

```bash
python3 tests/test_verification_contract.py   # prova exigida p/ `confirmed`, refutação
python3 tests/test_build_sarif.py             # geração do SARIF
```

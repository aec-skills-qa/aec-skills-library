# Sweep Matrix — F3.5, a varredura que o agent faz sozinho

Esta fase existe porque as ferramentas não bastam. `semgrep` pode não estar
instalado, `bandit` só enxerga Python, `eslint` só enxerga o que suas regras
cobrem — e nenhum deles entende a regra de negócio do projeto. **F3.5 é o agent
caçando com `Grep` / `Glob` / `Read`**, sem depender de ferramenta externa.

Roda **sempre**, inclusive com `--no-exec` e inclusive quando toda ferramenta
falhou. É a única fase que não pode ser pulada por ausência de tooling.

## A regra que separa isto de um `grep` cego

Um hit de `Grep` **não é um achado**. É um *candidato*. O que transforma
candidato em achado é a coluna **Confirmar por leitura**: você abre o arquivo,
lê o contexto ao redor e responde à pergunta dela. Se a resposta for "não", o
candidato morre ali e **não** entra em `findings.json`.

Todo achado nascido aqui carrega `source: wbqa-sweep` e `sweep_id: <ID da linha>`.

```
detectar (Grep)  →  ler o contexto (Read)  →  responder à pergunta de confirmação
                 →  sobrou?  →  achado, com line real + evidence literal
                 →  morreu?  →  descartado, sem ruído no relatório
```

## S1 — Segredo hardcoded

| | |
|---|---|
| **Padrões** | `(?i)(password\|passwd\|secret\|token\|api[_-]?key\|private[_-]?key\|client[_-]?secret)\s*[:=]\s*["'][^"']{6,}["']`<br>`(?i)(aws_access_key_id\|aws_secret_access_key)`<br>`-----BEGIN [A-Z ]*PRIVATE KEY-----`<br>`(?i)(mongodb\|postgres\|postgresql\|mysql\|redis)://[^\s"']*:[^\s"'@]+@`<br>`(?i)-D\s*sonar\.login\s*=\s*\S{8,}`<br>`(?i)(login\|token\|key)\s*=\s*[A-Za-z0-9_\-]{16,}` (valor **sem aspas**, dentro de linha de comando) |
| **Confirmar por leitura** | O valor é real ou é placeholder/exemplo/fixture? `password = "changeme"`, `"your-api-key-here"`, `os.getenv(...)` e valores em `*.example`/`*.sample`/`docs/` **não são achados**. Um valor de teste em `tests/` é `low`, não `critical`.<br><br>**Público por design não é segredo.** Estes nomes identificam valor que o navegador precisa ver e que o fornecedor publica: `*_SITE_KEY` (reCAPTCHA, hCaptcha), `*_CLIENT_ID` / `*_APP_ID` de OAuth, `NEXT_PUBLIC_*_ID`, `*_PUBLISHABLE_KEY` (Stripe `pk_*`), `*_MEASUREMENT_ID`. Reportá-los queima a credibilidade do achado inteiro — na run 20260721-104409 o mesmo achado misturou 2 valores públicos com 3 segredos reais. Um `*_CLIENT_SECRET`, um `*_SECRET_KEY` ou um `sk_*` continua sendo achado, mesmo com prefixo `NEXT_PUBLIC_`: o prefixo prova que vai ao bundle, o que **agrava**.<br><br>**Procure também dentro de valores de script.** `package.json` `scripts`, `Makefile`, `*.yml` de CI: credencial em linha de comando raramente tem aspas ao redor e escapa do padrão principal. Na run 20260721-173653 o token do SonarQube estava em `scripts.scan` e passou batido. |
| **Se confirmar** | `category: security` · `severity: critical` (produção) / `low` (fixture) · `cwe: CWE-798` |

**Pacotes de build:** secrets também vazam em artefatos de distribuição
(`.nupkg`/`.jar`/`.war`/`.zip`). A F3.5 roda `scan_build_artifacts.py`, que trata
cada pacote como ZIP e varre o conteúdo textual (sem decompilar binário). Achados
saem com `sweep_id: S1`, `CWE-798`.

## S2 — Execução dinâmica

| | |
|---|---|
| **Padrões** | `\beval\s*\(` · `\bexec\s*\(` · `new Function\s*\(` · `setTimeout\s*\(\s*["']` · `subprocess.*shell\s*=\s*True` · `os\.system\s*\(` · `child_process\.exec\s*\(` |
| **Confirmar por leitura** | O argumento vem de entrada externa (request, argv, env, arquivo, DB) ou é literal fixo no código? **Rastreie a origem do argumento.** Literal constante → `informational`, não risco. |
| **Se confirmar** | `category: security` · `critical` se a origem for externa · `cwe: CWE-95` / `CWE-78` |

## S3 — SQL concatenado

| | |
|---|---|
| **Padrões** | `(?i)(select\|insert\|update\|delete).*["']\s*\+` · `(?i)execute\s*\(\s*f["']` · `(?i)cursor\.execute\s*\(\s*["'].*%s.*["']\s*%` · `\$\{[^}]+\}` dentro de template com `SELECT`/`WHERE` |
| **Confirmar por leitura** | A variável interpolada vem do usuário? Ou é um nome de tabela/coluna constante? ORM com bind parameters (`?`, `:name`, `$1`) **não é achado**. |
| **Se confirmar** | `category: security` · `critical`/`high` · `cwe: CWE-89` · exige `replication_steps` |

## S4 — Rota sem autorização

| | |
|---|---|
| **Padrões** | `@(app\|router)\.(get\|post\|put\|delete\|patch)` · `@RequestMapping\|@GetMapping\|@PostMapping` · `router\.(get\|post\|put\|delete)\s*\(` |
| **Confirmar por leitura** | Enumere **todas** as rotas. Para cada uma: existe decorator/middleware de auth (`@login_required`, `authenticate`, `requireAuth`, guard, `@PreAuthorize`)? Compare com as rotas **irmãs** do mesmo arquivo — a que destoa é a suspeita. Rota pública por design (`/health`, `/login`, `/metrics`) **não é achado**. |
| **Se confirmar** | `category: security` · `high` · `cwe: CWE-862` · exige `replication_steps` |
| **Cuidado** | Com `server_side_authz=true` (declarado no gate F2), um controle de UI ausente ganha `residual_severity`. Uma **rota de API** sem auth, não — o servidor *é* o escopo. |
| **Variante BOLA por objeto** | Alvo: rota com identificador de recurso (`/{id}`, `/users/:id`, `?id=`) cujo handler carrega/edita o objeto **sem** filtrar por dono (`where user_id = current_user`, escopo de tenant). Confirmar por leitura: o handler compara o dono do objeto com o chamador? Uma rota que faz `Model.find(id)` e devolve, sem checar posse, é BOLA. Se confirmar: `category: security` · `high` · `cwe: CWE-639` · exige `replication_steps`. |

## S5 — Configuração permissiva

| | |
|---|---|
| **Padrões** | `Access-Control-Allow-Origin.*\*` · `cors\(\s*\)` sem opções · `(?i)verify\s*=\s*False` · `rejectUnauthorized:\s*false` · `(?i)debug\s*[:=]\s*true` · `ALLOWED_HOSTS\s*=\s*\[\s*["']\*` · `(?i)csrf.*disable` |
| **Confirmar por leitura** | O arquivo é de produção ou de dev/test? Um `DEBUG=True` em `settings/dev.py` é `informational`. Em `settings/production.py`, é `high`. **Leia qual config o deploy carrega.** |
| **Se confirmar** | `category: security` · `cwe: CWE-16` |

## S6 — Criptografia fraca

| | |
|---|---|
| **Padrões** | `(?i)\b(md5\|sha1)\b` · `DES\|RC4\|ECB` · `Math\.random\s*\(\).*(?i)(token\|secret\|password\|nonce)` · `random\.random\(\).*(?i)(token\|key)` |
| **Confirmar por leitura** | MD5 usado para **senha/assinatura/token** é achado. MD5 usado como chave de cache ou checksum de arquivo **não é**. Leia o que é feito com o digest. |
| **Se confirmar** | `category: security` · `high` se for senha/token · `cwe: CWE-327` / `CWE-338` |

## S7 — Erro engolido

| | |
|---|---|
| **Padrões** | `except\s*:\s*(pass\|\.\.\.)` · `except Exception\s*:\s*pass` · `catch\s*\([^)]*\)\s*\{\s*\}` · `\.catch\s*\(\s*\(\)\s*=>\s*\{\s*\}\s*\)` |
| **Confirmar por leitura** | O bloco vazio esconde uma falha que importa (I/O, auth, transação, validação) ou é um cleanup deliberado com comentário explicando? Um `except ImportError: pass` num fallback de import **não é achado**. |
| **Se confirmar** | `category: reliability` · `medium` · `cwe: CWE-390` |

## S8 — Path traversal / deserialização

| | |
|---|---|
| **Padrões** | `open\s*\(\s*.*\+` · `os\.path\.join\s*\([^)]*request` · `pickle\.loads?\s*\(` · `yaml\.load\s*\((?!.*SafeLoader)` · `JSON\.parse.*eval` · `readObject\s*\(` |
| **Confirmar por leitura** | O caminho ou o payload vem do usuário? Existe normalização/allowlist antes (`os.path.realpath` + prefixo checado, `secure_filename`)? |
| **Se confirmar** | `category: security` · `high`/`critical` · `cwe: CWE-22` / `CWE-502` |

## S9 — Superfície de teste real

Não é um grep de risco — é o que impede a mentira mais comum do relatório:
**"0 testes"** quando existem, ou "cobertura ok" quando os testes não asseguram
nada.

Isto **não é amostragem**. Uma amostra de 3 arquivos numa suíte de 400 não sustenta
conclusão nenhuma — e o trabalho é mecânico, então quem faz é o script:

```
python3 scripts/audit_tests.py <project_root>   →  inventory/test_census.json
```

| | |
|---|---|
| **Fazer** | Rodar `audit_tests.py`. Ele varre **100%** dos arquivos de teste e conta asserções, `skip`/`xfail`/`@Disabled` e testes **focados** (`it.only`, `fdescribe`). |
| **Confirmar por leitura** | Abra os **outliers que o script apontou** — não uma amostra aleatória. Cada arquivo em `files_without_assertions`: ele realmente não verifica nada, ou usa um helper de asserção que o regex não conhece? Candidato que não sobrevive à leitura **morre aqui**. |
| **Registrar** | Os achados saem determinísticos do `coverage_findings.py` (ver F4), não da sua avaliação: `focused` → `high`, `files_without_assertions` → `medium`. |
| **Nunca** | Reportar "sem testes" sem ter rodado o censo. É a falha que a própria doc chama de "0 tests should attempt real discovery". |

**Por que `it.only` é `high` e não uma nota de rodapé:** ele não desliga um teste,
desliga **todos os outros**. Um `.only` esquecido reduz uma suíte de 400 testes a 1,
e o CI continua verde. É a forma mais silenciosa de a cobertura mentir — e nenhum
percentual a revela.

O `helpers_excluded` do censo lista o que ficou **de fora** da contagem (arquivos sob
`tests/` que não declaram teste algum — factories, fixtures, fakes). Um helper sem
asserção é normal; acusá-lo queima a credibilidade da seção inteira.

## S10 — Deriva do que o projeto já decidiu

O achado mais útil não é o padrão genérico — é o lugar onde **este** projeto
contraria a **própria** regra.

| | |
|---|---|
| **Fazer** | Do inventário da F1, pegue os padrões dominantes: como as outras rotas autenticam, como os outros módulos tratam erro, como as outras queries são parametrizadas. Então procure o **outlier**. |
| **Confirmar por leitura** | O outlier é um bug ou uma exceção justificada (comentada, documentada, testada)? |
| **Se confirmar** | `severity_reference` = a regra do próprio projeto (ex.: "as demais 14 rotas usam `@requireAuth`"). É o `severity_reference` mais forte que existe: não é uma norma abstrata, é o padrão que o time já escolheu. |

## S11 — Mass assignment

| | |
|---|---|
| **Padrões** | `Model\(\s*\*\*(request\|req\|params\|body)` · `Object\.assign\(\s*[A-Za-z_]+\s*,\s*(req\|request)\.body` · `(create\|update\|save)\(\s*(req\|request)\.body\s*\)` · Java `@ModelAttribute` sem `@InitBinder`/allowlist |
| **Confirmar por leitura** | O bind copia o corpo inteiro para uma entidade persistida sem allowlist de campos? Campos sensíveis (`role`, `is_admin`, `balance`) ficam graváveis pelo cliente? |
| **Se confirmar** | `category: security` · `high` · `cwe: CWE-915` · exige `replication_steps` |
| **Cuidado** | Um DTO explícito com campos nomeados **não** é achado; o alvo é o bind cego. |

## S12 — Excessive data exposure

| | |
|---|---|
| **Padrões** | `res\.(json\|send)\(\s*(user\|row\|record\|result\|entity)\s*\)` · `return\s+(user\|entity\|model\|row)\b` num handler de resposta · serialização do objeto inteiro sem projeção/DTO |
| **Confirmar por leitura** | O objeto retornado carrega campos sensíveis (hash de senha, token, documento, dados de outro usuário) que o cliente não deveria ver? Compare com endpoints irmãos que projetam campos. |
| **Se confirmar** | `category: security` · `high` se expõe credencial/PII, senão `medium` · `cwe: CWE-213` · exige `replication_steps` quando `high` |
| **Cuidado** | Endpoint que já projeta/filtra campos não é achado. |

## S13 — SSRF

| | |
|---|---|
| **Padrões** | `(requests\.(get\|post)\|urllib\.request\|fetch\|axios\.(get\|post)\|http\.get\|HttpClient)\s*\(` com URL derivada de `(req\|request\|params\|query\|body)` · alerta extra para `169\.254\.169\.254` (metadata cloud) ou `localhost`/`127\.0\.0\.1` alcançáveis |
| **Confirmar por leitura** | A URL/host vem de entrada externa e chega ao request sem allowlist de destino? Um host constante/config **não** é SSRF. |
| **Se confirmar** | `category: security` · `high`/`critical` (se alcança metadata interno) · `cwe: CWE-918` · exige `replication_steps` |

## S14 — Rate-limiting / resource consumption

| | |
|---|---|
| **Padrões** | Endpoint sensível (`login`, `signin`, `otp`, `reset[-_]?password`, `token`, exportação/relatório caro) **sem** `rate.?limit\|throttle\|@Throttle\|express-rate-limit\|slow.?down\|bucket` no código nem gateway declarado no inventário |
| **Confirmar por leitura** | Existe rate-limit/throttle no handler, num middleware global, ou num gateway que a F1 registrou? Ausência em endpoint de autenticação é o caso forte. |
| **Se confirmar** | `category: security` · `medium` (padrão) / `high` (endpoint de auth) · `cwe: CWE-770` · exige `replication_steps` quando `high` |
| **Cuidado** | Rate-limit no gateway/infra declarado na F1 mitiga — registrar como `residual_severity` se `server_side_authz`/infra foi declarada. |

## Registro da fase

F3.5 grava um resumo em `evidence/<ts>/inventory/sweep.md` via `write_evidence.py`,
com, por sweep: padrão rodado, nº de candidatos, nº confirmados, nº descartados —
**e por que os descartados morreram**. Um sweep que roda e não acha nada é
resultado, não silêncio: registre `0 candidatos` explicitamente.

Registre também a fase no `exec_log.jsonl` (`phase: "F3.5"`, `command: "sweep:<ID>"`),
mesmo ledger dos demais — é o que prova que a varredura aconteceu.

## Contagem obrigatória por eixo

O `sweep.md` abre com uma tabela de uma linha por eixo, **sempre os quatorze**, mesmo
que o eixo não tenha rendido nada:

```markdown
| Eixo | Candidatos | Confirmados | Nota |
|---|---|---|---|
| S1 | 4 | 2 | 2 eram valores públicos por design |
| S2 | 0 | 0 | |
| S11 | 0 | 0 | |
| S12 | 0 | 0 | |
| S13 | 0 | 0 | |
| S14 | 0 | 0 | |
```

`Candidatos` é o que o padrão casou antes da leitura; `Confirmados` é o que sobrou
depois. Um eixo que você não varreu sai com `Candidatos: n/a` e a razão na nota —
nunca `0`, que afirma ter olhado.

Sem isso, eixo não varrido e eixo varrido sem achado ficam idênticos: o mesmo
repositório rodou 20260721-080923 com 12 achados e 20260721-104409 com 8, e a
diferença não apareceu em lugar nenhum. Valide com
`python3 scripts/validate_sweep_counts.py <evidence_dir>/inventory/sweep.md`.

# Report Template

`report.md` is rendered from `findings.json` (both canonical). The header must declare the assisted, non-exhaustive nature.

```markdown
# White-Box QA Assessment v1 — Avaliação Assistida

> **Nota de não-garantia:** esta é uma avaliação **assistida**. NÃO garante
> cobertura exaustiva nem constitui auditoria formal certificada. O escopo
> efetivo é o `plan.md` aprovado. Cada achado é uma **hipótese** com
> `false_positive_risk`, não um veredicto.

## Metadata

- Projeto: `<project_path>`
- Timestamp: `<YYYYMMDD-HHMMSS>`
- Stack: `<primary_stack>` (`<detected_stacks>`)
- Commit: `<short-sha>`
- Escopo (plan.md): `<scope>`

## Resumo executivo

<!-- SE nenhum teste do projeto rodou (todos `skipped` no exec_log) OU a cobertura
     não foi medida, a PRIMEIRA linha do resumo executivo DEVE ser este aviso, em
     negrito, ANTES do Status. Um "GO" sobre código cujos testes nunca rodaram não
     pode ser lido sozinho. -->
> **⚠️ AVALIAÇÃO PARCIAL** — `<nenhum teste do projeto foi executado | a cobertura não foi medida>`. O Status abaixo deriva apenas de análise estática e dos achados registrados; **o comportamento do código NÃO foi verificado nesta execução**. Autorize os comandos de teste (`authorized_commands` no `wbqa.config.json`) e rode de novo antes de decidir sobre o release.

- **Status:** `<GO | GO com ressalvas | NO-GO>` — derivado exclusivamente de `findings.json`: `critical > 0 → NO-GO`; senão `high > 0 → GO com ressalvas`; caso contrário `GO`. Nunca recomputar em outras seções. Nunca basear em cobertura.
- Achados por severidade: critical N · high N · medium N · low N · info N
- Cobertura: `<coverage_pct>%` (fonte: `<source_file>` | limitação: `<limitation>`)
- Redaction: `<status>` — `<total_fields_redacted>` campo(s) sanitizado(s), padrões `<patterns_matched>`; `safe_to_export`: `<true|false>`
- **Confiança da avaliação:** `<confidence.score>`/100 — qualidade da **execução** do wbqa (não do alvo), da rubrica de 6 dimensões da F7. Um score `< 60` **reforça** o aviso de avaliação parcial acima; **nunca** altera o Status.

> **Status de redaction (regra):** o relatório é gerado em F5, mas a linha de redaction reflete o `redaction_report.json` real. Quando `redaction_report.json` já existe (F6 executado), escrever **"redaction executada"** com as contagens reais — **nunca** "redaction pendente". Só usar "pendente" se o relatório for emitido antes de F6 e `redaction_report.json` ainda estiver com os campos nulos do skeleton.

## Comandos executados (F3)

| Comando | Exit | Artefato |
|---|---|---|
| `<cmd>` | `<code>` | `<artifact>` |

## Contexto de arquitetura (declarado no gate F2)

- Tipo de repositório: `<repo_kind>` (`frontend-only` | `backend-only` | `fullstack-monorepo`)
- Autorização imposta no servidor: `<server_side_authz>` (`true` | `false` | `unknown`)

> Declarado pelo time, **não verificado** por esta avaliação — o backend está
> fora do escopo quando `repo_kind` não é `fullstack-monorepo`. Achados de
> controle client-side rebaixados por essa premissa exibem `residual_severity` e
> a premissa que os mitiga; a severidade original é preservada.

## Legenda

- **Severidade** — `critical` · `high` · `medium` · `low` · `info` (critério e SLA em §7.2 do PDF técnico).
- **Tipo de achado** — `risk` (problema a corrigir ou aceitar) · `informational` (observação de contexto, sem risco direto) · `positive` (boa prática já implementada, registrada para manter e replicar).

## Achados

### `<id>` — `<severity>` — `<category>` — `<finding_type>`

- **Arquivo:** `<file>`
- **Cenário:** `<replication_steps>` <!-- obrigatório em security critical/high -->
- **Evidência:** `<evidence>`
- **Impacto:** `<impact>` <!-- nunca prefixar com pseudo-classificação ("Nenhum —", "Positivo —"); isso é `finding_type` -->
- **Hipótese de causa raiz:** `<root_cause_hypothesis>`
- **Recomendação:** `<recommendation>`
- **Severidade residual:** `<residual_severity>` — mitigado por premissa declarada, não verificada: `<mitigated_by_assumption>` <!-- só quando presente -->
- **Embasamento de severidade:** `<severity_reference | "não identificado — severidade a confirmar">`
- **Verificação:** `<verification_status>` — `<verification_method>`
- **Refutação:** `<refutation.verdict>` por `<refutation.by>` — `<refutation.argument>` <!-- obrigatório em critical/high -->
- **Risco de falso positivo:** `<false_positive_risk>`
- **Origem:** `<source>` <!-- `wbqa-sweep` + `sweep_id` quando nasceu da varredura F3.5 -->

> **Como ler a refutação.** Todo achado `critical`/`high` foi entregue a um agent
> cuja tarefa era **derrubá-lo**. `survived` significa que ele tentou e não
> conseguiu — é o selo mais forte que esta avaliação emite. `inconclusive`
> significa que faltou informação para julgar, e o achado fica limitado a
> `partially_verified`. Achado `refuted` não aparece aqui como grave: foi
> rebaixado ou retirado.

## Recomendações

### Acionável (risco)

<!-- achados cuja severidade efetiva (residual quando houver) é medium ou pior -->

### Padronização/consistência

<!-- achados low/info: alinham o projeto ao padrão dos demais, não corrigem risco -->

> O veredito GO/NO-GO consome a **severidade efetiva** (`residual_severity`
> quando declarada, senão `severity`). A contagem por severidade acima continua
> usando a severidade **original** — mitigar por premissa não apaga a evidência.

<!-- Seção condicional: incluir APENAS quando metadata.has_unit_tests = "false" -->
## Cobertura de Testes Unitários (Informativo)

> **Nota:** O time declarou no gate F2 que este projeto não mantém testes unitários.
> Os achados abaixo referem-se à ausência/baixa cobertura de testes unitários e têm
> **caráter exclusivamente informativo** — não impactam o veredito GO/NO-GO.
> A classificação `info` reflete a decisão de projeto registrada no gate, não a ausência
> de relevância técnica.

<!-- Listar aqui os findings com category: coverage e severity: info rebaixados por has_unit_tests=false -->
<!-- Formato idêntico ao de "## Achados"; campo embasamento de severidade incluído quando disponível -->

## Limitações

- Avaliação assistida — não exaustiva.
- Escopo restrito ao `plan.md` aprovado.
- Ferramentas ausentes / coverage ausente são reportadas, não instaladas.
```

## PDF derivation

When `safe_to_export: true` and ReportLab is available, **two PDFs** are derived from this `report.md` / `findings.json` via `build_pdf_report.py` (ReportLab): `report-technical.pdf` (dev team — full findings with redacted evidence) and `report-management.pdf` (PO/SM — executive summary, no code/evidence). PDFs are never a canonical source — `report.md` and `findings.json` are.

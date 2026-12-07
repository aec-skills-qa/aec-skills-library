# Logic Matrix — F3.9, validação de regras e lógica

Cobertura mede o que executou; esta matriz pergunta se o que executou está **certo**.
Técnicas do ISTQB (tabela de decisão, transição de estado, valor fronteira, partição de
equivalência) aplicadas **por leitura**, contra as regras do `rules_catalog.json`.

A mesma disciplina da `sweep-matrix.md`: um hit de busca é **candidato**; só vira achado
depois de ler o contexto e responder a pergunta de confirmação. Candidato que morre vai
para `discarded`, com o motivo. Um eixo sem candidatos é resultado: `0`, nunca silêncio.

Ordem de trabalho: os `targets` do `logic_context.json`, na ordem dada. Em cada alvo,
comece pelos `uncovered_branch_lines` e pelas linhas de `mutation_survivors`.

## L1 — Tabela de decisão

| | |
|---|---|
| **Detectar** | Regras com ≥ 2 condições combinadas: `if`/`elif`/`switch`/`match` aninhados, `&&`/`||` com 3+ termos, cadeias de guarda sobre o mesmo objeto. |
| **Confirmar por leitura** | Monte a tabela: condições × ações. Toda coluna tem ação? Duas colunas levam a ações contraditórias? Alguma combinação cai no `else` por acidente? |
| **Se confirmar** | Combinação sem ação ou contraditória. `rule_violation` se a regra escrita define a ação; senão `logic_gap`. |

## L2 — Transição de estado

| | |
|---|---|
| **Detectar** | Campos `status`/`state`/`situacao`/`fase` atribuídos em mais de um lugar; enums de estado; métodos `cancel`/`approve`/`close`/`pay`. |
| **Confirmar por leitura** | Liste estados e transições. Uma transição **inválida** (cancelado → pago, fechado → aberto) é rejeitada? Algum estado é inalcançável ou sem saída? |
| **Se confirmar** | Transição inválida aceita → `logic_gap` (ou `rule_violation` se a regra lista as transições permitidas). |

## L3 — Valor fronteira

| | |
|---|---|
| **Detectar** | Comparações com literal ou constante: `> N`, `>= N`, `< N`, `<= N`, `range(`, `between`, limites em validação (`max_length`, `@Max`). Mutante sobrevivente de fronteira (`ConditionalsBoundary`, `EqualityOperator`) na linha é sinal forte. |
| **Confirmar por leitura** | O comparador é inclusivo/exclusivo como a regra diz? O mesmo limite aparece igual em todas as camadas (UI, API, domínio, banco)? |
| **Se confirmar** | Off-by-one contra a regra → `rule_violation`; limites divergentes entre camadas → `internal_inconsistency`. |

## L4 — Partição de equivalência

| | |
|---|---|
| **Detectar** | Entradas de regra (quantidade, valor, data, lista, texto) usadas sem guarda antes de cálculo, índice ou divisão. |
| **Confirmar por leitura** | O que acontece com null, vazio, zero, negativo, valor acima do tipo? Alguma partição inválida passa e produz resultado errado em vez de ser rejeitada? |
| **Se confirmar** | Partição sem tratamento → `logic_gap`; se a regra define a faixa válida → `rule_violation`. |

## L5 — Invariante

| | |
|---|---|
| **Detectar** | Totais, saldos, contadores e estoques atualizados em mais de um caminho; somatórios recalculados. |
| **Confirmar por leitura** | Todo caminho que altera o estado preserva a invariante (total = soma dos itens; saldo ≥ 0; estoque não negativo)? Há caminho de erro que altera parte e não desfaz? |
| **Se confirmar** | Caminho que quebra a invariante → `logic_gap` ou `rule_violation` se a invariante está escrita. |

## L6 — Condição composta

| | |
|---|---|
| **Detectar** | Expressões mistas `a || b && c` sem parênteses, negação de composto (`!(a && b)`), comparação de booleano com literal, condições repetidas. |
| **Confirmar por leitura** | A precedência produz o que o nome/comentário/regra dizem? A negação respeita De Morgan? Alguma condição é sempre verdadeira ou falsa (ramo morto)? |
| **Se confirmar** | `logic_gap` (ou `internal_inconsistency` se comentário/docstring diz outra coisa). |

## L7 — Regra duplicada divergente

| | |
|---|---|
| **Detectar** | O mesmo literal de regra (limite, taxa, lista de valores, código canônico) em 2+ arquivos: frontend e backend, dois serviços, validação e cálculo. |
| **Confirmar por leitura** | As cópias são a mesma regra? Os valores divergem? Uma lista canônica tem item a mais ou a menos? |
| **Se confirmar** | `internal_inconsistency`; `rule_violation` se uma das cópias contraria a regra escrita. |

## L8 — Numérico e temporal

| | |
|---|---|
| **Detectar** | Dinheiro em `float`/`double`; `round(` sem modo explícito; divisão inteira em percentual; `datetime.now()`/`new Date()` em regra de prazo; soma de dias/meses; comparação de datas com fuso misto. |
| **Confirmar por leitura** | O arredondamento é o da regra? A divisão trunca onde não devia? A regra de prazo quebra na virada de mês, ano bissexto ou fuso? |
| **Se confirmar** | `logic_gap`; `rule_violation` se a regra define arredondamento ou prazo. |

## Severidade e proveniência

- `rule_violation` exige regra do catálogo com `source_kind` `config` ou `doc`
  (o `write_findings.py` recusa o resto). Até `high`; `critical` só em `critical_paths`.
- `internal_inconsistency` (`oracle_provenance` `test`/`code`) e `logic_gap`
  (`oracle_provenance: none`): no máximo `medium`; até `high` só em `critical_paths` com
  sinal `coverage_uncovered` ou `mutation_survivor`.
- Todo achado lista `logic.signals`. Ramo não coberto e mutante sobrevivente no mesmo
  trecho → `confidence: high`.

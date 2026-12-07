# Findings Schema

`findings.json` is a canonical artifact:

```json
{
  "findings": [ /* finding objects */ ],
  "generated_at": "2026-06-17T12:00:00Z"
}
```

## Finding object

Every finding **must** carry all required fields. `validate_report_schema.py` collects all violations.

| Field | Type | Constraint |
|---|---|---|
| `id` | string | unique across the findings list |
| `severity` | string | one of `critical`, `high`, `medium`, `low`, `info` |
| `category` | string | e.g. `security`, `coverage`, `lint`, `test-failure`, `quality` |
| `file` | string | path (relative to project root) the finding refers to |
| `evidence` | string | non-empty; concrete excerpt / log / line reference |
| `impact` | string | what breaks or is at risk |
| `root_cause_hypothesis` | string | best current hypothesis (not a verdict) |
| `recommendation` | string | suggested remediation (advisory only) |
| `false_positive_risk` | string | `low` \| `medium` \| `high` |
| `status` | string | e.g. `open`, `triaged`, `dismissed` |
| `source` | string | which tool/reviewer produced it (e.g. `bandit`, `wbqa-code-reviewer`). **Reviewer sources** (`wbqa-code-reviewer`, `security-auditor`, `error-diagnostician-specialist`, `autoresearch:security`) are accepted only when proven to have run — an F4 `exec_log.jsonl` dispatch entry (`command=<name>`, `status=executed`) **or** `write_findings.py --reviewer <name>`. A reviewer source with no proof is **rejected** (provenance). Tool sources need no proof. |
| `verification_status` | string | one of `confirmed`, `partially_verified`, `not_reproduced`, `unverified`. A finding is **not** a bare hypothesis: it must declare how far it was verified (detect → investigate → reproduce → classify). |

Optional fields:

| Field | Type | Constraint |
|---|---|---|
| `line` | integer \| null | real source line (1-based). **Omit or set `null` when the real line is unknown** — never fabricate a fake `line: 1`. When given, must be a positive integer. |
| `cwe` | string \| null | CWE identifier (e.g. `"CWE-89"`). Source: `result.extra.metadata.cwe` in semgrep metadata. Omit or set `null` when the rule does not carry CWE data. Never fabricate. |
| `verification_method` | string | how verification was attempted (commands, manual review, repro). **Required for `critical`/`high`** — those may never ship as a bare hypothesis. Note this field alone no longer buys a `confirmed`: see the proof rule below. |
| `replication_steps` | string | O **cenário**: como se chega ao achado, em passos. **Obrigatório para `category: security` com `severity` `critical`/`high`** — uma alegação grave de segurança não pode obrigar o leitor a reconstruir o caminho de ataque a partir de um `file:line`. Distinto de `verification_method`: aquele é como o **avaliador** confirmou; este é o caminho que o **dev** percorre. |
| `commands_run` | list | commands executed during verification (e.g. `["npm audit --json"]`). |
| `confidence` | string | one of `high`, `medium`, `low`. When present, must be in the set. |
| `why_not_fully_verified` | string | **Required when `verification_status` is `not_reproduced` or `unverified`** — explain why it could not be confirmed, so a low-confidence claim is explicit, not silent. |
| `refutation` | object | The verdict of the **adversarial refutation** (F4.5). **Required for `critical`/`high`.** Shape: `{"verdict": "survived"\|"refuted"\|"inconclusive", "by": "<agent>", "argument": "<what was tried, and what happened>"}` — `by` and `argument` are both required, because a verdict without reasoning is a rubber stamp. A `refuted` finding **may not ship as `critical`/`high`**: downgrade it or withdraw it. |
| `sweep_id` | string | For a finding born in the F3.5 autonomous sweep: which row of `sweep-matrix.md` produced it (e.g. `S4`). Traces the finding back to the pattern that caught it. |
| `severity_reference` | string \| null | Embasamento da severidade atribuída: norma oficial (ISO/IEC, NIST), CVE, CWE, OWASP, ou regra de negócio identificada no projeto. Ausente/`null` = sem lastro identificado; o relatório exibe "não identificado — severidade a confirmar". Quando presente e não-`null`, deve ser string não-vazia — nunca fabricar uma referência. |
| `finding_type` | string | `risk` (default quando ausente) \| `informational` \| `positive`. O que o achado **é**, ortogonal a quão grave ele é. `positive` = boa prática já implementada, registrada para manter e replicar. Existe porque a classificação vazava como prefixo em prosa no `impact` ("Nenhum — …", "Positivo — …") e era lida como uma taxonomia formal que não existia. **Nunca prefixar `impact` com pseudo-classificação** — use este campo. |
| `residual_severity` | string | Severidade que resta **depois** de uma premissa de arquitetura declarada no gate F2 (tipicamente `server_side_authz=true`: a autorização é realmente imposta no backend, logo um controle client-side é cosmético). Só o **veredito GO/NO-GO** e o bucket de recomendação consomem este campo. Ver "Mitigação por premissa" abaixo. |
| `mitigated_by_assumption` | string | A premissa que justifica o `residual_severity`, nomeando explicitamente que é **declarada e não verificada**. Obrigatório quando `residual_severity` ≠ `severity`. |
| `attack_path` | list \| null | Cadeia `source → sink` em passos, cada item `{step, from, to, evidence}`. Produzido pelo `wbqa-surface-mapper`. Quando presente, deve ser lista. |
| `exploitability` | string \| null | `proven` \| `likely` \| `theoretical`. `likely`/`theoretical` nascem no `wbqa-surface-mapper` (análise). `proven` **só** com prova de execução do `wbqa-exploit-runner` no `exec_log.jsonl` — sem ela, é rejeitado (proveniência). |
| `poc_evidence` | string \| null | Saída redigida do PoC que provou o achado. Presente só quando `exploitability: proven`. Passa por `redact_secrets.py` antes de entrar. |
| `cvss_vector` | string \| null | Vetor CVSS do achado (ex. `CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H`). Opcional; quando presente, string não-vazia. Complementa a faixa de severidade — não a substitui. |
| `cvss_score` | number \| null | Score CVSS 0.0–10.0. Opcional; quando presente, número na faixa (bool rejeitado). Alimenta a exibição do relatório ao lado da severidade. |
| `dependency` | object \| null | Metadados da dependência quando o achado vem da F3.8 (`source: wbqa-dependency-audit`). Campos: `ecosystem` (string), `name` (string), `installed_version` (string), `direct` (bool), `provenance_tier` (`t1-native`\|`t2-osv-api`\|`t3-offline-snapshot`), `fixed_version`/`latest_version` (string\|null). Opcional; ausência não muda nada. |
| `logic` | object | Bloco da F3.9 (validação de regras e lógica): `axis` (`L1`..`L8`), `kind` (`rule_violation`/`internal_inconsistency`/`logic_gap`), `rule_ref` (obrigatório em `rule_violation`), `oracle_provenance` (`config`/`doc`/`test`/`code`/`none`; `rule_violation` exige `config` ou `doc`, `logic_gap` exige `none`), `signals` (opcional: `coverage_uncovered`, `mutation_survivor`, `hotspot`, `test_census`, `prior_finding`, `critical_path`). `write_findings.py` recusa `rule_ref` ausente do `rules_catalog.json` ou com proveniência divergente. |

## Validation rules

- All required fields present and non-empty (`null`/`""` is a violation).
- `severity` belongs to the allowed set.
- `evidence` not empty/null.
- `id` unique — duplicates are violations.
- `line` (optional, L3): absent or `null` means the line is unknown; a present
  `line` must be a positive integer (`0`, negatives, floats, strings, booleans
  are violations). A finding with no known line must still locate itself via the
  mandatory `evidence` snippet — do **not** invent `line: 1` as a placeholder.
- `verification_status` is **required** and must be in the allowed set.
- A `critical`/`high` finding must carry a non-empty `verification_method` — a
  documented verification *attempt*. A high-severity finding with no attempt is
  rejected (never published as a bare hypothesis).
- A finding whose `verification_status` is `not_reproduced` or `unverified` must
  carry a non-empty `why_not_fully_verified`.
- `confidence`, when present, must be `high`/`medium`/`low`.
- `severity_reference`, when present and not `null`, must be a non-empty string. Absent/`null` is valid — the report renders a fallback text. An empty string `""` is rejected (meaningless, indistinguishable from absent).
- `replication_steps` is **required** for `category: security` findings with `severity` `critical`/`high`.
- `finding_type`, when present, must be `risk`/`informational`/`positive`. Absent = `risk`.
- `residual_severity`, when present, must be a valid severity and **never more
  severe than `severity`** — mitigation lowers risk, it never raises it.
  `residual_severity` ≠ `severity` requires a non-empty
  `mitigated_by_assumption`. A `mitigated_by_assumption` with no
  `residual_severity` is rejected (a claim with no effect).
- `cvss_vector`, when present, must be a non-empty string. Absent/`null` is valid.
- `cvss_score`, when present, must be a number in `[0.0, 10.0]`; `bool` is rejected
  even though `True == 1` in Python.
- `dependency`, when present, must be an object. The required subfields (`ecosystem`,
  `name`, `installed_version`) must be non-empty strings. `direct` must be a bool.
  `provenance_tier` must be one of `t1-native`, `t2-osv-api`, `t3-offline-snapshot`.
  Absent or `null` is valid.

## Mitigação por premissa (`residual_severity`)

Avaliar um repositório front-only produz achados verdadeiros como fato de código
e irrelevantes como risco: um guard de rota é sempre manipulável no cliente, e
isso só importa se o backend não impuser a autorização. Quando o time declara no
gate F2 que impõe (`server_side_authz=true`), o achado pode carregar uma
`residual_severity` menor.

Três invariantes impedem que isso vire um **mute-switch**:

1. **`severity` nunca é reescrita.** Ela continua sendo o que a evidência prova
   e mantém seu lugar na distribuição por severidade do relatório. Só o veredito
   GO/NO-GO e o bucket de recomendação leem `residual_severity`.
2. **`residual_severity` só pode ser menos severa.** Mitigação abaixa risco;
   nunca aumenta.
3. **Rebaixar exige nomear a premissa.** `mitigated_by_assumption` deixa a
   auto-declaração — não verificável a partir de um repo sem backend — visível e
   auditável no relatório, em vez de decidir o veredito silenciosamente.

`server_side_authz=unknown` (ou não declarado) mitiga **nada**: sem a declaração
explícita em F2, `residual_severity` não é permitida.
- Domain guidance (not mechanically enforced): a CVE inferred from
  `package.json` alone is at most `partially_verified` until `npm audit`
  confirms it; an XSS finding should validate source→sink and the absence of a
  sanitizer; "0 tests" should attempt real test discovery before being reported.
  A critical/high finding left `unverified` is a **confidence risk**, not a
  strong final recommendation.

## Example

```json
{
  "id": "WBQA-001",
  "severity": "high",
  "category": "security",
  "file": "src/auth/login.py",
  "evidence": "line 42: query = \"SELECT * FROM users WHERE name='\" + name + \"'\"",
  "impact": "SQL injection on the login path",
  "root_cause_hypothesis": "string concatenation instead of parameterized query",
  "recommendation": "use parameterized queries / an ORM binding",
  "false_positive_risk": "low",
  "status": "open",
  "source": "bandit",
  "verification_status": "confirmed",
  "verification_method": "reproduzido localmente com payload de teste",
  "confidence": "high"
}
```

Findings carry a `false_positive_risk` **and** a `verification_status`: the
assessment is assisted (non-exhaustive), but each finding must still pass a
detect → investigate → reproduce → classify cycle before it is reported. A
critical/high finding may not ship without a documented verification attempt.

## The proof rule for `confirmed`

`verification_status: confirmed` is a claim about reality, so it costs evidence —
never the assessor's own say-so. It is accepted only with **at least one** of:

- **`commands_run`** — a command ran and its output backs the claim;
- **a located literal** — a real `line` (an int; never the fabricated `line: 1`)
  plus the `evidence` snippet found there. This is what proves a statically-read
  finding, like a hardcoded secret;
- **`refutation.verdict == "survived"`** — it withstood an adversarial attempt to
  destroy it (F4.5).

With none of the three, the honest status is `partially_verified`.
`validate_report_schema.py` enforces this: a self-declared `confirmed` fails the
gate and `write_findings.py` writes nothing.

The self-check for both rules lives in `tests/test_verification_contract.py`
(`python3 tests/test_verification_contract.py`, no framework needed).

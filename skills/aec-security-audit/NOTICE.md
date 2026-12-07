# NOTICE

`aec-security-audit` é derivada de [cloudflare/security-audit-skill](https://github.com/cloudflare/security-audit-skill)
(licença MIT, ver `LICENSE`), no commit `c1c8a8c1471069fb0e188eeaff69b8e8db6564a8`.

Alterações em relação ao original:

- Skill renomeada de `security-audit` para `aec-security-audit`, para não colidir com a skill original instalada na mesma máquina.
- `validate-findings.cjs` e `validate-coverage-ledger.cjs`: `readFileWithinLimit` deixa de rejeitar todo input quando `O_NOFOLLOW`/`O_NONBLOCK` não existem (Windows). Nesse caso a entrada é checada com `lstat` (recusa symlink e não-arquivo) antes do `open`. Há uma janela TOCTOU pequena que o original fechava; não use em diretório com escritores não confiáveis.
- `SKILL.md`: uma chamada explícita do `white-box-qa` (F4) conta como pedido de auditoria completa.

Os testes `*.test.cjs` ficam em `tests/aec-security-audit/` (fora de `skills/`, para não serem instalados em cada máquina); rode `node --test tests/aec-security-audit`. Os que dependem de symlink/FIFO continuam pulados no Windows (o `node --test` original já os pulava).

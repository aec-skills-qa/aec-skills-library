# aec-skills-library

Skills, agents e hooks para Claude Code, Codex e Antigravity, distribuídos pelo CLI
[`aec-skills`](https://github.com/Andersonfdc/aec-skills).

## Instalar

```bash
npx github:Andersonfdc/aec-skills
```

Não precisa de token: o CLI clona esta biblioteca, que é pública. Para atualizar o que já
está instalado:

```bash
npx github:Andersonfdc/aec-skills update
```

## Estrutura

```
skills/<nome>/SKILL.md      frontmatter: name (= nome da pasta), description
agents/<nome>.md            frontmatter: name, description, tools, model
commands/<nome>.md
hooks/<nome>/hook.json      fragmento injetado no settings.json do Claude Code
```

## `white-box-qa`

Avaliação assistida de qualidade interna de um repositório local: inventário, plano
aprovado por um humano, execução de testes/linters/SAST, diagnóstico, refutação dos
achados graves e relatório com evidências (Markdown, SARIF e PDFs).

Pré-requisitos na máquina de quem roda: **Python 3** no PATH; **Node** no PATH para a
fase F4.1 (sem Node, use `--no-cloudflare`); rede na primeira execução, para a fase F6
instalar `reportlab` e `pypdf` num diretório isolado.

## Licenças de terceiros

`skills/aec-security-audit/` deriva de
[cloudflare/security-audit-skill](https://github.com/cloudflare/security-audit-skill),
sob licença MIT; ver `skills/aec-security-audit/LICENSE` e `NOTICE.md`.

Este repositório é gerado a partir de um repositório de trabalho: não abra PR aqui.

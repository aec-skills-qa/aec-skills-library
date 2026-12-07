# white-box-qa — invariantes da avaliação

- Responda **sempre em português** — relatório, achados, perguntas do gate, mensagens.
- A avaliação é um **fluxo com scripts, não revisão livre**. A **primeira ação** é criar `evidence/<ts>/` (F0, `init_evidence_dir.py`). Sem `evidence/`, sem plano gated (F2) e sem as fases F0–F6, **não é** uma avaliação white-box-qa.
- Se o shell não executa os scripts do fluxo, **pare e diga** — nunca substitua o fluxo por uma leitura de código ad-hoc.
- Achado `critical`/`high` **não sai sem passar pelo refutador** (F4.5) e sem `verification_status` provado. Auto-declaração é rejeitada pelo `validate_report_schema.py`.

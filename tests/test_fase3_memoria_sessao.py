"""Fase 3.2 — memória unificada com orçamento, sessão consistente e reflexão honesta."""
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest

import core.memory as mem
from core.cerebro import memoria_prompt as MP
from core import reflexao_pos_tarefa as R
from main import Cerebro


@pytest.fixture
def ambiente():
    with patch("main.esta_online", return_value=True), patch("main.resumo_ambiente_leve", return_value={"resumo": ""}):
        yield


# ---------- memória unificada ----------


def test_bloco_de_memoria_respeita_orcamento_fixo():
    fatos = [f"fato numero {i}: " + ("x" * 60) for i in range(40)]
    memorias = [f"(nota) memoria {i} " + ("y" * 90) for i in range(40)]
    with patch.object(mem, "coletar_memoria_para_prompt", return_value=(fatos, memorias, ["[2026-01-01] resumo " + "z" * 100])):
        texto, _ = MP.montar_bloco_memoria("qualquer", orcamento=1000)
    assert 0 < len(texto) <= 1000
    assert "[FATOS DO USUÁRIO]" in texto


def test_itens_repetidos_entre_fontes_aparecem_uma_vez():
    igual = "Gabriel gosta de café forte"
    with patch.object(mem, "coletar_memoria_para_prompt", return_value=([igual], [f"(pref) {igual}", "(nota) outra coisa totalmente diferente"], [])), \
         patch("core.memoria_grafo.consultar_contexto_grafo", return_value=("Gabriel gosta de cafe forte", [{"nome": "x"}])):
        texto, nos = MP.montar_bloco_memoria("café")
    assert texto.lower().count("café forte") + texto.lower().count("cafe forte") == 1
    assert "outra coisa totalmente diferente" in texto
    assert nos == [{"nome": "x"}]


def test_fonte_que_falha_nao_derruba_as_outras():
    with patch.object(mem, "coletar_memoria_para_prompt", side_effect=RuntimeError("banco fora")), \
         patch("core.memoria_grafo.consultar_contexto_grafo", return_value=("Jarvis usa Python", [])):
        texto, _ = MP.montar_bloco_memoria("jarvis")
    assert "Jarvis usa Python" in texto


def test_main_prompt_aceita_memoria_pronta():
    import main

    p = main.prompt("x", memoria="\n[FATOS DO USUÁRIO]\nmora em Recife\n")
    assert "mora em Recife" in p


# ---------- sessão unificada ----------


def _cliente_que_captura(registro):
    def _create(**kw):
        registro.append(kw)
        return NS(choices=[NS(message=NS(content="Certo, retomando.", tool_calls=None))])

    return NS(chat=NS(completions=NS(create=_create)))


def test_aviso_de_interrupcao_chega_ao_modelo_mesmo_com_cache_de_sessao(ambiente):
    cb = Cerebro()
    cb.cache_sessao.adicionar("user", "me explica o que é um grafo")
    cb.cache_sessao.adicionar("assistant", "Um grafo é um conjunto de nós e arestas, senhor.")
    cb.registrar_aviso_sessao('[Interrompido pelo usuário após dizer: "Um grafo é um conj"]')
    registro = []
    with patch.object(cb, "_escolher_fila", return_value=[("NVIDIA", "fake")]), \
         patch.object(cb, "cliente", return_value=_cliente_que_captura(registro)):
        cb.responder("continua", lambda *_: "")
    conteudos = [str(m.get("content")) for m in registro[0]["messages"]]
    assert any("[Interrompido pelo usuário" in c for c in conteudos)
    assert any("[Interrompido pelo usuário" in m["content"] for m in cb.historico)  # espelho consistente


def test_aviso_sem_cache_tambem_chega_via_historico(ambiente):
    cb = Cerebro()
    cb.registrar_aviso_sessao("[Turno anterior interrompido pelo usuário enquanto processava: \"abre o chrome\"]")
    # o aviso entra no cache; a leitura única devolve exatamente uma vez
    avisos = [m for m in cb.historico_para_prompt() if "interrompido" in m["content"]]
    assert len(avisos) == 1


def test_confirmacao_curta_ignora_aviso_de_interrupcao_no_fim():
    cb = Cerebro()
    cb.cache_sessao.adicionar("user", "manda oi pra Ana no whatsapp")
    cb.cache_sessao.adicionar("assistant", "Confirma o envio de 'oi' para Ana no WhatsApp? (sim/não)")
    cb.registrar_aviso_sessao('[Interrompido pelo usuário após dizer: "Confirma o"]')
    assert "Ana" in cb._pedido_herdado_da_confirmacao("sim")


# ---------- reflexão pós-tarefa ----------


def _grava(monkeypatch):
    gravadas = []
    monkeypatch.setattr(mem, "salvar_memoria", lambda t, categoria="": gravadas.append((categoria, t)))
    return gravadas


def test_cancelado_nunca_vira_licao(monkeypatch):
    g = _grava(monkeypatch)
    assert R.registrar_licao_se_relevante("abre o app", 9, ok=True, origem="Cancelado") is False
    assert g == []


def test_sem_tool_e_sempre_falha_mesmo_com_ok_true(monkeypatch):
    g = _grava(monkeypatch)
    assert R.registrar_licao_se_relevante("fecha o discord", 0, ok=True, origem="Sem tool") is True
    assert "falhou" in g[0][1] and "Sem tool" in g[0][1]


def test_sucesso_curto_nao_grava_e_longo_grava(monkeypatch):
    g = _grava(monkeypatch)
    assert R.registrar_licao_se_relevante("oi", 1, ok=True, origem="NVIDIA") is False
    assert R.registrar_licao_se_relevante("organiza downloads", 4, ok=True, origem="NVIDIA") is True
    assert "4 passos" in g[0][1]

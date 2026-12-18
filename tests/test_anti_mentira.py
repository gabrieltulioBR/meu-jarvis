"""Fase 1.4 — trava anti-mentira do Cerebro.responder.

Regras cobertas:
- Inspeção AUTOMÁTICA da tela (feita pelo próprio Jarvis antes do modelo) não conta como a ação
  pedida: o modelo ainda precisa chamar a ferramenta de verdade.
- "sim" depois de um pedido de confirmação herda a intenção anterior (ferramentas certas +
  trava anti-mentira ligada), em vez de virar conversa casual com 4 tools leves.
- A trava tenta no máximo 2 provedores; depois responde honesto (não gasta a fila inteira).
- Pedido de conversa com verbo ambíguo ("me manda uma piada") não força ferramenta.
"""
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest

from main import Cerebro


def _cliente_so_texto(texto, registro):
    def _create(**kw):
        registro.append(kw)
        return NS(choices=[NS(message=NS(content=texto, tool_calls=None))])

    return NS(chat=NS(completions=NS(create=_create)))


@pytest.fixture
def ambiente():
    with patch("main.esta_online", return_value=True), \
         patch("main.resumo_ambiente_leve", return_value={"resumo": ""}):
        yield


def _nomes_tools(chamada):
    return {t["function"]["name"] for t in (chamada.get("tools") or [])}


def test_inspecao_automatica_da_tela_nao_desarma_a_trava(ambiente):
    cb = Cerebro()
    registro = []
    executadas = []

    def _exec(nome, args):
        executadas.append(nome)
        return {"ok": True, "resumo": "Janela ativa: Discord. Elementos: [1] Fechar"}

    with patch.object(cb, "_escolher_fila", return_value=[("NVIDIA", "fake")]), \
         patch.object(cb, "cliente", return_value=_cliente_so_texto("Fechado, senhor.", registro)):
        resp, origem = cb.responder("fecha isso na tela", _exec)

    assert executadas == ["inspecionar_janela_ativa"]  # só a inspeção automática rodou
    assert "Fechado" not in resp
    assert origem == "Sem tool"
    assert [c.get("tool_choice") for c in registro] == ["auto", "required"]


def test_sim_depois_de_pedido_de_confirmacao_herda_ferramentas_e_trava(ambiente):
    cb = Cerebro()
    cb.cache_sessao.adicionar("user", "manda oi pra Ana no whatsapp")
    cb.cache_sessao.adicionar("assistant", "Confirma o envio de 'oi' para Ana no WhatsApp? (sim/não)")
    registro = []

    def _exec(nome, args):
        raise AssertionError("nenhuma ferramenta deveria rodar")

    with patch.object(cb, "_escolher_fila", return_value=[("NVIDIA", "fake")]), \
         patch.object(cb, "cliente", return_value=_cliente_so_texto("Enviado!", registro)):
        resp, origem = cb.responder("sim", _exec)

    assert "enviar_whatsapp" in _nomes_tools(registro[0])
    assert [c.get("tool_choice") for c in registro] == ["auto", "required"]
    assert resp != "Enviado!"
    assert origem == "Sem tool"


def test_sim_sem_pergunta_anterior_continua_conversa(ambiente):
    cb = Cerebro()
    cb.cache_sessao.adicionar("user", "você gosta de música?")
    cb.cache_sessao.adicionar("assistant", "Gosto muito, senhor. Quer uma recomendação?")
    registro = []
    with patch.object(cb, "_escolher_fila", return_value=[("NVIDIA", "fake")]), \
         patch.object(cb, "cliente", return_value=_cliente_so_texto("Ouça Clube da Esquina.", registro)):
        resp, _ = cb.responder("sim", lambda *_: None)
    assert resp == "Ouça Clube da Esquina."
    assert [c.get("tool_choice") for c in registro] == ["auto"]


def test_trava_tenta_no_maximo_dois_provedores(ambiente):
    cb = Cerebro()
    registros = {n: [] for n in ("NVIDIA", "Groq", "Cerebras", "Gemini")}
    clientes = {n: _cliente_so_texto("Fechando o Discord... Done.", registros[n]) for n in registros}

    with patch.object(cb, "_escolher_fila", return_value=[(n, "fake") for n in registros]), \
         patch.object(cb, "cliente", side_effect=lambda n: clientes[n]):
        resp, origem = cb.responder("Fechar discord", lambda *_: pytest.fail("sem tool"))

    assert len(registros["NVIDIA"]) == 2 and len(registros["Groq"]) == 2
    assert registros["Cerebras"] == [] and registros["Gemini"] == []
    assert "Não consegui acionar a ferramenta" in resp
    assert origem == "Sem tool"


def test_pergunta_de_esclarecimento_sem_tool_e_aceita_apos_tentativa_forcada(ambiente):
    cb = Cerebro()
    registro = []
    with patch.object(cb, "_escolher_fila", return_value=[("NVIDIA", "fake"), ("Groq", "fake")]), \
         patch.object(cb, "cliente", return_value=_cliente_so_texto("Para qual contato devo enviar, senhor?", registro)):
        resp, origem = cb.responder("manda oi no whatsapp", lambda *_: pytest.fail("sem tool"))
    assert resp == "Para qual contato devo enviar, senhor?"
    assert origem == "NVIDIA"
    assert [c.get("tool_choice") for c in registro] == ["auto", "required"]


@pytest.mark.parametrize("texto", ["me manda uma piada", "me envia uma ideia de nome de cachorro"])
def test_verbo_ambiguo_em_conversa_nao_forca_ferramenta(ambiente, texto):
    cb = Cerebro()
    registro = []
    with patch.object(cb, "_escolher_fila", return_value=[("NVIDIA", "fake")]), \
         patch.object(cb, "cliente", return_value=_cliente_so_texto("Lá vai: ...", registro)):
        resp, origem = cb.responder(texto, lambda *_: None)
    assert resp == "Lá vai: ..."
    assert origem == "NVIDIA"
    assert [c.get("tool_choice") for c in registro] == ["auto"]


@pytest.mark.parametrize(
    "texto",
    ["manda oi pra Ana", "envia o arquivo relatorio.pdf", "mande uma mensagem no zap", "fecha o discord", "apague a pasta temp"],
)
def test_pedidos_reais_de_acao_continuam_detectados(texto):
    from main import eh_pedido_acao_pc

    assert eh_pedido_acao_pc(texto)

"""WhatsApp: busca acima dos filtros, filtro 'Tudo', janela do Jarvis escondida; aprovação sem popup nativo."""
from unittest.mock import Mock

import pytest

from core.tools import desktop


def test_busca_em_filtro_detecta_pesquisar_nas_nao_lidas():
    assert desktop._busca_em_filtro({"nome": "Pesquisar nas conversas não lidas"})
    assert desktop._busca_em_filtro({"nome": "Pesquisar nas favoritas"})
    assert not desktop._busca_em_filtro({"nome": "Pesquisar ou começar uma nova conversa"})
    assert not desktop._busca_em_filtro(None)


def test_filtros_da_sidebar_ignoram_painel_direito():
    ret = (0, 0, 1920, 1080)
    els = [
        {"nome": "Tudo", "x": 120, "y": 160},
        {"nome": "Não lidas", "x": 220, "y": 160},
        {"nome": "Tudo", "x": 1500, "y": 160},
    ]
    assert [e["x"] for e in desktop._filtros_sidebar_whatsapp(els, ret)] == [120, 220]


def test_jarvis_oculto_reexibe_no_finally():
    ocultar, exibir = Mock(return_value=False), Mock()
    desktop.registrar_ocultador_janela_jarvis(ocultar, exibir)
    try:
        with pytest.raises(RuntimeError):
            with desktop._jarvis_oculto():
                with desktop._jarvis_oculto():  # aninhado: só oculta/exibe uma vez
                    raise RuntimeError("falha no meio")
        assert ocultar.call_count == 1 and exibir.call_count == 1
    finally:
        desktop.registrar_ocultador_janela_jarvis(None, None)


def test_modo_tudo_executa_direto_sem_janela_nem_popup():
    import main

    api = main.JarvisAPI()
    api.definir_modo_aprovacao("tudo")
    api._window = Mock()
    api._studio_window = None
    assert api._solicitar_aprovacao_chat("enviar_whatsapp", {"contato": "Ana", "mensagem": "oi"}) is True
    api._window.create_confirmation_dialog.assert_not_called()


def test_sem_chat_nao_abre_dialogo_nativo(monkeypatch):
    import main

    api = main.JarvisAPI()
    api.definir_modo_aprovacao("sensiveis")
    api._window = Mock()
    api._studio_window = None
    monkeypatch.setattr(api, "abrir_studio", lambda *a, **k: {"ok": False})
    assert api._solicitar_aprovacao_chat("enviar_whatsapp", {"contato": "Ana", "mensagem": "oi"}) is False
    api._window.create_confirmation_dialog.assert_not_called()

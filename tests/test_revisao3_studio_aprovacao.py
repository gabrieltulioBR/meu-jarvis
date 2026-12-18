"""Revisão 3 (ultrareview) — card de aprovação com Studio minimizado/novo e flag de minimizado."""
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]


def _api_com_studio(minimizado):
    import main

    api = main.JarvisAPI()
    api.definir_modo_aprovacao("sensiveis")
    api._window = MagicMock()
    api._studio_window = MagicMock()
    api._studio_minimizado = minimizado
    return api


def _recusa_rapido(api):
    """Simula o usuário clicando em Recusar assim que o card é enviado."""
    def js(fn, req_id, *a):
        api.responder_aprovacao(req_id, "uma_vez")
    api._js_studio_aguardando = js


def test_studio_minimizado_e_restaurado_antes_de_mostrar_o_card():
    api = _api_com_studio(minimizado=True)
    chamadas = []
    api.abrir_studio = lambda secao="chats", novo_chat=False: chamadas.append(secao) or {"ok": True}
    _recusa_rapido(api)
    ok = api._solicitar_aprovacao_chat("enviar_whatsapp", {"contato": "Ana", "mensagem": "oi"}, timeout_s=3)
    assert chamadas == ["chats"]
    assert ok is True


def test_studio_visivel_nao_e_reaberto():
    api = _api_com_studio(minimizado=False)
    api.abrir_studio = MagicMock()
    _recusa_rapido(api)
    assert api._solicitar_aprovacao_chat("enviar_whatsapp", {"contato": "Ana", "mensagem": "oi"}, timeout_s=3)
    api.abrir_studio.assert_not_called()


def test_janela_nova_do_studio_zera_a_flag_de_minimizado():
    import main

    api = main.JarvisAPI()
    api._studio_minimizado = True  # sobra de um Studio fechado enquanto minimizado
    win = MagicMock()
    with patch.object(main.webview, "create_window", return_value=win):
        main.criar_janela_studio(api, oculta=True)
    assert api._studio_minimizado is False and api._studio_window is win


def test_fechar_studio_minimizado_zera_a_flag():
    import main

    api = main.JarvisAPI()
    win = MagicMock()
    fechar = []
    win.events.closing.__iadd__ = lambda self, f: (fechar.append(f), self)[1]
    api._entrar_modo_flutuante = MagicMock()
    with patch.object(main.webview, "create_window", return_value=win):
        main.criar_janela_studio(api, oculta=True)
    api._studio_minimizado = True
    assert fechar, "handler de fechamento não registrado"
    fechar[0]()
    assert api._studio_window is None and api._studio_minimizado is False


def test_js_do_studio_preserva_cartao_de_aprovacao_pendente_ao_renderizar():
    js = (ROOT / "ui" / "studio.js").read_text("utf-8")
    corpo = js.split("function renderMensagensAtivas", 1)[1].split("function setFeedback", 1)[0]
    assert ".approval-card .card-actions" in corpo
    assert corpo.index(".approval-card") < corpo.index('innerHTML = ""')  # guarda ANTES de limpar

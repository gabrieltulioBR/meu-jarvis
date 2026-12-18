"""Reprodução dos riscos de envio para a pessoa errada no WhatsApp (Fase 1.1).

Janela simulada 1200x900: sidebar à esquerda (x < 460), cabeçalho da conversa aberta
no painel direito (x >= 460, y <= 162), compositor embaixo à direita.
"""
from unittest.mock import MagicMock, patch

import pytest

import core.tools.desktop as desk

RET = [0, 0, 1200, 900]


def _insp(cabecalho, lista_lateral=()):
    elementos = [{"tipo": "TextControl", "nome": cabecalho, "x": 700, "y": 60}]
    for i, nome in enumerate(lista_lateral):
        # No WhatsApp Desktop (WebView2) o nome de cada conversa da lista vem como TextControl.
        elementos.append({"tipo": "TextControl", "nome": nome, "x": 200, "y": 250 + 70 * i})
    elementos.append({"tipo": "EditControl", "nome": "Digite uma mensagem", "x": 800, "y": 860})
    return {"hwnd": 0, "retangulo": RET, "elementos": elementos}


# --- _confirmar_cabecalho_conversa -------------------------------------------------------------

def test_cabecalho_nao_confirma_contato_que_so_aparece_na_lista_lateral():
    insp = _insp("Maria Silva", lista_lateral=["João Pedro"])
    assert desk._confirmar_cabecalho_conversa(insp, "João Pedro") is False


def test_cabecalho_exige_nome_exato_nao_substring():
    # "Ana" é substring de "Mariana": similaridade_contato dá 1.0, mas é outra pessoa.
    assert desk._confirmar_cabecalho_conversa(_insp("Mariana"), "Ana") is False


def test_cabecalho_confirma_nome_exato_no_painel_direito_ignorando_acento_e_caixa():
    assert desk._confirmar_cabecalho_conversa(_insp("João  Pedro"), "joao pedro") is True


def test_cabecalho_sem_retangulo_nao_confirma():
    insp = _insp("João Pedro")
    insp["retangulo"] = None
    assert desk._confirmar_cabecalho_conversa(insp, "João Pedro") is False


# --- fluxo completo enviar_whatsapp_inteligente ------------------------------------------------

@pytest.fixture
def ambiente(monkeypatch):
    """Isola GUI real: pyautogui/pyperclip falsos, sem overlay, sem CRM, sem foco real."""
    gui = MagicMock()
    clip = MagicMock()
    clip.paste.return_value = "texto que o usuário tinha copiado"
    monkeypatch.setitem(__import__("sys").modules, "pyautogui", gui)
    monkeypatch.setitem(__import__("sys").modules, "pyperclip", clip)
    monkeypatch.setattr(desk, "controle_visual", lambda **_: MagicMock(__enter__=lambda s: s, __exit__=lambda *a: False))
    monkeypatch.setattr(desk, "_focar_ou_abrir_whatsapp", lambda: 0)
    monkeypatch.setattr(desk, "mover_mouse_real", lambda *a, **k: None)
    monkeypatch.setattr(desk, "time", MagicMock(monotonic=__import__("time").monotonic, sleep=lambda *_: None))
    with patch("core.life_suite.gerenciar_contatos_crm", return_value={}):
        yield gui, clip


def test_nao_envia_para_conversa_aberta_de_outra_pessoa_quando_alvo_esta_na_sidebar(ambiente, monkeypatch):
    gui, _clip = ambiente
    insp = _insp("Maria Silva", lista_lateral=["João Pedro"])
    monkeypatch.setattr(desk, "inspecionar_janela_ativa", lambda **_: insp)
    enviar = MagicMock(return_value=(True, ""))
    monkeypatch.setattr(desk, "_focar_compositor_e_enviar", enviar)
    # O card "João Pedro" é exato na sidebar: o fluxo pode clicar nele, mas o cabeçalho
    # continua "Maria Silva" -> não pode enviar.
    res = desk.enviar_whatsapp_inteligente("João Pedro", "oi")
    enviar.assert_not_called()
    assert "não" in res.lower() and "enviad" in res.lower()


def test_aborta_sem_digitar_quando_foco_da_busca_nao_e_confirmado(ambiente, monkeypatch):
    gui, clip = ambiente
    insp = _insp("Maria Silva", lista_lateral=["Outra Pessoa"])
    monkeypatch.setattr(desk, "inspecionar_janela_ativa", lambda **_: insp)
    monkeypatch.setattr(desk, "_busca_whatsapp_focada", lambda *_a, **_k: False)
    enviar = MagicMock(return_value=(True, ""))
    monkeypatch.setattr(desk, "_focar_compositor_e_enviar", enviar)
    res = desk.enviar_whatsapp_inteligente("João Pedro", "oi")
    enviar.assert_not_called()
    assert "busca" in res.lower() and "nenhuma mensagem foi enviada" in res.lower()
    # Nunca apaga o rascunho da conversa aberta nem cola o nome do contato no compositor.
    teclas = [c.args for c in gui.hotkey.call_args_list]
    assert ("ctrl", "a") not in teclas and ("ctrl", "v") not in teclas
    assert all(c.args != ("João Pedro",) for c in clip.copy.call_args_list)


def test_envio_confirmado_e_area_de_transferencia_restaurada(ambiente, monkeypatch):
    _gui, clip = ambiente
    monkeypatch.setattr(desk, "inspecionar_janela_ativa", lambda **_: _insp("João Pedro"))

    def _enviar_fake(campo, texto, **_):
        clip.copy(texto)  # o envio real usa a área de transferência para colar
        return True, ""

    monkeypatch.setattr(desk, "_focar_compositor_e_enviar", _enviar_fake)
    res = desk.enviar_whatsapp_inteligente("João Pedro", "oi")
    assert res.startswith("Mensagem enviada para 'João Pedro'")
    assert clip.copy.call_args_list[-1].args == ("texto que o usuário tinha copiado",)

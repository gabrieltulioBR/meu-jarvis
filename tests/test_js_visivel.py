"""_js: eventos visuais só vão à janela visível; mensagens continuam nas duas; replay ao reaparecer."""
from unittest.mock import Mock

import main


def _api():
    api = main.JarvisAPI()
    api._window = Mock()
    api._studio_window = Mock()
    api._flutuante_visivel = False
    api._studio_minimizado = False
    return api


def test_evento_visual_so_na_janela_visivel():
    api = _api()
    api._js("nivelAudio", 0.5)
    assert api._studio_window.run_js.call_count == 1
    api._window.run_js.assert_not_called()


def test_mensagem_vai_para_as_duas():
    api = _api()
    api._js("mensagem", "oi")
    assert api._window.run_js.call_count == 1 and api._studio_window.run_js.call_count == 1


def test_studio_minimizado_manda_para_barra():
    api = _api()
    api._flutuante_visivel, api._studio_minimizado = True, True
    api._js("estado", "pensando")
    assert api._window.run_js.call_count == 1
    api._studio_window.run_js.assert_not_called()


def test_replay_do_ultimo_estado_ao_restaurar():
    api = _api()
    api._flutuante_visivel, api._studio_minimizado = True, True
    api._js("estado", "falando")
    api._js("estado", "idle")
    api._ao_restaurar_studio()
    scripts = [c.args[0] for c in api._studio_window.run_js.call_args_list]
    assert len(scripts) == 1 and '"idle"' in scripts[0]

"""fechar_app no Windows 11 (Fase 1.2): janelas simuladas, sem tocar em processos reais.

Cenário falso controlado por `Mundo`: janelas (como janelas_win.listar_janelas devolve),
processos vivos e o que cada janela faz ao receber WM_CLOSE.
"""
from types import SimpleNamespace

import pytest

import core.tools.desktop as desk
import core.tools.janelas_win as jw


class Mundo:
    def __init__(self, janelas, processos, ao_fechar=None):
        self.janelas = {j["hwnd"]: dict(j) for j in janelas}
        self.abertas = set(self.janelas)
        self.processos = dict(processos)  # pid -> nome
        self.ao_fechar = ao_fechar or {}  # hwnd -> ("fecha", [pids que morrem]) | ("pergunta_salvar",)
        self.wm_close = []
        self.terminados = []
        self.forcados = []
        self.relogio = 0.0

    # janelas_win falso
    def listar_janelas(self):
        return [self.janelas[h] for h in self.janelas if h in self.abertas]

    def enviar_wm_close(self, hwnd):
        self.wm_close.append(hwnd)
        acao = self.ao_fechar.get(hwnd, ("fecha", []))
        if acao[0] == "fecha":
            self.abertas.discard(hwnd)
            for pid in acao[1]:
                self.processos.pop(pid, None)
        return True

    def janela_aberta(self, hwnd):
        return hwnd in self.abertas

    # processos falsos
    def pids_por_nome(self, nomes):
        return [pid for pid, nome in self.processos.items() if nome.lower() in nomes]

    def pid_vivo(self, pid):
        return pid in self.processos

    def encerrar(self, pid):
        self.terminados.append(pid)
        self.processos.pop(pid, None)

    def forcar(self, pid):
        self.forcados.append(pid)
        self.processos.pop(pid, None)


@pytest.fixture
def mundo(monkeypatch):
    estado = {}

    def _instalar(m):
        monkeypatch.setattr(jw, "listar_janelas", m.listar_janelas)
        monkeypatch.setattr(jw, "enviar_wm_close", m.enviar_wm_close)
        monkeypatch.setattr(jw, "janela_aberta", m.janela_aberta)
        monkeypatch.setattr(desk, "_pids_por_nome", m.pids_por_nome)
        monkeypatch.setattr(desk, "_pid_vivo", m.pid_vivo)
        monkeypatch.setattr(desk, "_encerrar_pid", m.encerrar)
        monkeypatch.setattr(desk, "_forcar_encerramento_pid", m.forcar)

        def _mono():
            m.relogio += 0.25
            return m.relogio

        monkeypatch.setattr(desk, "time", SimpleNamespace(monotonic=_mono, sleep=lambda *_: None))
        estado["m"] = m
        return m

    return _instalar


def _quadro_uwp(hwnd, titulo, pid_real=0, processo_real=""):
    return {
        "hwnd": hwnd, "pid": 500, "processo": "ApplicationFrameHost.exe", "titulo": titulo,
        "classe": "ApplicationFrameWindow", "pid_real": pid_real, "processo_real": processo_real,
    }


def _janela(hwnd, pid, processo, titulo):
    return {"hwnd": hwnd, "pid": pid, "processo": processo, "titulo": titulo, "classe": "X",
            "pid_real": pid, "processo_real": processo}


def test_calculadora_win11_fecha_calculatorapp_via_wm_close_sem_matar_framehost(mundo):
    m = mundo(Mundo(
        janelas=[_quadro_uwp(10, "Calculadora", 600, "CalculatorApp.exe")],
        processos={500: "ApplicationFrameHost.exe", 600: "CalculatorApp.exe"},
        ao_fechar={10: ("fecha", [600])},
    ))
    res = desk.fechar_app("calculadora")
    assert res["ok"] is True, res
    assert m.wm_close == [10]
    assert 500 not in m.terminados + m.forcados  # nunca o ApplicationFrameHost
    assert 500 in m.processos


def test_uwp_suspenso_sem_processo_real_fecha_pelo_titulo(mundo):
    m = mundo(Mundo(
        janelas=[_quadro_uwp(11, "Calculadora")],
        processos={500: "ApplicationFrameHost.exe"},
    ))
    res = desk.fechar_app("a calculadora")
    assert res["ok"] is True, res
    assert m.wm_close == [11]
    assert m.terminados == [] and m.forcados == []


def test_nao_mata_app_que_pergunta_se_quer_salvar(mundo):
    m = mundo(Mundo(
        janelas=[_janela(20, 700, "notepad.exe", "*Sem título - Bloco de Notas")],
        processos={700: "notepad.exe"},
        ao_fechar={20: ("pergunta_salvar",)},
    ))
    res = desk.fechar_app("bloco de notas")
    assert res["ok"] is False
    assert "salvar" in res["resumo"].lower()
    assert m.terminados == [] and m.forcados == []
    assert 700 in m.processos


def test_forcar_encerra_mesmo_com_janela_pedindo_para_salvar(mundo, monkeypatch):
    m = mundo(Mundo(
        janelas=[_janela(20, 700, "notepad.exe", "*Sem título - Bloco de Notas")],
        processos={700: "notepad.exe"},
        ao_fechar={20: ("pergunta_salvar",)},
    ))
    # Ao matar o processo a janela some junto.
    original = m.encerrar

    def _encerrar(pid):
        original(pid)
        m.abertas.discard(20)

    monkeypatch.setattr(desk, "_encerrar_pid", _encerrar)
    res = desk.fechar_app("bloco de notas", forcar=True)
    assert res["ok"] is True, res
    assert 700 in m.terminados


def test_app_que_vai_para_a_bandeja_tem_processo_de_fundo_encerrado(mundo):
    m = mundo(Mundo(
        janelas=[_janela(30, 800, "Discord.exe", "Discord")],
        processos={800: "Discord.exe", 801: "Discord.exe"},
        ao_fechar={30: ("fecha", [])},  # janela some, processos continuam na bandeja
    ))
    res = desk.fechar_app("discord")
    assert res["ok"] is True, res
    assert sorted(m.terminados) == [800, 801]


def test_whatsapp_store_usa_whatsapp_root(mundo):
    m = mundo(Mundo(
        janelas=[_janela(40, 900, "WhatsApp.Root.exe", "WhatsApp")],
        processos={900: "WhatsApp.Root.exe"},
        ao_fechar={40: ("fecha", [900])},
    ))
    res = desk.fechar_app("meu WhatsApp")
    assert res["ok"] is True, res
    assert m.wm_close == [40]


def test_titulo_nao_fecha_janela_de_outro_app_que_nao_e_uwp(mundo):
    m = mundo(Mundo(
        janelas=[_janela(50, 1000, "firefox.exe", "Visual Studio Code - docs - Mozilla Firefox")],
        processos={1000: "firefox.exe"},
    ))
    res = desk.fechar_app("vscode")
    assert res["ok"] is False
    assert "não está em execução" in res["resumo"]
    assert m.wm_close == []


def test_nao_fecha_processo_essencial_do_windows(mundo):
    m = mundo(Mundo(janelas=[], processos={4: "explorer.exe"}))
    res = desk.fechar_app("explorer")
    assert res["ok"] is False
    assert "essencial" in res["resumo"]
    assert m.terminados == [] and m.forcados == []


def test_app_que_nao_esta_aberto(mundo):
    mundo(Mundo(janelas=[], processos={}))
    res = desk.fechar_app("spotify")
    assert res == {"ok": False, "resumo": "'spotify' não está em execução (nenhuma janela ou processo encontrado)."}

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


# --- Fase 1.3: abrir_app confirma janela, Get-StartApps em cache, focar_janela honesto -------------

def test_abrir_calculadora_so_confirma_quando_a_janela_aparece(mundo, monkeypatch):
    m = mundo(Mundo(janelas=[], processos={}))
    popen = []

    def _popen(cmd, **_):
        popen.append(cmd)
        # a janela UWP aparece um pouco depois do lançamento
        m.janelas[10] = _quadro_uwp(10, "Calculadora")
        m.abertas.add(10)

    monkeypatch.setattr(desk.subprocess, "Popen", _popen)
    res = desk.abrir_app("calculadora")
    assert res["ok"] is True, res
    assert "confirm" in res["resumo"]
    assert popen == [["calc.exe"]]


def test_abrir_app_sem_janela_nao_afirma_que_abriu(mundo, monkeypatch):
    mundo(Mundo(janelas=[], processos={}))
    monkeypatch.setattr(desk.subprocess, "Popen", lambda *a, **k: None)
    res = desk.abrir_app("calculadora")
    assert res["ok"] is False
    assert "nenhuma janela" in res["resumo"].lower()


def test_abrir_app_desconhecido_nao_instalado(mundo, monkeypatch):
    mundo(Mundo(janelas=[], processos={}))
    monkeypatch.setattr(desk, "_listar_startapps", lambda: [])
    monkeypatch.setattr(desk, "_procurar_atalho_windows", lambda _n: None)
    res = desk.abrir_app("programa inexistente xyz")
    # "programa " é removido por normalizar_alvo_app, como "meu"/"o"/"app".
    assert res == {"ok": False, "resumo": "Não encontrei 'inexistente xyz' instalado no Windows."}


def test_abrir_app_da_store_pelo_menu_iniciar_confirma_janela_nova(mundo, monkeypatch):
    m = mundo(Mundo(janelas=[_janela(1, 50, "firefox.exe", "Mozilla Firefox")], processos={}))
    monkeypatch.setattr(desk, "_listar_startapps", lambda: [{"nome": "Microsoft To Do", "app_id": "Microsoft.Todos_8wekyb3d8bbwe!App"}])
    chamadas = []

    def _popen(cmd, **_):
        chamadas.append(cmd)
        m.janelas[60] = _quadro_uwp(60, "Microsoft To Do")
        m.abertas.add(60)

    monkeypatch.setattr(desk.subprocess, "Popen", _popen)
    res = desk.abrir_app("microsoft to do")
    assert res["ok"] is True, res
    assert chamadas == [["explorer.exe", "shell:AppsFolder\\Microsoft.Todos_8wekyb3d8bbwe!App"]]


def test_get_startapps_roda_powershell_uma_vez_so(monkeypatch):
    desk._STARTAPPS_CACHE.update({"ts": 0.0, "itens": None})
    execucoes = []

    def _run(cmd, **_):
        execucoes.append(cmd)
        return SimpleNamespace(stdout='[{"Name":"Spotify","AppID":"Spotify.exe"}]', returncode=0)

    monkeypatch.setattr(desk.subprocess, "run", _run)
    assert desk._listar_startapps()[0]["nome"] == "Spotify"
    assert desk._listar_startapps()[0]["nome"] == "Spotify"
    assert len(execucoes) == 1
    desk._STARTAPPS_CACHE.update({"ts": 0.0, "itens": None})


def test_focar_janela_nao_mente_quando_windows_recusa_o_foco(monkeypatch):
    monkeypatch.setattr(desk, "localizar_janela_app", lambda _t: {"hwnd": 77, "titulo": "Spotify"})
    monkeypatch.setattr(desk, "_ativar_hwnd", lambda _h: False)
    monkeypatch.setattr(desk, "controle_visual", lambda **_: __import__("contextlib").nullcontext())
    res = desk.focar_janela("spotify")
    assert res["ok"] is False
    assert "Spotify" in res["resumo"]


def test_focar_janela_ok_quando_janela_vem_para_frente(monkeypatch):
    monkeypatch.setattr(desk, "localizar_janela_app", lambda _t: {"hwnd": 77, "titulo": "Spotify"})
    monkeypatch.setattr(desk, "_ativar_hwnd", lambda _h: True)
    monkeypatch.setattr(desk, "controle_visual", lambda **_: __import__("contextlib").nullcontext())
    assert desk.focar_janela("spotify") == {"ok": True, "resumo": "Janela 'Spotify' focada."}


def test_controlar_midia_acao_desconhecida_e_falha():
    from core.tools import executar_ferramenta_estruturada

    res = executar_ferramenta_estruturada("controlar_midia", {"acao": "dançar"})
    assert res["ok"] is False
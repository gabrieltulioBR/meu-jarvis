"""Automação desktop: mouse real, teclado, Mozilla Firefox (UIA + Marionette) e WhatsApp inteligente."""
import contextlib
import ctypes
import glob
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time
import urllib.parse

import psutil

from core.overlay import controle_visual
from core.tools.vision_uia import (
    _bate_contato,
    _hash_tela,
    _norm,
    formatar_inspecao_texto,
    inspecionar_janela_ativa,
    interagir_elemento_ui,
    janela_em_primeiro_plano,
    localizar_janela_app,
    mover_mouse_real,
    obter_controle_focado,
    obter_janela_real_usuario,
    obter_mapa_som_atual,
    similaridade_contato,
    verificar_foco_entrada_gui,
)

SW_RESTORE = 9
ROTULOS_IGNORADOS_WHATSAPP = {
    "conversas", "chats", "contatos", "mensagens", "pesquisar", "resultados",
    "arquivadas", "todas", "nao lidas", "favoritas", "grupos", "status",
    "chamadas", "comunidades", "configuracoes", "whatsapp", "nova conversa",
}


def _ativar_hwnd(hwnd):
    if not hwnd or isinstance(hwnd, bool):
        return bool(hwnd)
    try:
        hwnd_int = int(hwnd)
        user32 = ctypes.windll.user32
        if user32.IsIconic(hwnd_int):
            user32.ShowWindow(hwnd_int, SW_RESTORE)
            time.sleep(0.12)
        user32.SetForegroundWindow(hwnd_int)
        time.sleep(0.12)
        if not janela_em_primeiro_plano(hwnd_int):
            # Contorno seguro Win32 quando outro processo detém o foreground lock
            user32.keybd_event(0x12, 0, 0, 0)
            user32.keybd_event(0x12, 0, 2, 0)
            if hasattr(user32, "BringWindowToTop"):
                user32.BringWindowToTop(hwnd_int)
            user32.SetForegroundWindow(hwnd_int)
            time.sleep(0.12)
        return janela_em_primeiro_plano(hwnd_int)
    except Exception:
        return False


def _normalizar_teclas(teclas):
    if isinstance(teclas, str):
        lista = [p.strip() for p in re.split(r"[+\s,]+", teclas) if p.strip()]
    else:
        lista = [str(p).strip() for p in (teclas or []) if str(p).strip()]
    aliases = {
        "control": "ctrl",
        "windows": "win",
        "super": "win",
        "meta": "win",
        "esc": "escape",
        "espaco": "space",
        "espaço": "space",
        "return": "enter",
        "del": "delete",
    }
    return [aliases.get(t.lower(), t.lower()) for t in lista]


def digitar_texto(texto, pressionar_enter=False):
    import pyautogui
    import pyperclip

    texto_str = str(texto or "")
    if not texto_str:
        return "Nenhum texto informado para digitar."
    with controle_visual(rotulo="JARVIS • Digitando"):
        pyperclip.copy(texto_str)
        time.sleep(0.08)
        pyautogui.hotkey("ctrl", "v")
        if pressionar_enter:
            time.sleep(0.08)
            pyautogui.press("enter")
    return "Texto digitado e enviado." if pressionar_enter else "Texto digitado na janela ativa."


def pressionar_atalho(teclas):
    import pyautogui

    lista = _normalizar_teclas(teclas)
    if not lista:
        return "Nenhuma tecla informada."
    with controle_visual(rotulo=f"JARVIS • {'+'.join(lista)}"):
        if len(lista) == 1:
            pyautogui.press(lista[0])
        else:
            pyautogui.hotkey(*lista)
    return f"Atalho {'+'.join(lista)} executado."


def controlar_mouse(acao, x=None, y=None, cliques=1, scroll=0):
    import pyautogui

    acao_norm = (acao or "").strip().lower()
    pos_x = int(x) if x is not None else None
    pos_y = int(y) if y is not None else None
    alvo = (pos_x, pos_y) if (pos_x is not None and pos_y is not None) else None
    with controle_visual(rotulo=f"JARVIS • {acao_norm}", alvo=alvo):
        if alvo:
            mover_mouse_real(pos_x, pos_y, duration=0.35)
        if acao_norm == "mover":
            if pos_x is None or pos_y is None:
                return "Informe coordenadas x e y para mover o mouse."
            return f"Mouse movido para ({pos_x}, {pos_y})."
        if acao_norm == "clicar":
            pyautogui.click(x=pos_x, y=pos_y, clicks=max(1, int(cliques or 1)))
            return "Clique executado."
        if acao_norm == "duplo_clique":
            pyautogui.doubleClick(x=pos_x, y=pos_y)
            return "Duplo clique executado."
        if acao_norm == "clique_direito":
            pyautogui.rightClick(x=pos_x, y=pos_y)
            return "Clique direito executado."
        if acao_norm == "rolar":
            pyautogui.scroll(int(scroll or 0), x=pos_x, y=pos_y)
            return f"Rolagem de {int(scroll or 0)} executada."
        return f"Ação de mouse desconhecida: {acao}"


def focar_janela(titulo):
    """Traz a janela para frente e só diz "focada" se o Windows confirmar o primeiro plano. Retorna {ok, resumo}."""
    termo = (titulo or "").strip()
    if not termo:
        return {"ok": False, "resumo": "Informe o título da janela para focar."}
    with controle_visual(rotulo=f"JARVIS • {termo[:18]}"):
        direta = localizar_janela_app(termo)
        if direta and direta.get("hwnd"):
            if _ativar_hwnd(direta["hwnd"]):
                return {"ok": True, "resumo": f"Janela '{direta['titulo']}' focada."}
            return {
                "ok": False,
                "resumo": f"Encontrei a janela '{direta['titulo']}', mas o Windows não deixou trazê-la para frente.",
            }

        import pygetwindow as gw

        janelas = gw.getWindowsWithTitle(termo)
        if not janelas:
            alvo = termo.lower()
            janelas = [w for w in gw.getAllWindows() if alvo in (w.title or "").lower()]
        if not janelas:
            return {"ok": False, "resumo": f"Janela '{termo}' não encontrada."}
        win = janelas[0]
        try:
            if getattr(win, "isMinimized", False):
                win.restore()
                time.sleep(0.15)
            win.activate()
        except Exception:
            pass
        hwnd = int(getattr(win, "_hWnd", 0) or 0)
        if hwnd and janela_em_primeiro_plano(hwnd):
            return {"ok": True, "resumo": f"Janela '{win.title}' focada."}
        return {"ok": False, "resumo": f"Encontrei a janela '{win.title}', mas não consegui confirmar que ela veio para frente."}


def abrir_teclado_virtual():
    with controle_visual(rotulo="JARVIS • Teclado"):
        try:
            os.startfile("osk.exe")
        except OSError:
            subprocess.Popen(["osk.exe"], shell=False)
    return "Teclado virtual aberto."


def _apertar_tecla(vk_code, vezes=1):
    for _ in range(vezes):
        ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk_code, 0, 2, 0)


def controlar_midia(acao):
    mapa = {
        "volume_up": (0xAF, 5), "volume_down": (0xAE, 5),
        "mute": (0xAD, 1), "play_pause": (0xB3, 1),
        "next": (0xB0, 1), "prev": (0xB1, 1),
    }
    if acao not in mapa:
        # Antes caía em play_pause em silêncio e dizia "executada".
        return {"ok": False, "resumo": f"Ação de mídia desconhecida: '{acao}'. Use: {', '.join(mapa)}."}
    vk, n = mapa[acao]
    _apertar_tecla(vk, n)
    return {"ok": True, "resumo": f"Ação '{acao}' executada."}


_STARTAPPS_CACHE = {"ts": 0.0, "itens": None}


def _listar_startapps(ttl_s=600.0):
    """Lista do Menu Iniciar (Get-StartApps) em cache por 10 min: 1 PowerShell em vez de 1 por pedido."""
    agora = time.monotonic()
    if _STARTAPPS_CACHE["itens"] is not None and (agora - _STARTAPPS_CACHE["ts"]) < ttl_s:
        return _STARTAPPS_CACHE["itens"]
    itens = []
    try:
        res = subprocess.run(
            [
                "powershell", "-NoProfile", "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress",
            ],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        bruto = json.loads((res.stdout or "").strip() or "[]")
        if isinstance(bruto, dict):
            bruto = [bruto]
        for app in bruto if isinstance(bruto, list) else []:
            nome = str(app.get("Name") or "").strip()
            app_id = str(app.get("AppID") or "").strip()
            if nome and app_id:
                itens.append({"nome": nome, "app_id": app_id})
    except Exception:
        itens = []
    _STARTAPPS_CACHE.update({"ts": agora, "itens": itens})
    return itens


def _achar_startapp(nome_app):
    """Melhor item do Menu Iniciar: nome igual > começa com > contém (sem acento/caixa)."""
    alvo = " ".join(_norm(nome_app).split())
    if not alvo:
        return None
    normais = [(" ".join(_norm(a["nome"]).split()), a) for a in _listar_startapps()]
    for criterio in (lambda n: n == alvo, lambda n: n.startswith(alvo), lambda n: alvo in n):
        for n, app in normais:
            if criterio(n):
                return app
    return None


def _abrir_via_startapps(nome_app):
    """Lança um app do Menu Iniciar (inclusive da Store) pelo AppID. Devolve o nome do app ou None."""
    app = _achar_startapp(nome_app)
    if not app:
        return None
    app_id = app["app_id"]
    if re.search(r"[\x00-\x1f\"'`|&;<>]", app_id):
        return None
    subprocess.Popen(
        ["explorer.exe", f"shell:AppsFolder\\{app_id}"],
        shell=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return app["nome"]


def _procurar_atalho_windows(nome_app):
    termo = nome_app.lower().strip()
    pastas = [
        os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs"),
        os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
        os.path.join(os.path.expanduser("~"), "Desktop"),
    ]
    for pasta in pastas:
        if not os.path.isdir(pasta):
            continue
        for lnk in glob.iglob(os.path.join(pasta, "**", "*.lnk"), recursive=True):
            if termo in os.path.splitext(os.path.basename(lnk))[0].lower():
                return lnk
    return None


def _caminho_firefox():
    for cand in (
        Path(r"C:\Program Files\Mozilla Firefox\firefox.exe"),
        Path(r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe"),
    ):
        if cand.is_file():
            return str(cand)
    return shutil.which("firefox")


_PREFIXOS_ALVO_APP = ("o ", "a ", "os ", "as ", "meu ", "minha ", "app ", "aplicativo ", "programa ")


def normalizar_alvo_app(alvo):
    """Tira artigos/possessivos PT-BR do início ('meu WhatsApp' -> 'WhatsApp')."""
    texto = " ".join(str(alvo or "").split())
    mudou = True
    while mudou:
        mudou = False
        for pref in _PREFIXOS_ALVO_APP:
            if texto.lower().startswith(pref) and len(texto) > len(pref):
                texto = texto[len(pref):].lstrip()
                mudou = True
    return texto


_TIMEOUT_JANELA_APP = 10.0


def _abrir_url(url, descricao):
    try:
        os.startfile(url)
    except OSError as exc:
        return {"ok": False, "resumo": f"Não consegui abrir {descricao}: {exc}"}
    return {"ok": True, "resumo": f"Abri {descricao} no navegador."}


def _aguardar_janela_app(exes, termos, hwnds_antes, timeout=_TIMEOUT_JANELA_APP):
    """Espera uma janela do app: pelo processo/quadro UWP, ou uma janela NOVA cujo título ou
    processo bate com o nome pedido (abrir não é destrutivo, então título vale aqui)."""
    from core.tools import janelas_win

    inicio = time.monotonic()
    termos_proc = [t.replace(" ", "") for t in termos if len(t) >= 3]
    while True:
        if _janelas_do_app(exes, termos):
            return True
        for j in janelas_win.listar_janelas():
            if j.get("hwnd") in hwnds_antes:
                continue
            if _titulo_bate(j.get("titulo", ""), termos):
                return True
            proc = _norm(j.get("processo_real") or j.get("processo") or "").removesuffix(".exe").replace(" ", "")
            if proc and any(t in proc for t in termos_proc):
                return True
        if (time.monotonic() - inicio) >= timeout:
            return False
        time.sleep(0.3)


def abrir_app(alvo, tipo="app"):
    """Abre app/site e, para apps, só diz que abriu depois de ver a janela no Windows. Retorna {ok, resumo}."""
    from core.tools import janelas_win

    alvo = str(alvo or "").strip()
    if tipo == "app":
        alvo = normalizar_alvo_app(alvo)
    if tipo == "youtube":
        return _abrir_url(f"https://www.youtube.com/results?search_query={urllib.parse.quote(alvo)}", f"a pesquisa '{alvo}' no YouTube")
    if tipo == "google":
        return _abrir_url(f"https://www.google.com/search?q={urllib.parse.quote(alvo)}", f"a pesquisa '{alvo}' no Google")
    if tipo == "whatsapp_ligar":
        nums = re.sub(r"\D", "", alvo)
        if len(nums) >= 8:
            return _abrir_url(f"https://wa.me/55{nums}", f"o WhatsApp para {nums}")
        alvo = "whatsapp"
    if not alvo:
        return {"ok": False, "resumo": "Informe qual aplicativo abrir."}

    chave = _norm(alvo)
    if chave in ("openreel", "openreel video", "editor de video"):
        local_app = os.environ.get("LOCALAPPDATA", "")
        for exe in (
            os.path.join(local_app, "Programs", "OpenReel", "OpenReel.exe"),
            os.path.join(local_app, "Programs", "openreel-video", "OpenReel.exe"),
        ):
            if exe and os.path.isfile(exe):
                subprocess.Popen([exe], shell=False)
                return {"ok": True, "resumo": "OpenReel Desktop aberto."}
        return _abrir_url("https://openreel-3pq.pages.dev/", "o OpenReel Video (WebGPU sem marca d'água)")
    mapa_sites = {
        "youtube": "https://youtube.com",
        "github": "https://github.com",
        "excalidraw": "https://excalidraw.com",
        "penpot": "https://design.penpot.app",
    }
    if chave in mapa_sites:
        return _abrir_url(mapa_sites[chave], f"o {alvo}")
    parsed = urllib.parse.urlparse(alvo)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return _abrir_url(alvo, f"o site '{alvo}'")

    exes, termos = _resolver_alvo_app(alvo)
    if chave == "explorer":
        termos = ("explorador de arquivos", "explorer", "inicio", "home")
    hwnds_antes = {j.get("hwnd") for j in janelas_win.listar_janelas()}
    mapa_exec = {
        "notepad": ["notepad.exe"],
        "bloco de notas": ["notepad.exe"],
        "calc": ["calc.exe"],
        "calculadora": ["calc.exe"],
        "explorer": ["explorer.exe"],
        "teclado virtual": ["osk.exe"],
        "osk": ["osk.exe"],
        "vscode": [shutil.which("code") or "code"],
        "vs code": [shutil.which("code") or "code"],
        "visual studio code": [shutil.which("code") or "code"],
    }
    mapa_uri = {"spotify": "spotify:", "discord": "discord:", "whatsapp": "whatsapp:"}

    lancado = None
    if chave in ("firefox", "mozilla firefox", "navegador"):
        ff = _caminho_firefox()
        if ff:
            subprocess.Popen([ff], shell=False)
            lancado = "Mozilla Firefox"
    if not lancado and chave in mapa_exec:
        try:
            subprocess.Popen(mapa_exec[chave], shell=False)
            lancado = alvo
        except OSError:
            lancado = None
    if not lancado and chave in mapa_uri:
        try:
            os.startfile(mapa_uri[chave])
            lancado = alvo
        except OSError:
            lancado = None
    if not lancado:
        nome_menu = _abrir_via_startapps(alvo)
        if nome_menu:
            lancado = nome_menu
            termos = tuple(dict.fromkeys((*termos, _norm(nome_menu))))
    if not lancado:
        atalho = _procurar_atalho_windows(alvo)
        if atalho:
            os.startfile(atalho)
            lancado = os.path.splitext(os.path.basename(atalho))[0]
            termos = tuple(dict.fromkeys((*termos, _norm(lancado))))
    if not lancado:
        return {"ok": False, "resumo": f"Não encontrei '{alvo}' instalado no Windows."}

    if _aguardar_janela_app(exes, termos, hwnds_antes):
        return {"ok": True, "resumo": f"'{lancado}' aberto — janela confirmada no Windows."}
    return {
        "ok": False,
        "resumo": (
            f"Mandei abrir '{lancado}', mas nenhuma janela apareceu em {int(_TIMEOUT_JANELA_APP)} s. "
            "Pode ainda estar carregando ou ter falhado ao iniciar."
        ),
    }


# Apps comuns no Windows 11: executáveis reais (inclusive os da Store) + termos de título.
# O título só é usado para quadros UWP (ApplicationFrameHost), onde o nome do processo dono
# da janela não diz qual app é. Nunca para janelas comuns (evita fechar o Firefox numa aba
# chamada "Visual Studio Code").
_APPS_WIN11 = {
    "calculadora": ({"calculatorapp.exe", "calc.exe"}, ("calculadora", "calculator")),
    "calc": ({"calculatorapp.exe", "calc.exe"}, ("calculadora", "calculator")),
    "bloco de notas": ({"notepad.exe"}, ("bloco de notas", "notepad")),
    "notepad": ({"notepad.exe"}, ("bloco de notas", "notepad")),
    "whatsapp": ({"whatsapp.exe", "whatsapp.root.exe"}, ("whatsapp",)),
    "discord": ({"discord.exe"}, ("discord",)),
    "spotify": ({"spotify.exe"}, ("spotify",)),
    "vscode": ({"code.exe"}, ()),
    "vs code": ({"code.exe"}, ()),
    "visual studio code": ({"code.exe"}, ()),
    "firefox": ({"firefox.exe"}, ()),
    "mozilla firefox": ({"firefox.exe"}, ()),
    "navegador": ({"firefox.exe"}, ()),
    "chrome": ({"chrome.exe"}, ()),
    "edge": ({"msedge.exe"}, ()),
    "osk": ({"osk.exe"}, ()),
    "teclado virtual": ({"osk.exe"}, ()),
    "paint": ({"mspaint.exe"}, ("paint",)),
    "fotos": ({"photos.exe", "microsoft.photos.exe"}, ("fotos", "photos")),
    "configuracoes": ({"systemsettings.exe"}, ("configuracoes", "settings")),
    "configurações": ({"systemsettings.exe"}, ("configuracoes", "settings")),
}

# Processos do próprio Windows: nunca encerrar via fechar_app (travaria a sessão/Explorer
# ou derrubaria todos os apps da Store, no caso do ApplicationFrameHost).
_PROCESSOS_PROTEGIDOS = {
    "explorer.exe", "csrss.exe", "winlogon.exe", "wininit.exe", "services.exe",
    "lsass.exe", "svchost.exe", "dwm.exe", "system", "smss.exe", "python.exe", "pythonw.exe",
    "applicationframehost.exe", "sihost.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe",
    "searchhost.exe", "textinputhost.exe", "ctfmon.exe", "conhost.exe", "fontdrvhost.exe",
}


def _resolver_alvo_app(alvo):
    """'calculadora' -> ({executáveis}, (termos de título)). Desconhecido -> {'<alvo>.exe'}, (alvo,)."""
    chave = _norm(alvo)
    if chave in _APPS_WIN11:
        exes, titulos = _APPS_WIN11[chave]
        return set(exes), tuple(titulos)
    base = chave if chave.endswith(".exe") else f"{chave}.exe"
    return {base}, (chave.removesuffix(".exe"),)


def _titulo_bate(titulo, termos):
    t = f" {' '.join(re.sub(r'[^a-z0-9]+', ' ', _norm(titulo)).split())} "
    return any(termo and f" {' '.join(re.sub(r'[^a-z0-9]+', ' ', _norm(termo)).split())} " in t for termo in termos)


def _pids_por_nome(nomes):
    meu = os.getpid()
    return [
        p.pid for p in psutil.process_iter(["name"])
        if (p.info.get("name") or "").lower() in nomes and p.pid != meu
    ]


def _pid_vivo(pid):
    return psutil.pid_exists(pid)


def _encerrar_pid(pid):
    try:
        psutil.Process(pid).terminate()
    except Exception:
        pass


def _forcar_encerramento_pid(pid):
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=5, shell=False)
    except Exception:
        pass


def _janelas_do_app(exes, titulos):
    """Janelas visíveis do app: pelo processo real; quadro UWP sem processo real cai no título."""
    from core.tools import janelas_win

    achadas = []
    for j in janelas_win.listar_janelas():
        proc = str(j.get("processo") or "").lower()
        proc_real = str(j.get("processo_real") or "").lower()
        eh_quadro_uwp = proc == janelas_win.PROCESSO_QUADRO_UWP
        if proc_real in _PROCESSOS_PROTEGIDOS and not eh_quadro_uwp:
            continue
        if proc_real in exes or (not eh_quadro_uwp and proc in exes):
            achadas.append(j)
        elif eh_quadro_uwp and not proc_real and _titulo_bate(j.get("titulo", ""), titulos):
            achadas.append(j)
    return achadas


def fechar_app(alvo, timeout=6.0, forcar=False):
    """Fecha um app como o botão X (WM_CLOSE) e CONFIRMA no Windows antes de dizer que fechou.

    1. Acha as janelas do app (inclusive apps da Store dentro do ApplicationFrameHost) e
       os processos pelo nome real do executável (CalculatorApp.exe, WhatsApp.Root.exe...).
    2. Manda WM_CLOSE para cada janela e espera.
    3. Se uma janela continuar aberta (ex.: "Deseja salvar?"), NÃO mata o processo — devolve
       ok=False explicando — a menos que forcar=True.
    4. Processos que sobraram sem janela (bandeja/segundo plano) são encerrados.
    Nunca encerra processos essenciais nem o ApplicationFrameHost. Retorna {ok, resumo}.
    """
    from core.tools import janelas_win

    alvo = normalizar_alvo_app(alvo)
    if not alvo:
        return {"ok": False, "resumo": "Informe qual aplicativo fechar."}
    exes, titulos = _resolver_alvo_app(alvo)
    if exes & _PROCESSOS_PROTEGIDOS:
        return {"ok": False, "resumo": f"Não fecho '{alvo}': é um processo essencial do Windows."}

    janelas = _janelas_do_app(exes, titulos)
    pids = set(_pids_por_nome(exes))
    for j in janelas:
        proc_real = str(j.get("processo_real") or "").lower()
        if j.get("pid_real") and proc_real and proc_real not in _PROCESSOS_PROTEGIDOS:
            pids.add(int(j["pid_real"]))
    if not janelas and not pids:
        return {"ok": False, "resumo": f"'{alvo}' não está em execução (nenhuma janela ou processo encontrado)."}

    for j in janelas:
        janelas_win.enviar_wm_close(j["hwnd"])

    def _abertas():
        return [j for j in janelas if janelas_win.janela_aberta(j["hwnd"])]

    def _vivos():
        return [p for p in pids if _pid_vivo(p)]

    inicio = time.monotonic()
    while (time.monotonic() - inicio) < timeout:
        abertas = _abertas()
        if not abertas and not _vivos():
            break
        # Janelas já fecharam: o que restar é processo de fundo (bandeja) — vai para a fase 2.
        if not abertas and (time.monotonic() - inicio) >= min(timeout, 2.0):
            break
        time.sleep(0.25)

    abertas = _abertas()
    if abertas and not forcar:
        return {
            "ok": False,
            "resumo": (
                f"Pedi para fechar '{alvo}', mas a janela continua aberta — provavelmente o app está "
                "perguntando se quer salvar alterações. Confira na tela; se quiser, peça para forçar "
                "(o que não foi salvo será perdido)."
            ),
        }

    alvos_kill = set(_vivos())
    if forcar:
        for j in abertas:
            proc_real = str(j.get("processo_real") or "").lower()
            if j.get("pid_real") and proc_real and proc_real not in _PROCESSOS_PROTEGIDOS:
                alvos_kill.add(int(j["pid_real"]))
    for pid in alvos_kill:
        _encerrar_pid(pid)
    inicio = time.monotonic()
    while [p for p in alvos_kill if _pid_vivo(p)] and (time.monotonic() - inicio) < 3.0:
        time.sleep(0.25)
    for pid in [p for p in alvos_kill if _pid_vivo(p)]:
        _forcar_encerramento_pid(pid)
    if alvos_kill:
        time.sleep(0.5)

    pendentes = _vivos()
    abertas = _abertas()
    if pendentes or abertas:
        detalhe = f"PID(s) {sorted(pendentes)} ainda ativo(s)" if pendentes else "janela ainda aberta"
        return {"ok": False, "resumo": f"Não consegui confirmar o fechamento de '{alvo}' ({detalhe} no Windows)."}
    return {"ok": True, "resumo": f"'{alvo}' fechado — confirmado no Windows (janela e processo encerrados)."}


# --- Mozilla Firefox Nativo (UIA Accessibility + Set-of-Mark + Marionette 2828 opcional) ---

def _marionette_recv(sock):
    header = b""
    while b":" not in header:
        chunk = sock.recv(1)
        if not chunk:
            return None
        header += chunk
    tam = int(header[:-1].decode("ascii"))
    dados = b""
    while len(dados) < tam:
        chunk = sock.recv(tam - len(dados))
        if not chunk:
            break
        dados += chunk
    return json.loads(dados.decode("utf-8", errors="ignore"))


def _marionette_send(sock, msg_id, comando, params=None):
    payload = json.dumps([0, msg_id, comando, params or {}]).encode("utf-8")
    sock.sendall(f"{len(payload)}:".encode("ascii") + payload)
    return _marionette_recv(sock)


def _executar_marionette(acao, alvo="", texto="", porta=2828):
    """Conecta via TCP ao Firefox Marionette (127.0.0.1:2828) se Firefox foi iniciado com -marionette."""
    try:
        with socket.create_connection(("127.0.0.1", int(porta)), timeout=0.45) as sock:
            sock.settimeout(2.5)
            hello = _marionette_recv(sock)
            if not isinstance(hello, dict) or "marionetteProtocol" not in hello:
                return None
            _marionette_send(sock, 1, "WebDriver:NewSession", {})
            try:
                if acao == "abrir_url" and alvo:
                    url = alvo if alvo.startswith(("http://", "https://")) else f"https://{alvo}"
                    _marionette_send(sock, 2, "WebDriver:Navigate", {"url": url})
                    return f"Firefox Marionette navegou para {url}."
                if acao == "ler_pagina":
                    r_title = _marionette_send(sock, 2, "WebDriver:GetTitle", {})
                    r_url = _marionette_send(sock, 3, "WebDriver:GetCurrentURL", {})
                    r_txt = _marionette_send(
                        sock, 4, "WebDriver:ExecuteScript",
                        {"script": "return (document.body.innerText || '').slice(0, 2000);", "args": []},
                    )
                    titulo = (r_title[3] or {}).get("value", "") if isinstance(r_title, list) and len(r_title) > 3 else ""
                    url = (r_url[3] or {}).get("value", "") if isinstance(r_url, list) and len(r_url) > 3 else ""
                    corpo = (r_txt[3] or {}).get("value", "") if isinstance(r_txt, list) and len(r_txt) > 3 else ""
                    return f"Firefox (Marionette): {titulo} ({url})\n{corpo}"
                if acao == "clicar_link" and alvo:
                    script = (
                        "const q = arguments[0].toLowerCase();"
                        "const el = Array.from(document.querySelectorAll('a,button,[role=button]'))"
                        ".find(e => (e.innerText||'').toLowerCase().includes(q));"
                        "if (!el) return 'nao_encontrado'; el.click(); return el.innerText.trim() || 'ok';"
                    )
                    res = _marionette_send(sock, 2, "WebDriver:ExecuteScript", {"script": script, "args": [alvo]})
                    val = (res[3] or {}).get("value") if isinstance(res, list) and len(res) > 3 else None
                    return f"Clique Firefox DOM em '{val}'." if val and val != "nao_encontrado" else None
            finally:
                try:
                    _marionette_send(sock, 99, "WebDriver:DeleteSession", {})
                except Exception:
                    pass
    except Exception:
        return None
    return None


def _focar_ou_abrir_firefox():
    info = localizar_janela_app("Firefox")
    if info and info.get("hwnd"):
        _ativar_hwnd(info["hwnd"])
        return info
    ff = _caminho_firefox()
    if ff:
        subprocess.Popen([ff], shell=False)
        time.sleep(1.5)
        info = localizar_janela_app("Firefox")
        if info and info.get("hwnd"):
            _ativar_hwnd(info["hwnd"])
            return info
    return None


def controlar_navegador(acao="ler_pagina", alvo="", texto="", porta_marionette=2828):
    """Controla o Mozilla Firefox (perfil do usuário) via UIA Accessibility + Set-of-Mark ou Marionette (2828)."""
    import pyautogui
    import pyperclip

    acao_norm = (acao or "ler_pagina").strip().lower()

    # 1) Tenta Marionette (127.0.0.1:2828) quando disponível — latência mínima, sem abrir outro browser
    if acao_norm in ("ler_pagina", "abrir_url", "clicar_link"):
        res_m = _executar_marionette(acao_norm, alvo=alvo, texto=texto, porta=porta_marionette)
        if res_m:
            return res_m

    # 2) Controle nativo no Mozilla Firefox aberto do usuário via EnumWindows + UIA + atalhos
    with controle_visual(rotulo=f"JARVIS • Firefox"):
        info_ff = _focar_ou_abrir_firefox()
        if not info_ff:
            return "Mozilla Firefox não encontrado aberto nem instalado."

        if acao_norm == "abrir_url" and alvo:
            url = alvo.strip()
            if not url.startswith(("http://", "https://")) and "." in url:
                url = "https://" + url
            pyautogui.hotkey("ctrl", "l")
            time.sleep(0.15)
            pyperclip.copy(url)
            time.sleep(0.06)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.08)
            pyautogui.press("enter")
            return f"URL '{url}' aberta no Mozilla Firefox."

        if acao_norm == "pesquisar_pagina" and alvo:
            pyautogui.hotkey("ctrl", "f")
            time.sleep(0.15)
            pyperclip.copy(str(alvo))
            time.sleep(0.06)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.08)
            pyautogui.press("enter")
            return f"Pesquisa '{alvo}' executada na página do Firefox."

        if acao_norm == "proxima_aba":
            pyautogui.hotkey("ctrl", "tab")
            return "Avançou para a próxima aba do Firefox."

        if acao_norm == "aba_anterior":
            pyautogui.hotkey("ctrl", "shift", "tab")
            return "Voltou para a aba anterior do Firefox."

        if acao_norm == "ir_aba":
            num = re.sub(r"\D", "", str(alvo or "1")) or "1"
            digito = num[0] if num[0] in "123456789" else "1"
            pyautogui.hotkey("ctrl", digito)
            return f"Alternou para a aba {digito} no Firefox."

        if acao_norm == "clicar_link" and alvo:
            return interagir_elemento_ui(alvo, acao="clicar")

        if acao_norm == "preencher" and alvo:
            return interagir_elemento_ui(alvo, acao="digitar", texto=texto)

        # ler_pagina / listar_abas: UIA Accessibility no Firefox (DocumentControl, HyperlinkControl, ButtonControl, EditControl) + Set-of-Mark
        insp = inspecionar_janela_ativa(
            incluir_screenshot=True, set_of_mark=True, use_dom=True, app_alvo="Firefox"
        )
        insp["texto"] = formatar_inspecao_texto(insp)
        return insp


# --- WhatsApp Inteligente (Separação contato/mensagem + EnumWindows WhatsApp.exe + SoM + Fonética) ---

def separar_contato_e_mensagem(contato, mensagem):
    """Separa contato e mensagem caso o STT os tenha enviado colados (ex: 'MANMISOI' -> ('Manmis', 'Oi'))."""
    c = str(contato or "").strip()
    m = str(mensagem or "").strip()

    # Caso 1: palavra colada sem espaço terminando com saudação comum (ex: MANMISOI, ALANOI)
    if c and " " not in c and len(c) >= 5:
        m_colado = re.fullmatch(r"([A-Za-zÀ-ÿ]{4,})(oi|ol[áa])$", c, re.I)
        if m_colado:
            c = m_colado.group(1).capitalize()
            saud = m_colado.group(2).capitalize()
            if not m:
                m = saud

    # Caso 2: mensagem vazia e contato contendo 'contato mensagem' (ex: 'Manmis oi tudo bem')
    if c and not m:
        m_split = re.match(
            r"^([A-Za-zÀ-ÿ]+(?:\s+(?!oi\b|ol[áa]\b|bom\s+dia\b|boa\s+tarde\b|boa\s+noite\b|tudo\s+bem\b)[A-Za-zÀ-ÿ]+)?)\s+((?:oi|ol[áa]|bom\s+dia|boa\s+tarde|boa\s+noite|tudo\s+bem).*)$",
            c,
            re.I,
        )
        if m_split:
            c = m_split.group(1).strip()
            m = m_split.group(2).strip()

    return c, m


def _focar_ou_abrir_whatsapp():
    direta = localizar_janela_app("WhatsApp")
    if direta and direta.get("hwnd"):
        _ativar_hwnd(direta["hwnd"])
        return int(direta["hwnd"])

    try:
        os.startfile("whatsapp:")
        time.sleep(1.5)
        direta = localizar_janela_app("WhatsApp")
        if direta and direta.get("hwnd"):
            _ativar_hwnd(direta["hwnd"])
            return int(direta["hwnd"])
    except OSError:
        pass

    # Fallback: WhatsApp Web no Firefox do usuário
    controlar_navegador("abrir_url", alvo="https://web.whatsapp.com")
    time.sleep(2.0)
    ff = localizar_janela_app("Firefox")
    return int(ff["hwnd"]) if ff and ff.get("hwnd") else True


def _largura_sidebar_whatsapp(largura):
    """No WhatsApp Desktop/WebView2 a barra lateral tem largura fixa ~420-480px mesmo em tela cheia 1920px."""
    return min(int(largura * 0.44), 490)


def _encontrar_campo_busca_whatsapp(elementos, retangulo=None):
    pistas = ("pesquis", "search", "procur", "buscar", "nova conversa")
    for el in elementos:
        if el.get("tipo") in ("EditControl", "OCRText"):
            txt = _norm(f"{el.get('nome', '')} {el.get('automation_id', '')}")
            if any(p in txt for p in pistas):
                if retangulo and len(retangulo) == 4:
                    l, t, r, b = retangulo
                    if el.get("x", 0) <= l + _largura_sidebar_whatsapp(r - l) and el.get("y", 0) <= t + max(180, int((b - t) * 0.25)):
                        return el
                else:
                    return el
    return None


def _eh_coluna_esquerda(el, retangulo):
    if not retangulo or len(retangulo) != 4:
        return True
    l, t, r, b = retangulo
    largura = max(1, r - l)
    altura = max(1, b - t)
    # Exclui barra superior e caixa de busca (topo ~18% da janela) e limita à sidebar real
    min_y = t + max(130, int(altura * 0.18))
    return el.get("x", 0) <= l + _largura_sidebar_whatsapp(largura) and el.get("y", 0) >= min_y


def _eh_subtitulo_grupo(nome):
    n = _norm(nome)
    return "esta no grupo" in n or "is in the group" in n or "stc grupo" in n


def _avaliar_candidatos_contato(elementos, contato, retangulo=None):
    """Avalia candidatos na coluna esquerda e detecta ambiguidade entre contatos distintos parecidos."""
    tipos_card = ("ListItemControl", "GroupControl", "ButtonControl", "TextControl", "OCRText")
    prioridade = {"ListItemControl": 4, "GroupControl": 3, "ButtonControl": 2, "OCRText": 1, "TextControl": 0}
    alvo_norm = _norm(contato)

    candidatos_esq = [
        el for el in elementos
        if el.get("tipo") in tipos_card
        and _eh_coluna_esquerda(el, retangulo)
        and _norm(el.get("nome", ""))
        and _norm(el.get("nome", "")) not in ROTULOS_IGNORADOS_WHATSAPP
        and not _eh_subtitulo_grupo(el.get("nome", ""))
    ]
    base_busca = candidatos_esq or [
        el for el in elementos
        if el.get("tipo") in tipos_card
        and _norm(el.get("nome", ""))
        and _norm(el.get("nome", "")) not in ROTULOS_IGNORADOS_WHATSAPP
        and not _eh_subtitulo_grupo(el.get("nome", ""))
    ]

    pontuados = []
    for el in base_busca:
        score = similaridade_contato(el.get("nome", ""), contato)
        if score >= 0.68:
            exato = 1 if _norm(el.get("nome", "")) == alvo_norm else 0
            chave = (exato, round(score, 3), prioridade.get(el.get("tipo"), 0), -int(el.get("y", 0)))
            pontuados.append((chave, score, el))

    if pontuados:
        pontuados.sort(key=lambda item: item[0], reverse=True)
        melhor_chave, melhor_score, melhor_el = pontuados[0]
        # Se não houver correspondência exata, checa se há 2+ contatos distintos com score equivalente
        if melhor_chave[0] == 0:
            distintos = [melhor_el]
            nomes_vistos = {_norm(melhor_el.get("nome", ""))}
            for _, sc, el in pontuados[1:]:
                if (melhor_score - sc) > 0.06:
                    break
                nm = _norm(el.get("nome", ""))
                if nm not in nomes_vistos and all(abs(int(el.get("y", 0)) - int(d.get("y", 0))) >= 26 for d in distintos):
                    nomes_vistos.add(nm)
                    distintos.append(el)
            if len(distintos) >= 2:
                opcoes = [str(d.get("nome", "")).strip() for d in distintos[:3]]
                return {"status": "ambiguo", "card": None, "opcoes": opcoes}
        return {"status": "ok", "card": melhor_el, "opcoes": []}

    # Fallback para resultado único na coluna esquerda (inclui OCRText no WhatsApp WebView2 após filtrar busca)
    re_hora = re.compile(r"^\d{1,2}[:.]?\d{2}$")
    itens_unicos = [
        el for el in candidatos_esq
        if el.get("tipo") in ("ListItemControl", "GroupControl", "OCRText")
        and len(_norm(el.get("nome", ""))) >= 2
        and not re_hora.fullmatch(str(el.get("nome", "")).strip())
        and (el.get("tipo") != "OCRText" or similaridade_contato(el.get("nome", ""), contato) >= 0.56)
    ]
    cards_distintos = []
    for el in sorted(itens_unicos, key=lambda e: e.get("y", 0)):
        if not any(abs(el.get("y", 0) - c.get("y", 0)) < 24 for c in cards_distintos):
            cards_distintos.append(el)
    if len(cards_distintos) == 1:
        return {"status": "ok", "card": cards_distintos[0], "opcoes": []}
    return {"status": "nenhum", "card": None, "opcoes": []}


def _encontrar_card_contato(elementos, contato, retangulo=None):
    return _avaliar_candidatos_contato(elementos, contato, retangulo=retangulo).get("card")


def _nome_exato(candidato, alvo):
    """Igualdade de nome ignorando só acento, caixa e espaços repetidos ("Ana" != "Mariana")."""
    a = " ".join(_norm(candidato).split())
    b = " ".join(_norm(alvo).split())
    return bool(b) and a == b


def _elementos_cabecalho_conversa(inspecao):
    """Elementos do cabeçalho da conversa ABERTA (painel direito, faixa do topo).

    Sem retângulo da janela não dá para separar cabeçalho de lista lateral: devolve
    vazio (quem chama trata como "não confirmado" e não envia).
    """
    ret = inspecao.get("retangulo")
    if not (ret and len(ret) == 4):
        return []
    l, t, r, b = ret
    largura = max(1, r - l)
    altura = max(1, b - t)
    # À direita da sidebar (<=460px mesmo em 1920px) e no topo (<=18% da altura, mínimo 150px)
    limite_x = l + min(int(largura * 0.34), 460)
    limite_y = t + max(150, int(altura * 0.18))
    tipos_cab = ("TextControl", "ButtonControl", "GroupControl", "ListItemControl", "OCRText")
    return [
        el for el in inspecao.get("elementos", [])
        if el.get("tipo") in tipos_cab and el.get("x", 0) >= limite_x and el.get("y", 0) <= limite_y
    ]


def _confirmar_cabecalho_conversa(inspecao, contato, nome_card=None):
    """Confirma que a conversa aberta é EXATAMENTE com o contato (nome no cabeçalho do painel direito).

    Nunca aceita nome encontrado na lista lateral nem semelhança aproximada: o cabeçalho
    precisa ter o nome exato (ignorando acento/caixa), regra dura do CLAUDE.md.
    """
    alvos = [a for a in (contato, nome_card) if a]
    if not alvos:
        return True
    for el in _elementos_cabecalho_conversa(inspecao):
        nome_el = el.get("nome", "")
        if _eh_subtitulo_grupo(nome_el):
            continue
        if any(_nome_exato(nome_el, a) for a in alvos):
            return True
    return False


_OCULTADOR_JARVIS = {"ocultar": None, "exibir": None, "nivel": 0}


def registrar_ocultador_janela_jarvis(ocultar, exibir):
    """main.py registra como esconder/reexibir a barra flutuante (ela não pode tampar o WhatsApp)."""
    _OCULTADOR_JARVIS["ocultar"] = ocultar
    _OCULTADOR_JARVIS["exibir"] = exibir


@contextlib.contextmanager
def _jarvis_oculto():
    """Esconde a janela flutuante do Jarvis durante a operação e SEMPRE a reexibe no finally."""
    h = _OCULTADOR_JARVIS
    primeiro = h["nivel"] == 0
    h["nivel"] += 1
    try:
        if primeiro and h["ocultar"]:
            try:
                if h["ocultar"]():
                    time.sleep(0.3)  # deixa a animação de saída terminar antes de inspecionar a tela
            except Exception:
                pass
        yield
    finally:
        h["nivel"] -= 1
        if h["nivel"] == 0 and h["exibir"]:
            try:
                h["exibir"]()
            except Exception:
                pass


_FILTROS_WHATSAPP = ("tudo", "nao lidas", "nao lidos", "favoritas", "favoritos", "grupos")
_RE_BUSCA_EM_FILTRO = re.compile(r"pesquis\w*\s+(?:nas?|nos?|em)\s+(?:conversas?\s+)?(?:nao\s+lid|favorit|grupo)")


def _busca_em_filtro(foco) -> bool:
    """True se a caixa focada é "Pesquisar nas conversas não lidas" (filtro ativo restringe a busca)."""
    if not foco:
        return False
    return bool(_RE_BUSCA_EM_FILTRO.search(_norm(f"{foco.get('nome', '')}")))


def _filtros_sidebar_whatsapp(elementos, retangulo=None):
    """Chips de filtro (Tudo / Não lidas / Favoritas / Grupos) na coluna esquerda."""
    saida = []
    for el in elementos:
        if _norm(el.get("nome", "")) not in _FILTROS_WHATSAPP:
            continue
        if retangulo and len(retangulo) == 4:
            l, _t, r, _b = retangulo
            if el.get("x", 0) > l + _largura_sidebar_whatsapp(r - l):
                continue
        saida.append(el)
    return saida


def _busca_whatsapp_focada(retangulo=None):
    """Confirmação POSITIVA de que o foco de teclado está na caixa de busca da sidebar.

    Aceita EditControl/ComboBoxControl cujo nome indica busca, ou que esteja na faixa
    superior da coluna esquerda da janela. Sem como confirmar (UIA indisponível) -> False.
    """
    foco = obter_controle_focado()
    if not foco or foco.get("tipo") not in ("EditControl", "ComboBoxControl"):
        return False
    desc = _norm(f"{foco.get('nome', '')} {foco.get('automation_id', '')}")
    if any(p in desc for p in ("pesquis", "search", "procur", "buscar", "nova conversa")):
        return True
    if retangulo and len(retangulo) == 4 and foco.get("x") is not None and foco.get("y") is not None:
        l, t, r, b = retangulo
        return foco["x"] <= l + _largura_sidebar_whatsapp(r - l) and foco["y"] <= t + int((b - t) * 0.30)
    return False


def _encontrar_campo_mensagem_whatsapp(elementos, retangulo=None, permitir_fallback=True):
    pistas = ("mensagem", "message", "digite", "type a message", "escreva")
    for el in elementos:
        if el.get("tipo") in ("EditControl", "OCRText"):
            txt = _norm(f"{el.get('nome', '')} {el.get('automation_id', '')}")
            if any(p in txt for p in pistas):
                if retangulo and len(retangulo) == 4:
                    l, t, r, b = retangulo
                    # Campo de mensagem fica à direita da sidebar e na faixa inferior da janela
                    min_x_chat = l + min(int((r - l) * 0.30), 450)
                    if el.get("x", 0) >= min_x_chat and el.get("y", 0) >= t + int((b - t) * 0.72):
                        return el
                else:
                    return el
    edits = [e for e in elementos if e.get("tipo") == "EditControl"]
    if edits:
        if retangulo and len(retangulo) == 4:
            meio_x = retangulo[0] + (retangulo[2] - retangulo[0]) * 0.3
            edits_dir = [e for e in edits if e.get("x", 0) >= meio_x]
            if edits_dir:
                return max(edits_dir, key=lambda e: e.get("y", 0))
        return max(edits, key=lambda e: e.get("y", 0))
    # Fallback geométrico seguro para WhatsApp WebView2 somente quando o cabeçalho do chat já foi confirmado
    if permitir_fallback and retangulo and len(retangulo) == 4:
        l, t, r, b = retangulo
        if (r - l) >= 350 and (b - t) >= 250:
            return {
                "tipo": "FallbackInput",
                "nome": "Digite uma mensagem",
                "x": l + int((r - l) * 0.62),
                "y": b - 34,
            }
    return None


def _garantir_janela_whatsapp_em_foco(hwnd_wa):
    """Garante que o HWND do WhatsApp está realmente em primeiro plano antes de digitar/enviar."""
    if not hwnd_wa or isinstance(hwnd_wa, bool):
        return True
    if janela_em_primeiro_plano(hwnd_wa):
        return True
    return _ativar_hwnd(hwnd_wa)


def _focar_compositor_e_enviar(campo_msg, texto_msg, hwnd_wa=0, retangulo=None):
    """Clica no campo de mensagem validado, confirma que o foco permanece no WhatsApp e só então envia."""
    import pyautogui
    import pyperclip

    if not campo_msg:
        return False, "Campo de mensagem do WhatsApp não localizado. Nenhuma mensagem foi enviada por segurança."

    mx, my = int(campo_msg["x"]), int(campo_msg["y"])
    if retangulo and len(retangulo) == 4:
        l, t, r, b = retangulo
        # Trava espacial: impede digitar acidentalmente na coluna esquerda (barra de busca)
        min_x_chat = l + min(int((r - l) * 0.30), 450)
        if mx < min_x_chat or my < t + int((b - t) * 0.68):
            return False, "Coordenada fora do campo de mensagem do chat. Nenhuma mensagem foi enviada por segurança."

    if not _garantir_janela_whatsapp_em_foco(hwnd_wa):
        return False, "A janela do WhatsApp perdeu o foco antes de digitar. Mensagem não enviada por segurança."

    mover_mouse_real(mx, my, rotulo="JARVIS • Enviando", duration=0.25)
    pyautogui.click(mx, my)
    time.sleep(0.12)

    if not _garantir_janela_whatsapp_em_foco(hwnd_wa):
        return False, "O foco saiu do WhatsApp após clicar no campo de mensagem. Mensagem não enviada por segurança."

    foco_gui = verificar_foco_entrada_gui(bloquear_busca=True)
    if not foco_gui.get("ok", True):
        return False, f"{foco_gui.get('motivo')} Mensagem não enviada por segurança."

    regiao_comp = [max(0, mx - 140), max(0, my - 22), mx + 140, my + 22]
    hash_antes = _hash_tela(regiao_comp)

    pyperclip.copy(texto_msg)
    time.sleep(0.06)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.15)

    if not _garantir_janela_whatsapp_em_foco(hwnd_wa):
        return False, "O foco saiu do WhatsApp antes de confirmar envio. Mensagem não enviada por segurança."

    hash_depois = _hash_tela(regiao_comp)
    if hash_antes and hash_depois and hash_antes == hash_depois:
        return False, "O texto não apareceu no campo de mensagem. Envio cancelado por segurança."

    pyautogui.press("enter")
    return True, ""


def enviar_whatsapp_inteligente(contato="", mensagem="", timeout_busca=4.5, elemento_id=None):
    """Envia mensagem no WhatsApp com foco verificado e cabeçalho exato; devolve a área de transferência do usuário."""
    import pyperclip

    try:
        original = pyperclip.paste()
    except Exception:
        original = None
    try:
        with _jarvis_oculto():
            return _enviar_whatsapp_inteligente_sem_clipboard(contato, mensagem, timeout_busca, elemento_id)
    finally:
        if isinstance(original, str):
            try:
                time.sleep(0.25)  # o WhatsApp lê o clipboard de forma assíncrona após o Ctrl+V
                pyperclip.copy(original)
            except Exception:
                pass


def _enviar_whatsapp_inteligente_sem_clipboard(contato="", mensagem="", timeout_busca=4.5, elemento_id=None):
    """Fluxo real de envio (usa a área de transferência para colar; o invólucro público a restaura)."""
    import pyautogui
    import pyperclip

    nome_contato, texto_msg = separar_contato_e_mensagem(contato, mensagem)
    if not texto_msg:
        return "Informe a mensagem para enviar no WhatsApp. Mensagem não enviada."
    if not str(nome_contato or "").strip():
        # Sem nome não há como conferir o destinatário exato: nunca envia "para quem estiver aberto".
        return "Informe o nome exato do contato do WhatsApp. Mensagem não enviada por segurança."

    # Consulta rápida ao CRM local para resolver apelidos cadastrados (ex.: "Diane" -> "Dayane")
    if nome_contato and elemento_id is None:
        try:
            from core.life_suite import gerenciar_contatos_crm

            res_crm = gerenciar_contatos_crm("resolver_apelido", nome=nome_contato)
            nome_crm = str(res_crm.get("nome_principal") or "").strip()
            if nome_crm and nome_crm.lower() != nome_contato.lower():
                nome_contato = nome_crm
        except Exception:
            pass

    with controle_visual(rotulo="JARVIS • WhatsApp"):
        hwnd_wa = _focar_ou_abrir_whatsapp()

        if elemento_id is not None:
            mapa = obter_mapa_som_atual()
            item_som = mapa.get(int(elemento_id))
            if item_som:
                nome_card = str(item_som.get("nome") or "").strip()
                if nome_contato and _norm(nome_card) != _norm(nome_contato):
                    # Card do Set-of-Mark sem nome ou com nome diferente: nunca clica/envia.
                    return (
                        f"O elemento [{elemento_id}] é '{nome_card or 'sem nome'}', não '{nome_contato}'. "
                        "Mensagem não enviada por segurança."
                    )
                mover_mouse_real(item_som["x"], item_som["y"], rotulo=f"JARVIS • [{elemento_id}]", duration=0.28)
                pyautogui.click(item_som["x"], item_som["y"])
                time.sleep(0.4)
                insp_chat = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")
                hwnd_chat = insp_chat.get("hwnd") or hwnd_wa
                if nome_contato and not _confirmar_cabecalho_conversa(insp_chat, nome_contato, nome_card=nome_card):
                    return (
                        f"Cliquei no elemento [{elemento_id}] ('{nome_card}'), mas o cabeçalho aberto "
                        f"não corresponde a '{nome_contato}'. Mensagem não enviada por segurança."
                    )
                campo_msg = _encontrar_campo_mensagem_whatsapp(
                    insp_chat.get("elementos", []), insp_chat.get("retangulo"), permitir_fallback=True
                )
                ok_envio, erro_envio = _focar_compositor_e_enviar(
                    campo_msg, texto_msg, hwnd_wa=hwnd_chat, retangulo=insp_chat.get("retangulo")
                )
                if not ok_envio:
                    return erro_envio
                return f"Mensagem enviada para '{nome_card}' no WhatsApp (selecionado via Set-of-Mark [{elemento_id}])."

        insp_inicial = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")
        hwnd_atual = insp_inicial.get("hwnd") or hwnd_wa
        ret_inicial = insp_inicial.get("retangulo")

        # Caso 1: conversa com o alvo já aberta. _confirmar_cabecalho_conversa só olha o cabeçalho
        # do painel direito e exige nome exato — nome que aparece só na lista lateral NÃO conta
        # (antes isso fazia enviar para a conversa aberta de outra pessoa).
        cabecalho_ok = _confirmar_cabecalho_conversa(insp_inicial, nome_contato) if nome_contato else False
        if cabecalho_ok or not nome_contato:
            campo_msg = _encontrar_campo_mensagem_whatsapp(
                insp_inicial.get("elementos", []), ret_inicial, permitir_fallback=cabecalho_ok
            )
            if campo_msg:
                ok_envio, erro_envio = _focar_compositor_e_enviar(
                    campo_msg, texto_msg, hwnd_wa=hwnd_atual, retangulo=ret_inicial
                )
                if not ok_envio:
                    return erro_envio
                alvo_txt = nome_contato or "conversa aberta"
                return f"Mensagem enviada para '{alvo_txt}' no WhatsApp (conversa já aberta confirmada)."
            if not nome_contato:
                return "Nenhuma conversa aberta com campo de mensagem visível no WhatsApp. Mensagem não enviada por segurança."

        # Caso 2: contato já visível na lista lateral sem precisar pesquisar
        aval_inicial = _avaliar_candidatos_contato(
            insp_inicial.get("elementos", []), nome_contato, retangulo=ret_inicial
        )
        if aval_inicial["status"] == "ambiguo":
            lista_op = ", ".join(aval_inicial["opcoes"])
            return f"Encontrei mais de um contato parecido ({lista_op}). Diga qual deles antes de enviar. Mensagem não enviada por segurança."
        card_visivel = aval_inicial.get("card")
        card = None
        if card_visivel:
            nome_card_vis = str(card_visivel.get("nome", "")).strip()
            if _norm(nome_card_vis) == _norm(nome_contato):
                card = card_visivel
            elif similaridade_contato(nome_card_vis, nome_contato) >= 0.72:
                # Contato parecido mas não exato: pede confirmação em vez de fingir que enviou
                return (
                    f"Encontrei '{nome_card_vis}' no WhatsApp, mas você pediu '{nome_contato}'. "
                    "Confirma que posso enviar para esse contato? Mensagem não enviada por segurança."
                )

        if card is None:
            # Caso 3: foca a caixa de busca global "Pesquisar ou começar uma nova conversa" na sidebar.
            # NUNCA usar Ctrl+F: no WhatsApp Web/Desktop (app aparece como [DocumentControl] na UIA) isso
            # abre a busca DENTRO da conversa aberta. O atalho correto do WhatsApp Web/Desktop é Ctrl+Alt+/.
            if not _garantir_janela_whatsapp_em_foco(hwnd_atual):
                return "Não consegui manter o WhatsApp em primeiro plano para buscar o contato. Mensagem não enviada por segurança."
            campo_busca = _encontrar_campo_busca_whatsapp(insp_inicial.get("elementos", []), retangulo=ret_inicial)
            if campo_busca:
                bx, by = int(campo_busca["x"]), int(campo_busca["y"])
                mover_mouse_real(bx, by, rotulo="JARVIS • Buscar", duration=0.25)
                pyautogui.click(bx, by)
                time.sleep(0.15)
            else:
                pyautogui.hotkey("ctrl", "alt", "/")
                time.sleep(0.25)

            # Confirmação visual: se o foco não está comprovadamente na busca da sidebar, usa o
            # último recurso geométrico (canto superior esquerdo) em vez de digitar às cegas na conversa aberta.
            if not _busca_whatsapp_focada(ret_inicial):
                insp_foco = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")
                campo_confirmado = _encontrar_campo_busca_whatsapp(
                    insp_foco.get("elementos", []), retangulo=insp_foco.get("retangulo") or ret_inicial
                )
                if not campo_confirmado and ret_inicial and len(ret_inicial) == 4 and (ret_inicial[2] - ret_inicial[0]) >= 350:
                    l, t, r, b = ret_inicial
                    # Nunca chutar coordenada cega: ancora no título "Conversas" (ou equivalente) e
                    # clica uma linha ABAIXO dele, onde fica a caixa "Pesquisar ou começar uma nova
                    # conversa" — clicar direto no título só seleciona o texto azul, sem focar busca.
                    cabecalho = None
                    for el in insp_foco.get("elementos", []):
                        nome_norm = _norm(el.get("nome", ""))
                        if nome_norm in ("conversas", "chats") and el.get("x", 0) <= l + _largura_sidebar_whatsapp(r - l) and el.get("y", 0) <= t + 120:
                            cabecalho = el
                            break
                    # A caixa de busca fica ACIMA da fileira de filtros (Tudo / Não lidas / Favoritas):
                    # nunca clicar abaixo dela, senão ativa o filtro "Não lidas".
                    filtros = _filtros_sidebar_whatsapp(insp_foco.get("elementos", []), ret_inicial)
                    filtro_y = min((int(f["y"]) for f in filtros), default=None)
                    if cabecalho:
                        bx2 = int(cabecalho["x"])
                        by2 = int(cabecalho["y"]) + 28
                        if filtro_y is not None:
                            by2 = max(int(cabecalho["y"]) + 14, filtro_y - 44)
                    else:
                        bx2 = l + min(int((r - l) * 0.18), 220)
                        by2 = t + min(int((b - t) * 0.20), 190)
                        if filtro_y is not None:
                            by2 = min(by2, filtro_y - 44)
                    if filtro_y is not None:
                        by2 = min(by2, filtro_y - 30)  # trava dura: sempre acima do filtro
                    mover_mouse_real(bx2, by2, rotulo="JARVIS • Buscar", duration=0.25)
                    pyautogui.click(bx2, by2)
                    time.sleep(0.15)
                    # Confirma que o clique focou mesmo a busca (e não o título selecionado em azul).
                    if not _busca_whatsapp_focada(ret_inicial):
                        pyautogui.hotkey("ctrl", "alt", "/")
                        time.sleep(0.2)

            # Trava dura: sem confirmação POSITIVA do foco na busca, Ctrl+A/Backspace apagaria o
            # rascunho da conversa aberta e colaria o nome do contato no compositor dela.
            if not _busca_whatsapp_focada(ret_inicial):
                return (
                    "Não consegui confirmar o foco na caixa de busca do WhatsApp. "
                    "Nenhuma mensagem foi enviada por segurança."
                )

            # Filtro "Não lidas"/"Favoritas" ativo restringe a busca: volta para "Tudo" antes de pesquisar.
            if _busca_em_filtro(obter_controle_focado()):
                insp_filtro = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")
                chip_tudo = next(
                    (f for f in _filtros_sidebar_whatsapp(insp_filtro.get("elementos", []), insp_filtro.get("retangulo") or ret_inicial)
                     if _norm(f.get("nome", "")) == "tudo"),
                    None,
                )
                if chip_tudo:
                    mover_mouse_real(int(chip_tudo["x"]), int(chip_tudo["y"]), rotulo="JARVIS • Filtro Tudo", duration=0.2)
                    pyautogui.click(int(chip_tudo["x"]), int(chip_tudo["y"]))
                    time.sleep(0.3)
                    pyautogui.hotkey("ctrl", "alt", "/")
                    time.sleep(0.25)
                if not _busca_whatsapp_focada(ret_inicial) or _busca_em_filtro(obter_controle_focado()):
                    return (
                        "A busca do WhatsApp está restrita a um filtro (Não lidas/Favoritas) e não consegui voltar para 'Tudo'. "
                        "Nenhuma mensagem foi enviada por segurança."
                    )

            pyautogui.hotkey("ctrl", "a")
            pyautogui.press("backspace")
            pyperclip.copy(nome_contato)
            time.sleep(0.06)
            pyautogui.hotkey("ctrl", "v")

            card = None
            fim = time.monotonic() + float(timeout_busca)
            tentativas_busca = 0
            while tentativas_busca < 2 or time.monotonic() < fim:
                time.sleep(0.55 if tentativas_busca == 0 else 0.45)
                tentativas_busca += 1
                _garantir_janela_whatsapp_em_foco(hwnd_atual)
                insp_busca = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")
                aval_busca = _avaliar_candidatos_contato(
                    insp_busca.get("elementos", []),
                    nome_contato,
                    retangulo=insp_busca.get("retangulo"),
                )
                if aval_busca["status"] == "ambiguo":
                    lista_op = ", ".join(aval_busca["opcoes"])
                    return f"Encontrei mais de um contato parecido ({lista_op}). Diga qual deles antes de enviar. Mensagem não enviada por segurança."
                card = aval_busca.get("card")
                if card:
                    break
                if tentativas_busca >= 5:
                    break

        if not card:
            return (
                f"Não encontrei o contato '{nome_contato}' nos resultados do WhatsApp. "
                "Nenhuma mensagem foi enviada por segurança."
            )

        cx, cy = int(card["x"]), int(card["y"])
        nome_card = str(card.get("nome") or "").strip()  # card sem nome NUNCA conta como match
        if not nome_card or _norm(nome_card) != _norm(nome_contato):
            # Contato encontrado por busca mas não é match exato: pede confirmação em vez de fingir que enviou
            return (
                f"Encontrei '{nome_card}' no WhatsApp, mas você pediu '{nome_contato}'. "
                "Confirma que posso enviar para esse contato? Mensagem não enviada por segurança."
            )
        if not _garantir_janela_whatsapp_em_foco(hwnd_atual):
            return "O WhatsApp perdeu o foco antes de abrir a conversa. Mensagem não enviada por segurança."
        mover_mouse_real(cx, cy, rotulo=f"JARVIS • {nome_card[:16]}", duration=0.28)
        pyautogui.click(cx, cy)
        time.sleep(0.4)

        insp_chat = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")
        hwnd_chat = insp_chat.get("hwnd") or hwnd_atual
        if not _confirmar_cabecalho_conversa(insp_chat, nome_contato, nome_card=nome_card):
            return (
                f"Cliquei em '{nome_card}', mas não consegui confirmar "
                f"o cabeçalho da conversa com '{nome_contato}'. Mensagem não enviada por segurança."
            )

        campo_msg = _encontrar_campo_mensagem_whatsapp(
            insp_chat.get("elementos", []), insp_chat.get("retangulo"), permitir_fallback=True
        )
        ok_envio, erro_envio = _focar_compositor_e_enviar(
            campo_msg, texto_msg, hwnd_wa=hwnd_chat, retangulo=insp_chat.get("retangulo")
        )
        if not ok_envio:
            return erro_envio
        return f"Mensagem enviada para '{nome_card}' no WhatsApp (conversa confirmada)."




def _extrair_mensagens_painel_whatsapp(inspecao):
    """Extrai contato do cabeçalho e últimas mensagens visíveis apenas do painel direito do chat (sem sidebar/timestamps)."""
    elementos = inspecao.get("elementos", [])
    ret = inspecao.get("retangulo")
    if ret and len(ret) == 4:
        l, t, r, b = ret
        largura = max(1, r - l)
        altura = max(1, b - t)
        min_x = l + min(int(largura * 0.34), 460)
        cab_y = t + max(150, int(altura * 0.18))
        comp_y = t + int(altura * 0.88)
    else:
        min_x, cab_y, comp_y = 320, 150, 900

    re_hora = re.compile(r"^\d{1,2}[:.]?\d{2}$")
    ignorar = {"digite uma mensagem", "type a message", "hoje", "ontem", "online", "digitando..."}
    cabecalho = ""
    mensagens = []

    for el in sorted(elementos, key=lambda e: (int(e.get("y", 0)), int(e.get("x", 0)))):
        x, y = int(el.get("x", 0)), int(el.get("y", 0))
        txt = str(el.get("nome", "") or "").strip()
        if x < min_x or not txt or len(txt) < 2:
            continue
        low = _norm(txt)
        if low in ignorar or re_hora.fullmatch(txt):
            continue
        if y <= cab_y:
            if not cabecalho and low not in ROTULOS_IGNORADOS_WHATSAPP:
                cabecalho = txt
        elif y < comp_y:
            if not mensagens or mensagens[-1] != txt:
                mensagens.append(txt)

    return cabecalho, mensagens[-10:]


def ler_conversa_whatsapp(contato=""):
    """Lê o contato aberto e as últimas mensagens visíveis no WhatsApp para gerar resposta/reação contextual."""
    import pyautogui

    nome_contato = str(contato or "").strip()
    with _jarvis_oculto(), controle_visual(rotulo="JARVIS • Lendo WhatsApp"):
        hwnd_wa = _focar_ou_abrir_whatsapp()
        insp = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")
        if nome_contato and not _confirmar_cabecalho_conversa(insp, nome_contato):
            aval = _avaliar_candidatos_contato(insp.get("elementos", []), nome_contato, retangulo=insp.get("retangulo"))
            if aval["status"] == "ambiguo":
                opcoes = ", ".join(aval["opcoes"])
                return f"Encontrei mais de um contato parecido ({opcoes}). Diga qual deles deseja ler."
            card = aval.get("card")
            if card and _garantir_janela_whatsapp_em_foco(hwnd_wa):
                mover_mouse_real(int(card["x"]), int(card["y"]), rotulo=f"JARVIS • {nome_contato[:16]}", duration=0.25)
                pyautogui.click(int(card["x"]), int(card["y"]))
                time.sleep(0.4)
                insp = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")

        cabecalho, msgs = _extrair_mensagens_painel_whatsapp(insp)
        alvo = cabecalho or nome_contato or "conversa ativa"
        if not msgs:
            return f"Conversa ativa no WhatsApp com '{alvo}', mas não encontrei mensagens legíveis na tela."
        lista = "\n".join(f"- {m}" for m in msgs)
        return f"Conversa ativa no WhatsApp com '{alvo}'. Últimas mensagens visíveis:\n{lista}"


def enviar_whatsapp(contato="", mensagem="", elemento_id=None):
    return enviar_whatsapp_inteligente(contato=contato, mensagem=mensagem, elemento_id=elemento_id)

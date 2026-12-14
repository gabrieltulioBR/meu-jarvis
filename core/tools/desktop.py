"""Automação desktop: mouse real, teclado, Mozilla Firefox (UIA + Marionette) e WhatsApp inteligente."""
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

from core.overlay import controle_visual
from core.tools.vision_uia import (
    _bate_contato,
    _norm,
    formatar_inspecao_texto,
    inspecionar_janela_ativa,
    interagir_elemento_ui,
    localizar_janela_app,
    mover_mouse_real,
    obter_janela_real_usuario,
    obter_mapa_som_atual,
    similaridade_contato,
)

SW_RESTORE = 9
ROTULOS_IGNORADOS_WHATSAPP = {
    "conversas", "chats", "contatos", "mensagens", "pesquisar", "resultados",
    "arquivadas", "todas", "nao lidas", "favoritas", "grupos", "status",
    "chamadas", "comunidades", "configuracoes", "whatsapp", "nova conversa",
}


def _ativar_hwnd(hwnd):
    if not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        if user32.IsIconic(int(hwnd)):
            user32.ShowWindow(int(hwnd), SW_RESTORE)
            time.sleep(0.15)
        user32.SetForegroundWindow(int(hwnd))
        time.sleep(0.2)
        return True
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
    termo = (titulo or "").strip()
    if not termo:
        return "Informe o título da janela para focar."
    with controle_visual(rotulo=f"JARVIS • {termo[:18]}"):
        direta = localizar_janela_app(termo)
        if direta and direta.get("hwnd"):
            _ativar_hwnd(direta["hwnd"])
            return f"Janela '{direta['titulo']}' focada."

        import pygetwindow as gw

        janelas = gw.getWindowsWithTitle(termo)
        if not janelas:
            alvo = termo.lower()
            janelas = [w for w in gw.getAllWindows() if alvo in (w.title or "").lower()]
        if not janelas:
            return f"Janela '{termo}' não encontrada."
        win = janelas[0]
        try:
            if getattr(win, "isMinimized", False):
                win.restore()
                time.sleep(0.15)
            win.activate()
        except Exception:
            pass
        return f"Janela '{win.title}' focada."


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
    vk, n = mapa.get(acao, (0xB3, 1))
    _apertar_tecla(vk, n)
    return f"Ação '{acao}' executada."


def _abrir_via_startapps(nome_app):
    termo = re.sub(r"[\x00-\x1f*?\[\]`$'\";|&<>(){}]", "", str(nome_app or "")).strip()
    if not termo:
        return None
    ps = (
        "$t = $env:JARVIS_APP_SEARCH; "
        "Get-StartApps | Where-Object { $_.Name -like ('*' + $t + '*') } "
        "| Select-Object -First 1 Name, AppID | ConvertTo-Json"
    )
    env = {**os.environ, "JARVIS_APP_SEARCH": termo}
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, text=True, timeout=10, env=env,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    saida = (res.stdout or "").strip()
    if saida:
        try:
            app = json.loads(saida)
            if isinstance(app, list):
                app = app[0]
            app_id = str(app.get("AppID") or "").strip()
            app_nome = app.get("Name")
            if app_id and not re.search(r"[\x00-\x1f\"'`|&;<>]", app_id):
                subprocess.Popen(
                    ["explorer.exe", f"shell:AppsFolder\\{app_id}"],
                    shell=False,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                return f"'{app_nome}' aberto com sucesso."
        except Exception:
            pass
    return None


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


def abrir_app(alvo, tipo="app"):
    alvo = str(alvo or "").strip()
    if tipo == "youtube":
        os.startfile(f"https://www.youtube.com/results?search_query={urllib.parse.quote(alvo)}")
        return f"Pesquisa '{alvo}' aberta no YouTube."
    if tipo == "google":
        os.startfile(f"https://www.google.com/search?q={urllib.parse.quote(alvo)}")
        return f"Pesquisa '{alvo}' aberta no Google."
    if tipo == "whatsapp_ligar":
        nums = re.sub(r"\D", "", alvo)
        if len(nums) >= 8:
            os.startfile(f"https://wa.me/55{nums}")
            return f"Abrindo WhatsApp para {nums}."
        os.startfile("whatsapp:")
        return "WhatsApp aberto."

    chave = alvo.lower()
    if chave in ("firefox", "mozilla firefox", "navegador"):
        ff = _caminho_firefox()
        if ff:
            subprocess.Popen([ff], shell=False)
            return "Mozilla Firefox aberto."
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
    mapa_uri = {
        "spotify": "spotify:",
        "discord": "discord:",
        "whatsapp": "whatsapp:",
        "youtube": "https://youtube.com",
        "github": "https://github.com",
    }
    if chave in mapa_exec:
        subprocess.Popen(mapa_exec[chave], shell=False)
        return f"'{alvo}' aberto."
    if chave in mapa_uri:
        os.startfile(mapa_uri[chave])
        return f"'{alvo}' aberto."
    parsed = urllib.parse.urlparse(alvo)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        os.startfile(alvo)
        return f"Site '{alvo}' aberto."

    res_uwp = _abrir_via_startapps(alvo)
    if res_uwp:
        return res_uwp
    atalho = _procurar_atalho_windows(alvo)
    if atalho:
        os.startfile(atalho)
        return f"'{os.path.basename(atalho)}' aberto com sucesso."
    return f"Não encontrei '{alvo}' instalado no Windows."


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
        return True

    try:
        os.startfile("whatsapp:")
        time.sleep(1.8)
        direta = localizar_janela_app("WhatsApp")
        if direta and direta.get("hwnd"):
            _ativar_hwnd(direta["hwnd"])
            return True
    except OSError:
        pass

    # Fallback: WhatsApp Web no Firefox do usuário
    controlar_navegador("abrir_url", alvo="https://web.whatsapp.com")
    time.sleep(2.5)
    return True


def _encontrar_campo_busca_whatsapp(elementos, retangulo=None):
    pistas = ("pesquis", "search", "procur", "buscar", "nova conversa")
    for el in elementos:
        if el.get("tipo") in ("EditControl", "OCRText"):
            txt = _norm(f"{el.get('nome', '')} {el.get('automation_id', '')}")
            if any(p in txt for p in pistas):
                if retangulo and len(retangulo) == 4:
                    l, t, r, b = retangulo
                    if el.get("x", 0) <= l + int((r - l) * 0.45) and el.get("y", 0) <= t + int((b - t) * 0.25):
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
    # Exclui barra superior e caixa de busca (topo ~20% da janela) para clicar apenas nos cards da lista
    min_y = t + max(110, int(altura * 0.20))
    return el.get("x", 0) <= l + int(largura * 0.45) and el.get("y", 0) >= min_y


def _eh_subtitulo_grupo(nome):
    n = _norm(nome)
    return "esta no grupo" in n or "is in the group" in n or "stc grupo" in n


def _encontrar_card_contato(elementos, contato, retangulo=None):
    tipos_card = ("ListItemControl", "GroupControl", "ButtonControl", "TextControl", "OCRText")
    prioridade = {"ListItemControl": 4, "GroupControl": 3, "ButtonControl": 2, "OCRText": 1, "TextControl": 0}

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

    melhor = None
    melhor_chave = (0.0, -1, 0)
    for el in base_busca:
        score = similaridade_contato(el.get("nome", ""), contato)
        if score >= 0.72:
            # Desempata por tipo e prefere o resultado mais alto (primeiro card sob Conversas)
            chave = (round(score, 3), prioridade.get(el.get("tipo"), 0), -int(el.get("y", 0)))
            if chave > melhor_chave:
                melhor_chave = chave
                melhor = el
    if melhor:
        return melhor

    itens_unicos = [
        el for el in candidatos_esq
        if el.get("tipo") in ("ListItemControl", "GroupControl")
        and len(_norm(el.get("nome", ""))) >= 2
    ]
    cards_distintos = []
    for el in sorted(itens_unicos, key=lambda e: e.get("y", 0)):
        if not any(abs(el.get("y", 0) - c.get("y", 0)) < 24 for c in cards_distintos):
            cards_distintos.append(el)
    if len(cards_distintos) == 1:
        return cards_distintos[0]
    return None


def _confirmar_cabecalho_conversa(inspecao, contato, nome_card=None):
    elementos = inspecao.get("elementos", [])
    ret = inspecao.get("retangulo")
    alvos = [a for a in (contato, nome_card) if a]
    if not alvos:
        return True

    def _confere(nome_el):
        if _eh_subtitulo_grupo(nome_el):
            return False
        return any(_bate_contato(nome_el, a, limiar=0.72) for a in alvos)

    tipos_cab = ("TextControl", "ButtonControl", "GroupControl", "ListItemControl", "OCRText")
    if ret and len(ret) == 4:
        l, t, r, b = ret
        largura = max(1, r - l)
        altura = max(1, b - t)
        # Painel direito (cabeçalho da conversa aberta): x > 32% da largura, y nos 18% superiores
        limite_x = l + int(largura * 0.32)
        limite_y = t + max(130, int(altura * 0.18))
        for el in elementos:
            if el.get("tipo") in tipos_cab:
                if el.get("x", 0) >= limite_x and el.get("y", 0) <= limite_y:
                    if _confere(el.get("nome", "")):
                        return True
    for el in elementos:
        if el.get("tipo") in ("TextControl", "ButtonControl", "GroupControl") and _confere(el.get("nome", "")):
            return True
    return False


def _encontrar_campo_mensagem_whatsapp(elementos, retangulo=None):
    pistas = ("mensagem", "message", "digite", "type a message", "escreva")
    for el in elementos:
        if el.get("tipo") in ("EditControl", "OCRText"):
            txt = _norm(f"{el.get('nome', '')} {el.get('automation_id', '')}")
            if any(p in txt for p in pistas):
                if retangulo and len(retangulo) == 4:
                    l, t, r, b = retangulo
                    # Campo de mensagem fica na metade direita e parte inferior da janela
                    if el.get("x", 0) >= l + int((r - l) * 0.30) and el.get("y", 0) >= t + int((b - t) * 0.72):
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
    # Fallback geométrico seguro para WhatsApp WebView2 (barra inferior direita de digitação)
    if retangulo and len(retangulo) == 4:
        l, t, r, b = retangulo
        if (r - l) >= 350 and (b - t) >= 250:
            return {
                "tipo": "FallbackInput",
                "nome": "Digite uma mensagem",
                "x": l + int((r - l) * 0.62),
                "y": b - 34,
            }
    return None


def enviar_whatsapp_inteligente(contato="", mensagem="", timeout_busca=3.0, elemento_id=None):
    """Envia mensagem no WhatsApp usando EnumWindows (WhatsApp.exe), Set-of-Mark e correspondência fonética."""
    import pyautogui
    import pyperclip

    nome_contato, texto_msg = separar_contato_e_mensagem(contato, mensagem)
    if not texto_msg:
        return "Informe a mensagem para enviar no WhatsApp."

    with controle_visual(rotulo="JARVIS • WhatsApp"):
        _focar_ou_abrir_whatsapp()

        if elemento_id is not None:
            mapa = obter_mapa_som_atual()
            item_som = mapa.get(int(elemento_id))
            if item_som:
                nome_card = (item_som.get("nome") or nome_contato or f"#{elemento_id}").strip()
                mover_mouse_real(item_som["x"], item_som["y"], rotulo=f"JARVIS • [{elemento_id}]", duration=0.35)
                pyautogui.click(item_som["x"], item_som["y"])
                time.sleep(0.45)
                insp_chat = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")
                campo_msg = _encontrar_campo_mensagem_whatsapp(
                    insp_chat.get("elementos", []), insp_chat.get("retangulo")
                )
                if campo_msg:
                    mover_mouse_real(campo_msg["x"], campo_msg["y"], rotulo="JARVIS • Enviando", duration=0.35)
                    pyautogui.click(campo_msg["x"], campo_msg["y"])
                    time.sleep(0.1)
                pyperclip.copy(texto_msg)
                time.sleep(0.06)
                pyautogui.hotkey("ctrl", "v")
                time.sleep(0.12)
                pyautogui.press("enter")
                return f"Mensagem enviada para '{nome_card}' no WhatsApp (selecionado via Set-of-Mark [{elemento_id}])."

        insp_inicial = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")

        if not nome_contato or _confirmar_cabecalho_conversa(insp_inicial, nome_contato):
            campo_msg = _encontrar_campo_mensagem_whatsapp(
                insp_inicial.get("elementos", []), insp_inicial.get("retangulo")
            )
            if campo_msg:
                mover_mouse_real(campo_msg["x"], campo_msg["y"], rotulo="JARVIS • Enviando", duration=0.35)
                pyautogui.click(campo_msg["x"], campo_msg["y"])
                time.sleep(0.1)
                pyperclip.copy(texto_msg)
                time.sleep(0.06)
                pyautogui.hotkey("ctrl", "v")
                time.sleep(0.12)
                pyautogui.press("enter")
                alvo_txt = nome_contato or "conversa aberta"
                return f"Mensagem enviada para '{alvo_txt}' no WhatsApp (conversa já aberta confirmada)."

        card_visivel = _encontrar_card_contato(
            insp_inicial.get("elementos", []), nome_contato, retangulo=insp_inicial.get("retangulo")
        )
        if card_visivel and similaridade_contato(card_visivel.get("nome", ""), nome_contato) >= 0.72:
            card = card_visivel
        else:
            campo_busca = _encontrar_campo_busca_whatsapp(insp_inicial.get("elementos", []), retangulo=insp_inicial.get("retangulo"))
            if campo_busca:
                bx, by = int(campo_busca["x"]), int(campo_busca["y"])
                mover_mouse_real(bx, by, rotulo="JARVIS • Buscar", duration=0.35)
                pyautogui.click(bx, by)
                time.sleep(0.15)
            else:
                pyautogui.hotkey("ctrl", "f")
                time.sleep(0.25)

            pyautogui.hotkey("ctrl", "a")
            pyperclip.copy(nome_contato)
            time.sleep(0.06)
            pyautogui.hotkey("ctrl", "v")

            card = None
            fim = time.monotonic() + float(timeout_busca)
            while time.monotonic() < fim:
                time.sleep(0.45)
                insp_busca = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")
                card = _encontrar_card_contato(
                    insp_busca.get("elementos", []),
                    nome_contato,
                    retangulo=insp_busca.get("retangulo"),
                )
                if card:
                    break

        if not card:
            return (
                f"Não encontrei o contato '{nome_contato}' nos resultados do WhatsApp "
                "via UI Automation. Nenhuma mensagem foi enviada por segurança."
            )

        cx, cy = int(card["x"]), int(card["y"])
        nome_card = (card.get("nome") or nome_contato).strip()
        mover_mouse_real(cx, cy, rotulo=f"JARVIS • {nome_card[:16]}", duration=0.35)
        pyautogui.click(cx, cy)
        time.sleep(0.45)

        insp_chat = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False, app_alvo="WhatsApp")
        if not _confirmar_cabecalho_conversa(insp_chat, nome_contato, nome_card=nome_card):
            return (
                f"Cliquei em '{nome_card}', mas não consegui confirmar "
                f"o cabeçalho da conversa com '{nome_contato}'. Mensagem não enviada por segurança."
            )

        campo_msg = _encontrar_campo_mensagem_whatsapp(
            insp_chat.get("elementos", []), insp_chat.get("retangulo")
        )
        if campo_msg:
            mx, my = int(campo_msg["x"]), int(campo_msg["y"])
            mover_mouse_real(mx, my, rotulo="JARVIS • Enviando", duration=0.35)
            pyautogui.click(mx, my)
            time.sleep(0.1)

        pyperclip.copy(texto_msg)
        time.sleep(0.06)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.12)
        pyautogui.press("enter")
        return f"Mensagem enviada para '{nome_card}' no WhatsApp (conversa confirmada)."


def enviar_whatsapp(contato="", mensagem="", elemento_id=None):
    return enviar_whatsapp_inteligente(contato=contato, mensagem=mensagem, elemento_id=elemento_id)

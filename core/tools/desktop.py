"""Automação desktop: mouse real, teclado, janelas, navegador CDP/DOM e WhatsApp inteligente."""
import asyncio
import ctypes
import glob
import json
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.request

from core.overlay import controle_visual, overlay
from core.tools.vision_uia import (
    _bate_contato,
    _norm,
    clicar_elemento_id,
    formatar_inspecao_texto,
    inspecionar_janela_ativa,
    interagir_elemento_ui,
    mover_mouse_real,
    obter_mapa_som_atual,
    similaridade_contato,
)

ROTULOS_IGNORADOS_WHATSAPP = {
    "conversas", "chats", "contatos", "mensagens", "pesquisar", "resultados",
    "arquivadas", "todas", "nao lidas", "favoritas", "grupos", "status",
    "chamadas", "comunidades", "configuracoes", "whatsapp", "nova conversa",
}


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
    import pygetwindow as gw

    termo = (titulo or "").strip()
    if not termo:
        return "Informe o título da janela para focar."
    with controle_visual(rotulo=f"JARVIS • {termo[:18]}"):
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
        "navegador": "https://google.com",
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


# --- Navegador Inteligente (CDP porta 9222 + fallback UIA DOM Mode) ---

def _consultar_abas_cdp(porta=9222, timeout=0.45):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(porta)}/json", timeout=timeout) as resp:
            itens = json.loads(resp.read().decode("utf-8", errors="ignore"))
        return [t for t in itens if isinstance(t, dict) and t.get("type") == "page"]
    except Exception:
        return []


async def _avaliar_js_cdp(ws_url, expressao):
    import websockets

    async with websockets.connect(ws_url, open_timeout=1.5, close_timeout=1.0) as ws:
        payload = {
            "id": 1,
            "method": "Runtime.evaluate",
            "params": {"expression": expressao, "returnByValue": True},
        }
        await ws.send(json.dumps(payload))
        bruto = await asyncio.wait_for(ws.recv(), timeout=3.0)
        dados = json.loads(bruto)
        return dados.get("result", {}).get("result", {}).get("value")


def controlar_navegador(acao="ler_pagina", alvo="", texto="", porta_cdp=9222):
    """Conecta ao navegador existente via CDP (porta 9222) ou usa modo DOM via UIA sem abrir processos pesados."""
    acao_norm = (acao or "ler_pagina").strip().lower()
    abas = _consultar_abas_cdp(porta=porta_cdp)

    if abas:
        if acao_norm == "listar_abas":
            linhas = [f"{i}. {a.get('title', 'Sem título')} -> {a.get('url', '')}" for i, a in enumerate(abas[:10], 1)]
            return "Abas abertas via CDP:\n" + "\n".join(linhas)

        aba = abas[0]
        if alvo and acao_norm in ("ler_pagina", "focar_aba"):
            for cand in abas:
                if _norm(alvo) in _norm(f"{cand.get('title', '')} {cand.get('url', '')}"):
                    aba = cand
                    break

        ws_url = aba.get("webSocketDebuggerUrl")
        if ws_url:
            try:
                if acao_norm == "ler_pagina":
                    js = (
                        "(() => ({titulo: document.title, url: location.href, "
                        "texto: (document.body.innerText || '').slice(0, 2200), "
                        "links: Array.from(document.querySelectorAll('a,button')).slice(0,25)"
                        ".map(e => (e.innerText||'').trim()).filter(Boolean)}))()"
                    )
                    res = asyncio.run(_avaliar_js_cdp(ws_url, js)) or {}
                    links = ", ".join(res.get("links", [])[:12])
                    return (
                        f"Página CDP: {res.get('titulo', aba.get('title', ''))} ({res.get('url', '')})\n"
                        f"Links/botões: {links}\n"
                        f"Conteúdo:\n{str(res.get('texto', ''))[:1600]}"
                    )
                if acao_norm == "clicar_link" and alvo:
                    js = (
                        f"(() => {{ const q = {json.dumps(alvo.lower())}; "
                        "const el = Array.from(document.querySelectorAll('a,button,[role=button]'))"
                        ".find(e => (e.innerText||'').toLowerCase().includes(q)); "
                        "if (!el) return 'nao_encontrado'; el.click(); return el.innerText.trim() || 'ok'; })()"
                    )
                    res = asyncio.run(_avaliar_js_cdp(ws_url, js))
                    return f"Clique DOM em '{res}'." if res != "nao_encontrado" else f"Link '{alvo}' não encontrado no DOM."
                if acao_norm == "preencher" and alvo:
                    js = (
                        f"(() => {{ const q = {json.dumps(alvo.lower())}; const val = {json.dumps(str(texto))}; "
                        "const el = Array.from(document.querySelectorAll('input,textarea,[contenteditable=true]'))"
                        ".find(e => ((e.placeholder||'')+' '+(e.name||'')+' '+(e.ariaLabel||'')).toLowerCase().includes(q)); "
                        "if (!el) return 'nao_encontrado'; el.focus(); el.value = val; "
                        "el.dispatchEvent(new Event('input', {bubbles:true})); return 'ok'; })()"
                    )
                    res = asyncio.run(_avaliar_js_cdp(ws_url, js))
                    return f"Campo '{alvo}' preenchido via DOM." if res == "ok" else f"Campo '{alvo}' não encontrado no DOM."
            except Exception:
                pass

    # Fallback leve sem CDP: modo DOM via UIA + Set-of-Mark na janela real do navegador
    if acao_norm in ("ler_pagina", "listar_abas"):
        insp = inspecionar_janela_ativa(incluir_screenshot=True, set_of_mark=True, use_dom=True)
        insp["texto"] = formatar_inspecao_texto(insp)
        return insp
    if acao_norm == "clicar_link" and alvo:
        return interagir_elemento_ui(alvo, acao="clicar")
    if acao_norm == "preencher" and alvo:
        return interagir_elemento_ui(alvo, acao="digitar", texto=texto)
    return f"Ação de navegador '{acao}' concluída via UIA."


# --- WhatsApp Inteligente (Set-of-Mark + Correspondência Fonética) ---

def _focar_ou_abrir_whatsapp():
    import pygetwindow as gw

    def _achar():
        janelas = gw.getWindowsWithTitle("WhatsApp")
        if not janelas:
            janelas = [w for w in gw.getAllWindows() if "whatsapp" in (w.title or "").lower()]
        return janelas[0] if janelas else None

    win = _achar()
    if not win:
        try:
            os.startfile("whatsapp:")
            time.sleep(1.8)
            win = _achar()
        except OSError:
            win = None
    if not win:
        os.startfile("https://web.whatsapp.com")
        time.sleep(2.5)
        win = _achar()
    if win:
        try:
            if getattr(win, "isMinimized", False):
                win.restore()
                time.sleep(0.15)
            win.activate()
            time.sleep(0.25)
            return True
        except Exception:
            return True
    return False


def _encontrar_campo_busca_whatsapp(elementos):
    pistas = ("pesquis", "search", "procur", "buscar", "nova conversa")
    for el in elementos:
        if el.get("tipo") == "EditControl":
            txt = _norm(f"{el.get('nome', '')} {el.get('automation_id', '')}")
            if any(p in txt for p in pistas):
                return el
    return None


def _eh_coluna_esquerda(el, retangulo):
    if not retangulo or len(retangulo) != 4:
        return True
    l, t, r, b = retangulo
    largura = max(1, r - l)
    return el.get("x", 0) <= l + int(largura * 0.45) and el.get("y", 0) >= t + 110


def _encontrar_card_contato(elementos, contato, retangulo=None):
    tipos_card = ("ListItemControl", "GroupControl", "ButtonControl", "TextControl")
    prioridade = {"ListItemControl": 3, "GroupControl": 2, "ButtonControl": 1, "TextControl": 0}

    candidatos_esq = [
        el for el in elementos
        if el.get("tipo") in tipos_card
        and _eh_coluna_esquerda(el, retangulo)
        and _norm(el.get("nome", ""))
        and _norm(el.get("nome", "")) not in ROTULOS_IGNORADOS_WHATSAPP
    ]
    base_busca = candidatos_esq or [
        el for el in elementos
        if el.get("tipo") in tipos_card
        and _norm(el.get("nome", ""))
        and _norm(el.get("nome", "")) not in ROTULOS_IGNORADOS_WHATSAPP
    ]

    melhor = None
    melhor_chave = (0.0, -1)
    for el in base_busca:
        score = similaridade_contato(el.get("nome", ""), contato)
        if score >= 0.72:
            chave = (score, prioridade.get(el.get("tipo"), 0))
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
        return any(_bate_contato(nome_el, a, limiar=0.72) for a in alvos)

    if ret and len(ret) == 4:
        l, t, r, b = ret
        largura = max(1, r - l)
        limite_x = l + int(largura * 0.24)
        limite_y = t + 200
        for el in elementos:
            if el.get("tipo") in ("TextControl", "ButtonControl", "GroupControl", "ListItemControl"):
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
        if el.get("tipo") == "EditControl":
            txt = _norm(f"{el.get('nome', '')} {el.get('automation_id', '')}")
            if any(p in txt for p in pistas):
                return el
    edits = [e for e in elementos if e.get("tipo") == "EditControl"]
    if edits:
        if retangulo and len(retangulo) == 4:
            meio_x = retangulo[0] + (retangulo[2] - retangulo[0]) * 0.3
            edits_dir = [e for e in edits if e.get("x", 0) >= meio_x]
            if edits_dir:
                return max(edits_dir, key=lambda e: e.get("y", 0))
        return max(edits, key=lambda e: e.get("y", 0))
    return None


def enviar_whatsapp_inteligente(contato="", mensagem="", timeout_busca=3.0, elemento_id=None):
    """Envia mensagem no WhatsApp usando Set-of-Mark (elemento_id/contato visível) ou busca fonética."""
    import pyautogui
    import pyperclip

    nome_contato = str(contato or "").strip()
    texto_msg = str(mensagem or "").strip()
    if not texto_msg:
        return "Informe a mensagem para enviar no WhatsApp."

    with controle_visual(rotulo="JARVIS • WhatsApp"):
        _focar_ou_abrir_whatsapp()

        # Caminho 1: Clique direto via ID Set-of-Mark [id] já visto na tela
        if elemento_id is not None:
            mapa = obter_mapa_som_atual()
            item_som = mapa.get(int(elemento_id))
            if item_som:
                nome_card = (item_som.get("nome") or nome_contato or f"#{elemento_id}").strip()
                mover_mouse_real(item_som["x"], item_som["y"], rotulo=f"JARVIS • [{elemento_id}]", duration=0.35)
                pyautogui.click(item_som["x"], item_som["y"])
                time.sleep(0.45)
                insp_chat = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False)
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

        insp_inicial = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False)

        # Caminho 2: Conversa já aberta na tela (sem contato especificado ou já batendo com o cabeçalho)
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

        # Caminho 3: Contato já visível na coluna esquerda sem precisar redigitar na busca
        card_visivel = _encontrar_card_contato(
            insp_inicial.get("elementos", []), nome_contato, retangulo=insp_inicial.get("retangulo")
        )
        if card_visivel and similaridade_contato(card_visivel.get("nome", ""), nome_contato) >= 0.72:
            card = card_visivel
        else:
            campo_busca = _encontrar_campo_busca_whatsapp(insp_inicial.get("elementos", []))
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
                time.sleep(0.3)
                insp_busca = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False)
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

        insp_chat = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False)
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

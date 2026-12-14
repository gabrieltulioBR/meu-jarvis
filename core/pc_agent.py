"""Agente inteligente de controle do Windows via Microsoft UI Automation + Visão."""
import base64
import hashlib
import io
import os
import time
import unicodedata
from collections import deque

from PIL import Image, ImageGrab

from core.overlay import controle_visual, overlay

TIPOS_INTERATIVOS = {
    "ButtonControl",
    "EditControl",
    "ListItemControl",
    "MenuItemControl",
    "TextControl",
    "TabItemControl",
    "HyperlinkControl",
    "CheckBoxControl",
    "ComboBoxControl",
    "DocumentControl",
    "TreeItemControl",
}


def _norm(texto):
    bruto = str(texto or "").strip().lower()
    return "".join(
        c for c in unicodedata.normalize("NFD", bruto) if not unicodedata.combining(c)
    )


def _tokens_contato(contato):
    return [t for t in _norm(contato).split() if len(t) >= 2]


def _bate_contato(candidato, contato):
    cand = _norm(candidato)
    alvo = _norm(contato)
    if not cand or not alvo:
        return False
    if alvo in cand:
        return True
    tokens = _tokens_contato(contato)
    return bool(tokens) and all(tok in cand for tok in tokens)


def _capturar_imagem(regiao=None):
    """Captura tela ou região [left, top, right, bottom] usando mss com fallback Pillow."""
    try:
        import mss

        with mss.mss() as sct:
            if regiao and len(regiao) == 4:
                l, t, r, b = [int(v) for v in regiao]
                w, h = max(1, r - l), max(1, b - t)
                monitor = {"left": l, "top": t, "width": w, "height": h}
            else:
                monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(monitor)
            return Image.frombytes("RGB", raw.size, raw.rgb)
    except Exception:
        bbox = tuple(int(v) for v in regiao) if regiao and len(regiao) == 4 else None
        return ImageGrab.grab(bbox=bbox).convert("RGB")


def capturar_screenshot_b64(regiao=None, largura_max=1024):
    """Captura screenshot redimensionada em JPEG base64 para modelos multimodais."""
    img = _capturar_imagem(regiao=regiao)
    if img.width > largura_max:
        escala = largura_max / float(img.width)
        nova_altura = max(1, int(img.height * escala))
        img = img.resize((largura_max, nova_altura), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=72, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _hash_tela(regiao=None):
    try:
        img = _capturar_imagem(regiao=regiao).resize((160, 90))
        return hashlib.sha1(img.tobytes()).hexdigest()
    except Exception:
        return ""


def _extrair_bbox(ctrl):
    try:
        rect = ctrl.BoundingRectangle
        if not rect:
            return None
        l, t, r, b = int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
        if r - l <= 2 or b - t <= 2:
            return None
        return [l, t, r, b]
    except Exception:
        return None


def _coletar_elementos_uia(raiz, max_elementos=60, profundidade_max=8, tipos_filtro=None):
    """Percorre a árvore UIA em largura (BFS) a partir da janela ativa."""
    elementos = []
    fila = deque([(raiz, 0)])
    permitidos = tipos_filtro if tipos_filtro is not None else TIPOS_INTERATIVOS
    vistos = set()

    while fila and len(elementos) < max_elementos:
        ctrl, prof = fila.popleft()
        if prof > profundidade_max:
            continue
        try:
            tipo = str(getattr(ctrl, "ControlTypeName", "") or "")
            nome = str(getattr(ctrl, "Name", "") or "").strip()
            auto_id = str(getattr(ctrl, "AutomationId", "") or "").strip()
            offscreen = bool(getattr(ctrl, "IsOffscreen", False))
            bbox = _extrair_bbox(ctrl)
        except Exception:
            continue

        if prof > 0 and not offscreen and bbox and tipo in permitidos:
            if nome or auto_id or tipo in ("EditControl", "ButtonControl", "ListItemControl"):
                cx = (bbox[0] + bbox[2]) // 2
                cy = (bbox[1] + bbox[3]) // 2
                chave = (tipo, nome[:80], cx // 4, cy // 4)
                if chave not in vistos:
                    vistos.add(chave)
                    elementos.append(
                        {
                            "tipo": tipo,
                            "nome": nome[:140],
                            "automation_id": auto_id[:80],
                            "x": cx,
                            "y": cy,
                            "bbox": bbox,
                        }
                    )

        if prof < profundidade_max:
            try:
                filhos = ctrl.GetChildren()
            except Exception:
                filhos = []
            for filho in filhos[:40]:
                fila.append((filho, prof + 1))

    return elementos


def inspecionar_janela_ativa(incluir_screenshot=True, max_elementos=60, profundidade_max=8):
    """Lê a janela em foco via Windows UI Automation e captura screenshot opcional em base64."""
    import uiautomation as auto

    titulo = ""
    classe = ""
    retangulo = None
    elementos = []
    uia_aviso = ""

    try:
        with auto.UIAutomationInitializerInThread(debug=False):
            janela = auto.GetForegroundControl()
            if janela:
                titulo = str(getattr(janela, "Name", "") or "").strip()
                classe = str(getattr(janela, "ClassName", "") or "").strip()
                retangulo = _extrair_bbox(janela)
                elementos = _coletar_elementos_uia(
                    janela, max_elementos=max_elementos, profundidade_max=profundidade_max
                )
    except Exception as exc:
        uia_aviso = f"{type(exc).__name__}: {exc}"

    if not titulo and retangulo is None:
        try:
            import pygetwindow as gw

            ativa = gw.getActiveWindow()
            if ativa:
                titulo = str(getattr(ativa, "title", "") or "").strip()
                l, t, w, h = int(ativa.left), int(ativa.top), int(ativa.width), int(ativa.height)
                if w > 2 and h > 2:
                    retangulo = [l, t, l + w, t + h]
        except Exception:
            pass

    dados = {
        "janela": titulo,
        "classe": classe,
        "retangulo": retangulo,
        "elementos": elementos,
        "total_elementos": len(elementos),
    }
    if uia_aviso:
        dados["uia_aviso"] = uia_aviso
    if incluir_screenshot:
        try:
            dados["screenshot_b64"] = capturar_screenshot_b64(regiao=retangulo)
        except Exception as exc:
            dados["screenshot_erro"] = str(exc)
    return dados


def formatar_inspecao_texto(dados):
    """Formata a árvore de elementos UIA em texto compacto com coordenadas centrais (x, y)."""
    if not isinstance(dados, dict):
        return str(dados)
    if dados.get("erro"):
        return f"Erro ao inspecionar janela: {dados['erro']}"
    linhas = [
        f"Janela ativa: '{dados.get('janela') or 'Sem título'}' (classe: {dados.get('classe') or '?'})",
        f"Elementos interativos encontrados: {dados.get('total_elementos', 0)}",
    ]
    for idx, el in enumerate(dados.get("elementos", []), 1):
        nome = el.get("nome") or el.get("automation_id") or "(sem nome)"
        linhas.append(f"{idx}. [{el.get('tipo')}] '{nome}' -> ({el.get('x')}, {el.get('y')})")
    if dados.get("screenshot_b64"):
        linhas.append("[Screenshot da janela ativa anexada para análise visual.]")
    return "\n".join(linhas)


def _pontuar_elemento(el, consulta):
    q = _norm(consulta)
    if not q:
        return 0
    nome = _norm(el.get("nome", ""))
    tipo = _norm(el.get("tipo", ""))
    auto_id = _norm(el.get("automation_id", ""))
    if nome == q:
        return 100
    if q in nome:
        return 80
    if auto_id and q in auto_id:
        return 65
    tokens = [t for t in q.split() if len(t) >= 2]
    if tokens and all(t in nome for t in tokens):
        return 75
    if q == tipo or q in tipo:
        return 40
    return 0


def _encontrar_melhor_elemento(elementos, nome_ou_tipo):
    melhor = None
    melhor_score = 0
    for el in elementos:
        score = _pontuar_elemento(el, nome_ou_tipo)
        if score > melhor_score:
            melhor_score = score
            melhor = el
    return melhor


def interagir_elemento_ui(nome_ou_tipo, acao="clicar", texto="", pressionar_enter=False):
    """Localiza elemento real via UI Automation, move cursor azul, interage e verifica mudança na tela."""
    import pyautogui
    import pyperclip

    acao_norm = (acao or "clicar").strip().lower()
    rotulo = f"J.A.R.V.I.S. • {acao_norm}"
    with controle_visual(rotulo=rotulo):
        inspecao = inspecionar_janela_ativa(incluir_screenshot=False)
        elementos = inspecao.get("elementos", [])
        alvo = _encontrar_melhor_elemento(elementos, nome_ou_tipo)
        if not alvo:
            return (
                f"Elemento '{nome_ou_tipo}' não encontrado na janela "
                f"'{inspecao.get('janela') or 'ativa'}'."
            )

        cx, cy = int(alvo["x"]), int(alvo["y"])
        nome_exib = alvo.get("nome") or alvo.get("tipo") or nome_ou_tipo
        regiao = inspecao.get("retangulo")
        hash_antes = _hash_tela(regiao)

        overlay.atualizar_alvo(cx, cy, f"J.A.R.V.I.S. • {nome_exib[:22]}")
        pyautogui.moveTo(cx, cy, duration=0.18)

        if acao_norm in ("clicar", "click"):
            pyautogui.click(cx, cy)
        elif acao_norm in ("duplo_clique", "double_click"):
            pyautogui.doubleClick(cx, cy)
        elif acao_norm in ("clique_direito", "right_click"):
            pyautogui.rightClick(cx, cy)
        elif acao_norm in ("focar", "focus"):
            pyautogui.click(cx, cy)
        elif acao_norm in ("digitar", "preencher", "type"):
            pyautogui.click(cx, cy)
            time.sleep(0.1)
            if texto:
                pyperclip.copy(str(texto))
                time.sleep(0.06)
                pyautogui.hotkey("ctrl", "v")
            if pressionar_enter:
                time.sleep(0.08)
                pyautogui.press("enter")
        else:
            return f"Ação UI desconhecida: {acao}"

        time.sleep(0.25)
        hash_depois = _hash_tela(regiao)
        mudou = bool(hash_antes and hash_depois and hash_antes != hash_depois)
        status_tela = "Tela atualizada." if mudou else "Sem alteração visual imediata."
        return (
            f"Ação '{acao_norm}' executada em [{alvo['tipo']}] '{nome_exib}' "
            f"em ({cx}, {cy}). {status_tela}"
        )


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


def _encontrar_card_contato(elementos, contato):
    # Prioriza ListItemControl (cards de conversa/resultado de busca)
    for el in elementos:
        if el.get("tipo") == "ListItemControl" and _bate_contato(el.get("nome", ""), contato):
            return el
    # Fallback para TextControl/ButtonControl dentro da lista de resultados
    for el in elementos:
        if el.get("tipo") in ("TextControl", "ButtonControl") and _bate_contato(el.get("nome", ""), contato):
            return el
    return None


def _confirmar_cabecalho_conversa(inspecao, contato):
    elementos = inspecao.get("elementos", [])
    ret = inspecao.get("retangulo")
    if ret and len(ret) == 4:
        l, t, r, b = ret
        largura = max(1, r - l)
        limite_x = l + int(largura * 0.24)
        limite_y = t + 200
        for el in elementos:
            if el.get("tipo") in ("TextControl", "ButtonControl", "ListItemControl"):
                if el.get("x", 0) >= limite_x and el.get("y", 0) <= limite_y:
                    if _bate_contato(el.get("nome", ""), contato):
                        return True
    # Fallback geral: qualquer TextControl/ButtonControl com o nome do contato fora de EditControl
    for el in elementos:
        if el.get("tipo") in ("TextControl", "ButtonControl") and _bate_contato(el.get("nome", ""), contato):
            return True
    return False


def _encontrar_campo_mensagem_whatsapp(elementos, retangulo=None):
    pistas = ("mensagem", "message", "digite", "type a message", "escreva")
    for el in elementos:
        if el.get("tipo") == "EditControl":
            txt = _norm(f"{el.get('nome', '')} {el.get('automation_id', '')}")
            if any(p in txt for p in pistas):
                return el
    # Fallback: EditControl mais abaixo na parte direita da janela
    edits = [e for e in elementos if e.get("tipo") == "EditControl"]
    if edits:
        if retangulo and len(retangulo) == 4:
            meio_x = retangulo[0] + (retangulo[2] - retangulo[0]) * 0.3
            edits_dir = [e for e in edits if e.get("x", 0) >= meio_x]
            if edits_dir:
                return max(edits_dir, key=lambda e: e.get("y", 0))
        return max(edits, key=lambda e: e.get("y", 0))
    return None


def enviar_whatsapp_inteligente(contato, mensagem, timeout_busca=3.0):
    """Fluxo real via UI Automation: busca contato, clica no card ListItemControl, confirma cabeçalho e envia."""
    import pyautogui
    import pyperclip

    nome_contato = str(contato or "").strip()
    texto_msg = str(mensagem or "").strip()
    if not nome_contato or not texto_msg:
        return "Informe o contato e a mensagem para enviar no WhatsApp."

    with controle_visual(rotulo=f"J.A.R.V.I.S. • WhatsApp: {nome_contato[:18]}"):
        _focar_ou_abrir_whatsapp()

        # 1) Localiza campo de busca via UI Automation ou fallback Ctrl+F
        insp_inicial = inspecionar_janela_ativa(incluir_screenshot=False)
        campo_busca = _encontrar_campo_busca_whatsapp(insp_inicial.get("elementos", []))
        if campo_busca:
            bx, by = int(campo_busca["x"]), int(campo_busca["y"])
            overlay.atualizar_alvo(bx, by, "J.A.R.V.I.S. • Buscar contato")
            pyautogui.moveTo(bx, by, duration=0.15)
            pyautogui.click(bx, by)
            time.sleep(0.15)
        else:
            pyautogui.hotkey("ctrl", "f")
            time.sleep(0.25)

        pyautogui.hotkey("ctrl", "a")
        pyperclip.copy(nome_contato)
        time.sleep(0.06)
        pyautogui.hotkey("ctrl", "v")

        # 2) Aguarda até timeout_busca (3s) pelo ListItemControl do contato
        card = None
        fim = time.monotonic() + float(timeout_busca)
        while time.monotonic() < fim:
            time.sleep(0.3)
            insp_busca = inspecionar_janela_ativa(incluir_screenshot=False)
            card = _encontrar_card_contato(insp_busca.get("elementos", []), nome_contato)
            if card:
                break

        if not card:
            return (
                f"Não encontrei o contato '{nome_contato}' nos resultados do WhatsApp "
                "via UI Automation. Nenhuma mensagem foi enviada por segurança."
            )

        # 3) Move cursor azul até o card do contato e clica
        cx, cy = int(card["x"]), int(card["y"])
        overlay.atualizar_alvo(cx, cy, f"J.A.R.V.I.S. • {nome_contato[:20]}")
        pyautogui.moveTo(cx, cy, duration=0.18)
        pyautogui.click(cx, cy)
        time.sleep(0.45)

        # 4) Confirma que o cabeçalho da conversa abriu com o contato certo
        insp_chat = inspecionar_janela_ativa(incluir_screenshot=False)
        if not _confirmar_cabecalho_conversa(insp_chat, nome_contato):
            return (
                f"Cliquei em '{card.get('nome') or nome_contato}', mas não consegui confirmar "
                f"o cabeçalho da conversa com '{nome_contato}'. Mensagem não enviada por segurança."
            )

        # 5) Localiza campo de mensagem (se visível), cola e envia
        campo_msg = _encontrar_campo_mensagem_whatsapp(
            insp_chat.get("elementos", []), insp_chat.get("retangulo")
        )
        if campo_msg:
            mx, my = int(campo_msg["x"]), int(campo_msg["y"])
            overlay.atualizar_alvo(mx, my, "J.A.R.V.I.S. • Enviando...")
            pyautogui.moveTo(mx, my, duration=0.15)
            pyautogui.click(mx, my)
            time.sleep(0.1)

        pyperclip.copy(texto_msg)
        time.sleep(0.06)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.12)
        pyautogui.press("enter")
        return f"Mensagem enviada para '{nome_contato}' no WhatsApp (conversa confirmada)."

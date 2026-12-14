"""Agente inteligente de controle do Windows via Microsoft UI Automation + Visão."""
import base64
from collections import deque
from difflib import SequenceMatcher
import hashlib
import io
import os
import re
import time
import unicodedata

from PIL import Image, ImageGrab

from core.overlay import controle_visual, overlay

TIPOS_INTERATIVOS = {
    "ButtonControl",
    "EditControl",
    "GroupControl",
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

ROTULOS_IGNORADOS_WHATSAPP = {
    "conversas",
    "chats",
    "contatos",
    "mensagens",
    "pesquisar",
    "resultados",
    "arquivadas",
    "todas",
    "nao lidas",
    "favoritas",
    "grupos",
    "status",
    "chamadas",
    "comunidades",
    "configuracoes",
    "whatsapp",
    "nova conversa",
}


def _norm(texto):
    bruto = str(texto or "").strip().lower()
    return "".join(
        c for c in unicodedata.normalize("NFD", bruto) if not unicodedata.combining(c)
    )


def _chave_fonetica(texto):
    """Normaliza acentos, remove H inicial silencioso e letras duplicadas (ex: Hallan <-> Alan)."""
    limpo = re.sub(r"[^a-z0-9\s]+", " ", _norm(texto))
    tokens = []
    for tok in limpo.split():
        t = re.sub(r"^h+", "", tok)
        t = t.replace("ph", "f").replace("y", "i").replace("k", "c").replace("w", "v")
        t = re.sub(r"(.)\1+", r"\1", t)
        if t:
            tokens.append(t)
    return " ".join(tokens)


def similaridade_contato(candidato, contato):
    """Calcula score [0..1] combinando correspondência normalizada e fonética via SequenceMatcher."""
    cand_norm = _norm(candidato)
    alvo_norm = _norm(contato)
    if not cand_norm or not alvo_norm:
        return 0.0
    if alvo_norm in cand_norm:
        return 1.0

    cand_fon = _chave_fonetica(candidato)
    alvo_fon = _chave_fonetica(contato)
    if alvo_fon and alvo_fon in cand_fon:
        return 1.0

    tokens_alvo = [t for t in re.sub(r"[^a-z0-9\s]+", " ", alvo_norm).split() if len(t) >= 2]
    tokens_cand = [t for t in re.sub(r"[^a-z0-9\s]+", " ", cand_norm).split() if len(t) >= 2]
    if not tokens_alvo or not tokens_cand:
        return max(
            SequenceMatcher(None, alvo_norm, cand_norm).ratio(),
            SequenceMatcher(None, alvo_fon, cand_fon).ratio() if alvo_fon and cand_fon else 0.0,
        )

    fon_cand_tokens = [_chave_fonetica(t) for t in tokens_cand]
    scores = []
    for tok in tokens_alvo:
        tok_fon = _chave_fonetica(tok)
        melhor = 0.0
        for tc, tcf in zip(tokens_cand, fon_cand_tokens):
            r_raw = SequenceMatcher(None, tok, tc).ratio()
            r_fon = SequenceMatcher(None, tok_fon, tcf).ratio() if tok_fon and tcf else 0.0
            melhor = max(melhor, r_raw, r_fon)
        scores.append(melhor)
    return sum(scores) / len(scores)


def _bate_contato(candidato, contato, limiar=0.72):
    return similaridade_contato(candidato, contato) >= limiar


def mover_mouse_real(x, y, rotulo=None, duration=0.35):
    """Move o cursor REAL do Windows com aceleração suave easeOutQuad e atualiza o overlay."""
    import pyautogui

    cx, cy = int(x), int(y)
    overlay.atualizar_alvo(cx, cy, rotulo)
    tween = getattr(pyautogui, "easeOutQuad", None)
    if tween is not None:
        pyautogui.moveTo(cx, cy, duration=duration, tween=tween)
    else:
        pyautogui.moveTo(cx, cy, duration=duration)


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


_OCR_ENGINE = None


def extrair_texto_ocr(img, offset_x=0, offset_y=0):
    """Extrai textos e coordenadas via RapidOCR quando disponível no ambiente (opcional em Py 3.15)."""
    global _OCR_ENGINE
    try:
        if _OCR_ENGINE is None:
            try:
                from rapidocr_onnxruntime import RapidOCR
            except ImportError:
                from rapidocr import RapidOCR
            _OCR_ENGINE = RapidOCR()
        import numpy as np

        res = _OCR_ENGINE(np.asarray(img.convert("RGB")))
        itens = res[0] if isinstance(res, tuple) else getattr(res, "txts", None) or []
        achados = []
        if isinstance(res, tuple) and res[0]:
            for box, txt, conf in res[0][:40]:
                if not txt or float(conf or 0) < 0.45:
                    continue
                xs = [p[0] for p in box]
                ys = [p[1] for p in box]
                cx = int(offset_x + sum(xs) / len(xs))
                cy = int(offset_y + sum(ys) / len(ys))
                achados.append({"tipo": "OCRText", "nome": str(txt).strip()[:120], "automation_id": "", "x": cx, "y": cy})
        return achados
    except Exception:
        return []


def inspecionar_janela_ativa(incluir_screenshot=True, max_elementos=60, profundidade_max=8):
    """Lê a janela em foco via Windows UI Automation + OCR opcional + screenshot em base64."""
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

    img_capturada = None
    precisa_imagem = incluir_screenshot or len(elementos) < 4
    if precisa_imagem:
        try:
            img_capturada = _capturar_imagem(regiao=retangulo)
        except Exception:
            img_capturada = None

    # Se UIA expôs poucos controles (ex: apps Electron/Web), tenta OCR local se disponível
    if len(elementos) < 4 and img_capturada is not None:
        off_x = retangulo[0] if retangulo and len(retangulo) == 4 else 0
        off_y = retangulo[1] if retangulo and len(retangulo) == 4 else 0
        ocr_itens = extrair_texto_ocr(img_capturada, offset_x=off_x, offset_y=off_y)
        if ocr_itens:
            elementos.extend(ocr_itens[: max(0, max_elementos - len(elementos))])

    dados = {
        "janela": titulo,
        "classe": classe,
        "retangulo": retangulo,
        "elementos": elementos,
        "total_elementos": len(elementos),
    }
    if uia_aviso:
        dados["uia_aviso"] = uia_aviso
    if incluir_screenshot or len(elementos) < 4:
        try:
            if img_capturada is not None:
                img = img_capturada
                if img.width > 1024:
                    escala = 1024 / float(img.width)
                    img = img.resize((1024, max(1, int(img.height * escala))), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=72, optimize=True)
                dados["screenshot_b64"] = base64.b64encode(buf.getvalue()).decode("ascii")
            else:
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
        return 85
    if auto_id and q in auto_id:
        return 70
    sim = similaridade_contato(el.get("nome", ""), consulta)
    if sim >= 0.72:
        return int(60 + sim * 35)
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
    """Localiza elemento real via UI Automation, move cursor real do Windows, interage e verifica mudança."""
    import pyautogui
    import pyperclip

    acao_norm = (acao or "clicar").strip().lower()
    rotulo = f"JARVIS • {acao_norm}"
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

        mover_mouse_real(cx, cy, rotulo=f"JARVIS • {nome_exib[:18]}", duration=0.35)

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

    # Se o WhatsApp já filtrou a busca e restou um único item na lista Conversas (coluna esquerda)
    itens_unicos = [
        el for el in candidatos_esq
        if el.get("tipo") in ("ListItemControl", "GroupControl")
        and len(_norm(el.get("nome", ""))) >= 2
    ]
    # Deduplica por posição vertical próxima (~24px) para evitar contar subelementos do mesmo card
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
    alvos = [contato]
    if nome_card and nome_card != contato:
        alvos.append(nome_card)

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


def enviar_whatsapp_inteligente(contato, mensagem, timeout_busca=3.0):
    """Fluxo real via UI Automation + correspondência fonética: busca, clica no card real, confirma cabeçalho e envia."""
    import pyautogui
    import pyperclip

    nome_contato = str(contato or "").strip()
    texto_msg = str(mensagem or "").strip()
    if not nome_contato or not texto_msg:
        return "Informe o contato e a mensagem para enviar no WhatsApp."

    with controle_visual(rotulo=f"JARVIS • WhatsApp"):
        _focar_ou_abrir_whatsapp()

        # 1) Localiza campo de busca via UI Automation ou fallback Ctrl+F
        insp_inicial = inspecionar_janela_ativa(incluir_screenshot=False)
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

        # 2) Aguarda até timeout_busca (3s) pelo card correspondente (com tolerância fonética/aproximada)
        card = None
        fim = time.monotonic() + float(timeout_busca)
        while time.monotonic() < fim:
            time.sleep(0.3)
            insp_busca = inspecionar_janela_ativa(incluir_screenshot=False)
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

        # 3) Move o cursor REAL do Windows até o card do contato e clica
        cx, cy = int(card["x"]), int(card["y"])
        nome_card = (card.get("nome") or nome_contato).strip()
        mover_mouse_real(cx, cy, rotulo=f"JARVIS • {nome_card[:16]}", duration=0.35)
        pyautogui.click(cx, cy)
        time.sleep(0.45)

        # 4) Confirma que o cabeçalho da conversa abriu com o contato certo (tolerância aproximada)
        insp_chat = inspecionar_janela_ativa(incluir_screenshot=False)
        if not _confirmar_cabecalho_conversa(insp_chat, nome_contato, nome_card=nome_card):
            return (
                f"Cliquei em '{nome_card}', mas não consegui confirmar "
                f"o cabeçalho da conversa com '{nome_contato}'. Mensagem não enviada por segurança."
            )

        # 5) Localiza campo de mensagem, move o mouse real, cola e envia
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

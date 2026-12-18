"""Percepção real da tela (Z-Order sem PID do Jarvis), UIA/DOM e Set-of-Mark [1]..[N]."""
import base64
from collections import deque
import ctypes
from ctypes import wintypes
from datetime import datetime
from difflib import SequenceMatcher
import hashlib
import io
import os
from pathlib import Path
import re
import threading
import time
import unicodedata

from PIL import Image, ImageDraw, ImageFont, ImageGrab
import psutil

from core.overlay import controle_visual, overlay

GW_HWNDNEXT = 2
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
SM_CYSCREEN = 1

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

NAVEGADORES = {"firefox.exe", "chrome.exe", "msedge.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
CONTROLES_CHROME_JANELA = {"minimize", "minimizar", "maximize", "maximizar", "restore", "restaurar", "close", "fechar", "sistema", "system"}
PROCESSOS_BARRAS_IGNORADOS = {
    "yasb.exe",
    "rainmeter.exe",
    "windhawk.exe",
    "textinputhost.exe",
    "shellexperiencehost.exe",
    "searchhost.exe",
}
CLASSES_IGNORADAS = {
    "shell_traywnd",
    "shell_secondarytraywnd",
    "progman",
    "workerw",
    "yasbbar",
    "dv2controlhost",
    "ime",
    "msctfime ui",
}
JANELAS_SISTEMA_IGNORADAS = {
    "",
    "program manager",
    "default ime",
    "msctfime ui",
    "j.a.r.v.i.s.",
    "j.a.r.v.i.s. overlay",
    "windows input experience",
    "yasbbar",
    "yasb",
    "rainmeter",
    "windhawk",
}

_SOM_LOCK = threading.Lock()
_ULTIMO_MAPA_SOM = {}
_ULTIMA_JANELA_REAL = {}
_OCR_ENGINE = None
_OCR_CACHE = {}
_OCR_CACHE_TTL = 1.5
_FONTE_SOM_CACHE = None


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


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
    """Move o cursor REAL do Windows com aceleração suave easeOutQuad."""
    import pyautogui

    cx, cy = int(x), int(y)
    overlay.atualizar_alvo(cx, cy, rotulo)
    tween = getattr(pyautogui, "easeOutQuad", None)
    if tween is not None:
        pyautogui.moveTo(cx, cy, duration=duration, tween=tween)
    else:
        pyautogui.moveTo(cx, cy, duration=duration)


def obter_hwnd_primeiro_plano() -> int:
    """Retorna o HWND atualmente em primeiro plano no Windows (0 se indisponível)."""
    try:
        return int(ctypes.windll.user32.GetForegroundWindow() or 0)
    except Exception:
        return 0


def janela_em_primeiro_plano(hwnd) -> bool:
    """Confirma se o HWND esperado está realmente em primeiro plano (evita digitação acidental em outro app)."""
    if not hwnd or isinstance(hwnd, bool):
        return True
    atual = obter_hwnd_primeiro_plano()
    return atual == int(hwnd)


def verificar_foco_entrada_gui(bloquear_busca=True) -> dict:
    """Verifica rapidamente via UIA GetFocusedControl se o foco atual aceita texto (e não está na busca/botão)."""
    try:
        import uiautomation as auto

        with auto.UIAutomationInitializerInThread(debug=False):
            ctrl = auto.GetFocusedControl()
            if not ctrl:
                return {"ok": True, "tipo": "", "nome": "", "motivo": ""}
            tipo = str(getattr(ctrl, "ControlTypeName", "") or "")
            nome = str(getattr(ctrl, "Name", "") or "").strip()
            auto_id = str(getattr(ctrl, "AutomationId", "") or "").strip()
            desc_norm = _norm(f"{nome} {auto_id}")
            if bloquear_busca and any(p in desc_norm for p in ("pesquis", "search", "procur", "buscar")):
                return {
                    "ok": False,
                    "tipo": tipo,
                    "nome": nome,
                    "motivo": "O foco ainda está na barra de busca, não no campo de mensagem.",
                }
            tipos_bloqueados = {"ButtonControl", "MenuItemControl", "TabItemControl", "TitleBarControl", "CheckBoxControl"}
            if tipo in tipos_bloqueados:
                return {
                    "ok": False,
                    "tipo": tipo,
                    "nome": nome,
                    "motivo": f"O foco caiu em um controle não editável ({tipo}).",
                }
            return {"ok": True, "tipo": tipo, "nome": nome, "motivo": ""}
    except Exception:
        return {"ok": True, "tipo": "", "nome": "", "motivo": ""}


def obter_controle_focado() -> dict | None:
    """Controle com foco de teclado agora (tipo, nome, automation_id e centro x/y) ou None se não der para saber.

    Diferente de verificar_foco_entrada_gui, aqui "não sei" é None: quem chama decide
    ser conservador (ex.: não digitar no WhatsApp sem confirmação positiva do foco).
    """
    try:
        import uiautomation as auto

        with auto.UIAutomationInitializerInThread(debug=False):
            ctrl = auto.GetFocusedControl()
            if not ctrl:
                return None
            rect = getattr(ctrl, "BoundingRectangle", None)
            x = y = None
            if rect is not None:
                x = (int(rect.left) + int(rect.right)) // 2
                y = (int(rect.top) + int(rect.bottom)) // 2
            return {
                "tipo": str(getattr(ctrl, "ControlTypeName", "") or ""),
                "nome": str(getattr(ctrl, "Name", "") or "").strip(),
                "automation_id": str(getattr(ctrl, "AutomationId", "") or "").strip(),
                "x": x,
                "y": y,
            }
    except Exception:
        return None


def _nome_processo(pid):
    try:
        return psutil.Process(int(pid)).name()
    except Exception:
        return ""


def _ler_classe_janela(user32, hwnd):
    try:
        buf = ctypes.create_unicode_buffer(128)
        if user32.GetClassNameW(hwnd, buf, 128):
            return buf.value.strip()
    except Exception:
        pass
    return ""


def _eh_barra_ou_overlay_ignorado(titulo, classe, processo, ex_style, rect_coords, altura_tela):
    if titulo.lower() in JANELAS_SISTEMA_IGNORADAS:
        return True
    if classe.lower() in CLASSES_IGNORADAS or "yasb" in classe.lower() or "yasb" in titulo.lower():
        return True
    if processo.lower() in PROCESSOS_BARRAS_IGNORADOS:
        return True
    if ex_style & WS_EX_TOOLWINDOW:
        return True
    l, t, r, b = rect_coords
    largura = r - l
    altura = b - t
    if largura <= 60 or altura <= 40:
        return True
    # Ignora barras finas docked no topo ou na base com altura < 80px (ex: YasbBar, docks)
    if altura < 80 and (t <= 24 or (altura_tela > 0 and b >= altura_tela - 24)):
        return True
    return False


def _inspecionar_hwnd_win32(user32, hwnd, meu_pid, altura_tela, exigir_visivel=True):
    try:
        if exigir_visivel and not bool(user32.IsWindowVisible(hwnd)):
            return None
        if exigir_visivel and bool(user32.IsIconic(hwnd)):
            return None
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        pid_val = int(pid.value)
        if pid_val == meu_pid or pid_val <= 0:
            return None
        tam = user32.GetWindowTextLengthW(hwnd)
        if tam <= 0:
            return None
        buf = ctypes.create_unicode_buffer(tam + 1)
        user32.GetWindowTextW(hwnd, buf, tam + 1)
        titulo = buf.value.strip()
        classe = _ler_classe_janela(user32, hwnd)
        processo = _nome_processo(pid_val)
        ex_style = int(user32.GetWindowLongW(hwnd, GWL_EXSTYLE)) if hasattr(user32, "GetWindowLongW") else 0
        rect = _RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        coords = [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)]
        if _eh_barra_ou_overlay_ignorado(titulo, classe, processo, ex_style, coords, altura_tela):
            return None
        return {
            "hwnd": int(hwnd),
            "pid": pid_val,
            "processo": processo,
            "classe": classe,
            "titulo": titulo,
            "retangulo": coords,
        }
    except Exception:
        return None


def localizar_janela_app(app_alvo, pid_ignorar=None):
    """Localiza diretamente via EnumWindows a janela de um aplicativo alvo (ex: 'WhatsApp', 'Firefox')."""
    alvo_norm = _norm(app_alvo)
    if not alvo_norm:
        return None
    meu_pid = os.getpid() if pid_ignorar is None else int(pid_ignorar)
    encontrada = []
    try:
        user32 = ctypes.windll.user32
        altura_tela = int(user32.GetSystemMetrics(SM_CYSCREEN)) if hasattr(user32, "GetSystemMetrics") else 1080
        EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, _):
            info = _inspecionar_hwnd_win32(user32, hwnd, meu_pid, altura_tela, exigir_visivel=True)
            if info:
                t_norm = _norm(info["titulo"])
                p_norm = _norm(info["processo"].replace(".exe", ""))
                if alvo_norm in t_norm or alvo_norm in p_norm or (p_norm and p_norm in alvo_norm):
                    encontrada.append(info)
                    return False
            return True

        user32.EnumWindows(EnumProc(_cb), 0)
    except Exception:
        pass
    return encontrada[0] if encontrada else None


def obter_janela_real_usuario(pid_ignorar=None, app_alvo=None):
    """Retorna a janela real do usuário (via EnumWindows para app_alvo ou Z-Order filtrando Jarvis e barras)."""
    meu_pid = os.getpid() if pid_ignorar is None else int(pid_ignorar)
    if app_alvo:
        direta = localizar_janela_app(app_alvo, pid_ignorar=meu_pid)
        if direta:
            return direta
    try:
        user32 = ctypes.windll.user32
        altura_tela = int(user32.GetSystemMetrics(SM_CYSCREEN)) if hasattr(user32, "GetSystemMetrics") else 1080
        hwnd = user32.GetTopWindow(0)
        visitados = 0
        while hwnd and visitados < 250:
            visitados += 1
            info = _inspecionar_hwnd_win32(user32, hwnd, meu_pid, altura_tela, exigir_visivel=True)
            if info:
                return info
            hwnd = user32.GetWindow(hwnd, GW_HWNDNEXT)
    except Exception:
        pass
    return {"hwnd": 0, "pid": 0, "processo": "", "classe": "", "titulo": "", "retangulo": None}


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


def _imagem_para_b64(img, largura_max=1600, quality=88):
    copia = img.convert("RGB")
    if copia.width > largura_max:
        escala = largura_max / float(copia.width)
        copia = copia.resize((largura_max, max(1, int(copia.height * escala))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    copia.save(buf, format="JPEG", quality=int(quality), subsampling=0, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def capturar_screenshot_b64(regiao=None, largura_max=1600):
    """Captura screenshot em alta nitidez (subsampling=0) JPEG base64 para modelos multimodais."""
    img = _capturar_imagem(regiao=regiao)
    return _imagem_para_b64(img, largura_max=largura_max)


def _hash_tela(regiao=None):
    try:
        img = _capturar_imagem(regiao=regiao).resize((160, 90))
        return hashlib.sha1(img.tobytes()).hexdigest()
    except Exception:
        return ""


def _obter_fonte_som():
    global _FONTE_SOM_CACHE
    if _FONTE_SOM_CACHE is not None:
        return _FONTE_SOM_CACHE
    for caminho in (r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"):
        if os.path.isfile(caminho):
            try:
                _FONTE_SOM_CACHE = ImageFont.truetype(caminho, 13)
                return _FONTE_SOM_CACHE
            except Exception:
                pass
    _FONTE_SOM_CACHE = ImageFont.load_default()
    return _FONTE_SOM_CACHE


def anotar_set_of_mark(img, elementos, offset_x=0, offset_y=0):
    """Desenha caixas numeradas [1]..[N] de alto contraste e retorna (imagem_anotada, mapa_som)."""
    anotada = img.convert("RGB").copy()
    draw = ImageDraw.Draw(anotada)
    fonte = _obter_fonte_som()
    w, h = anotada.size
    mapa = {}

    for idx, el in enumerate(elementos, 1):
        cx = int(el.get("x", 0))
        cy = int(el.get("y", 0))
        bbox = el.get("bbox")
        if bbox and len(bbox) == 4:
            x1 = max(0, min(w - 2, int(bbox[0]) - int(offset_x)))
            y1 = max(0, min(h - 2, int(bbox[1]) - int(offset_y)))
            x2 = max(x1 + 4, min(w - 1, int(bbox[2]) - int(offset_x)))
            y2 = max(y1 + 4, min(h - 1, int(bbox[3]) - int(offset_y)))
        else:
            rx = max(0, min(w - 1, cx - int(offset_x)))
            ry = max(0, min(h - 1, cy - int(offset_y)))
            x1, y1 = max(0, rx - 14), max(0, ry - 10)
            x2, y2 = min(w - 1, rx + 14), min(h - 1, ry + 10)

        draw.rectangle((x1, y1, x2, y2), outline=(34, 211, 238), width=2)
        tag = f"[{idx}]"
        tb = draw.textbbox((0, 0), tag, font=fonte)
        tw = max(18, tb[2] - tb[0] + 6)
        th = max(15, tb[3] - tb[1] + 4)
        tx = max(0, min(w - tw - 1, x1))
        ty = max(0, min(h - th - 1, y1 - th if y1 >= th else y1))
        draw.rectangle((tx, ty, tx + tw, ty + th), fill=(13, 19, 34), outline=(99, 140, 255), width=1)
        draw.text((tx + 3, ty + 1), tag, fill=(244, 248, 255), font=fonte)

        mapa[idx] = {
            "id": idx,
            "nome": str(el.get("nome", "") or ""),
            "tipo": str(el.get("tipo", "") or ""),
            "automation_id": str(el.get("automation_id", "") or ""),
            "x": cx,
            "y": cy,
            "bbox": bbox,
        }
    return anotada, mapa


def obter_mapa_som_atual():
    with _SOM_LOCK:
        return dict(_ULTIMO_MAPA_SOM)


def definir_mapa_som(mapa, info_janela=None):
    global _ULTIMO_MAPA_SOM, _ULTIMA_JANELA_REAL
    with _SOM_LOCK:
        _ULTIMO_MAPA_SOM = dict(mapa or {})
        if info_janela is not None:
            _ULTIMA_JANELA_REAL = dict(info_janela)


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


def _encontrar_raiz_dom(janela):
    """Modo DOM (inspirado em Windows-MCP): localiza DocumentControl/RootWebArea dentro de navegadores."""
    fila = deque([(janela, 0)])
    while fila:
        ctrl, prof = fila.popleft()
        if prof > 6:
            continue
        try:
            tipo = str(getattr(ctrl, "ControlTypeName", "") or "")
            if prof > 0 and tipo == "DocumentControl":
                return ctrl
            for filho in ctrl.GetChildren()[:30]:
                fila.append((filho, prof + 1))
        except Exception:
            continue
    return janela


def _coletar_elementos_uia(raiz, max_elementos=55, profundidade_max=9, tipos_filtro=None):
    """Percorre a árvore UIA em largura (BFS) filtrando controles interativos visíveis."""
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


def _reescalar_itens_ocr(itens, offset_x, offset_y, escala_inv):
    if abs(escala_inv - 1.0) < 1e-3:
        return itens
    ajustados = []
    for it in itens:
        copia = dict(it)
        bbox = copia.get("bbox")
        if bbox and len(bbox) == 4:
            x1 = int(offset_x + (bbox[0] - offset_x) * escala_inv)
            y1 = int(offset_y + (bbox[1] - offset_y) * escala_inv)
            x2 = int(offset_x + (bbox[2] - offset_x) * escala_inv)
            y2 = int(offset_y + (bbox[3] - offset_y) * escala_inv)
            copia["bbox"] = [x1, y1, x2, y2]
            copia["x"] = (x1 + x2) // 2
            copia["y"] = (y1 + y2) // 2
        else:
            copia["x"] = int(offset_x + (int(copia.get("x", 0)) - offset_x) * escala_inv)
            copia["y"] = int(offset_y + (int(copia.get("y", 0)) - offset_y) * escala_inv)
        ajustados.append(copia)
    return ajustados


def extrair_texto_ocr(img, offset_x=0, offset_y=0, largura_max=1024):
    """Extrai textos e coordenadas via RapidOCR no worker Python 3.12 com downscale rápido e cache curto."""
    if img is None:
        return []
    agora = time.monotonic()
    chave_cache = None
    try:
        mini = img.convert("RGB").resize((120, 68))
        chave_cache = (hashlib.sha1(mini.tobytes()).hexdigest(), int(offset_x), int(offset_y), img.width, img.height)
        cached = _OCR_CACHE.get(chave_cache)
        if cached and (agora - cached[0]) <= _OCR_CACHE_TTL:
            return [dict(it) for it in cached[1]]
    except Exception:
        chave_cache = None

    img_proc = img
    escala_inv = 1.0
    if largura_max and img.width > int(largura_max):
        novo_w = int(largura_max)
        escala_inv = img.width / float(novo_w)
        novo_h = max(1, int(img.height / escala_inv))
        img_proc = img.convert("RGB").resize((novo_w, novo_h), Image.Resampling.BILINEAR)

    try:
        from core.ai_worker import extrair_ocr_worker

        achados = extrair_ocr_worker(img_proc, offset_x=offset_x, offset_y=offset_y)
        if achados:
            achados = _reescalar_itens_ocr(achados, offset_x, offset_y, escala_inv)
            if chave_cache is not None:
                if len(_OCR_CACHE) >= 6:
                    _OCR_CACHE.clear()
                _OCR_CACHE[chave_cache] = (agora, achados)
            return [dict(it) for it in achados]
    except Exception:
        pass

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
        achados = []
        if isinstance(res, tuple) and res[0]:
            for box, txt, conf in res[0][:40]:
                if not txt or float(conf or 0) < 0.45:
                    continue
                xs = [p[0] for p in box]
                ys = [p[1] for p in box]
                x1, y1 = int(offset_x + min(xs)), int(offset_y + min(ys))
                x2, y2 = int(offset_x + max(xs)), int(offset_y + max(ys))
                achados.append(
                    {
                        "tipo": "OCRText",
                        "nome": str(txt).strip()[:120],
                        "automation_id": "",
                        "x": (x1 + x2) // 2,
                        "y": (y1 + y2) // 2,
                        "bbox": [x1, y1, x2, y2],
                    }
                )
        return achados
    except Exception:
        return []


def inspecionar_janela_ativa(
    incluir_screenshot=True,
    set_of_mark=True,
    use_dom=False,
    max_elementos=55,
    profundidade_max=9,
    app_alvo=None,
):
    """Inspeciona a janela real do usuário (filtrando Jarvis/YasbBar ou focando app_alvo) com UIA/DOM e SoM."""
    import uiautomation as auto

    info_z = obter_janela_real_usuario(app_alvo=app_alvo)
    titulo = info_z.get("titulo", "")
    processo = info_z.get("processo", "")
    hwnd = info_z.get("hwnd", 0)
    pid = info_z.get("pid", 0)
    retangulo = info_z.get("retangulo")
    classe = ""
    elementos = []
    uia_aviso = ""

    try:
        with auto.UIAutomationInitializerInThread(debug=False):
            janela = None
            if hwnd and hasattr(auto, "ControlFromHandle"):
                try:
                    janela = auto.ControlFromHandle(hwnd)
                except Exception:
                    janela = None
            if not janela:
                janela = auto.GetForegroundControl()
            if janela:
                titulo = str(getattr(janela, "Name", "") or titulo).strip()
                classe = str(getattr(janela, "ClassName", "") or "").strip()
                bbox_uia = _extrair_bbox(janela)
                if bbox_uia:
                    retangulo = bbox_uia
                raiz_busca = janela
                if use_dom or (processo.lower() in NAVEGADORES and use_dom):
                    raiz_busca = _encontrar_raiz_dom(janela)
                elementos = _coletar_elementos_uia(
                    raiz_busca, max_elementos=max_elementos, profundidade_max=profundidade_max
                )
    except Exception as exc:
        uia_aviso = f"{type(exc).__name__}: {exc}"

    controles_internos = [
        e for e in elementos
        if e.get("tipo") != "DocumentControl"
        and _norm(e.get("nome", "")) not in CONTROLES_CHROME_JANELA
    ]
    precisa_ocr = len(controles_internos) < 4
    img_capturada = None
    precisa_imagem = incluir_screenshot or set_of_mark or precisa_ocr
    if precisa_imagem:
        try:
            img_capturada = _capturar_imagem(regiao=retangulo)
        except Exception:
            img_capturada = None

    off_x = retangulo[0] if retangulo and len(retangulo) == 4 else 0
    off_y = retangulo[1] if retangulo and len(retangulo) == 4 else 0

    if precisa_ocr and img_capturada is not None:
        ocr_itens = extrair_texto_ocr(img_capturada, offset_x=off_x, offset_y=off_y)
        if ocr_itens:
            existentes = {(_norm(e.get("nome", "")), int(e.get("x", 0)) // 16, int(e.get("y", 0)) // 16) for e in elementos}
            for item in ocr_itens:
                if len(elementos) >= max_elementos:
                    break
                chave_ocr = (_norm(item.get("nome", "")), int(item.get("x", 0)) // 16, int(item.get("y", 0)) // 16)
                if chave_ocr not in existentes:
                    existentes.add(chave_ocr)
                    elementos.append(item)

    mapa_som = {}
    img_final = img_capturada
    if set_of_mark and img_capturada is not None:
        img_final, mapa_som = anotar_set_of_mark(img_capturada, elementos, offset_x=off_x, offset_y=off_y)
    else:
        for idx, el in enumerate(elementos, 1):
            mapa_som[idx] = {
                "id": idx,
                "nome": str(el.get("nome", "") or ""),
                "tipo": str(el.get("tipo", "") or ""),
                "automation_id": str(el.get("automation_id", "") or ""),
                "x": int(el.get("x", 0)),
                "y": int(el.get("y", 0)),
                "bbox": el.get("bbox"),
            }

    for idx, el in enumerate(elementos, 1):
        el["id"] = idx

    definir_mapa_som(mapa_som, {"janela": titulo, "processo": processo, "hwnd": hwnd, "retangulo": retangulo})

    dados = {
        "janela": titulo,
        "processo": processo,
        "hwnd": hwnd,
        "pid": pid,
        "classe": classe,
        "retangulo": retangulo,
        "elementos": elementos,
        "mapa_som": mapa_som,
        "total_elementos": len(elementos),
    }
    if uia_aviso:
        dados["uia_aviso"] = uia_aviso
    if incluir_screenshot or len(elementos) < 4:
        try:
            if img_final is not None:
                dados["screenshot_b64"] = _imagem_para_b64(img_final, largura_max=1024)
            else:
                dados["screenshot_b64"] = capturar_screenshot_b64(regiao=retangulo)
        except Exception as exc:
            dados["screenshot_erro"] = str(exc)
    return dados


def resumo_ambiente_leve():
    """Retorna contexto compacto (~100 tokens) da janela real abaixo do Jarvis sem capturar screenshot."""
    info = obter_janela_real_usuario()
    titulo = info.get("titulo") or "Área de Trabalho"
    proc = info.get("processo") or "explorer.exe"
    with _SOM_LOCK:
        itens_cache = list(_ULTIMO_MAPA_SOM.values())[:6] if _ULTIMA_JANELA_REAL.get("janela") == titulo else []
    resumo_el = ", ".join(
        f"[{e['id']}]{e['nome'][:28]}" for e in itens_cache if e.get("nome")
    )
    txt = f"Janela real em foco: '{titulo}' ({proc})."
    if resumo_el:
        txt += f" Elementos recentes: {resumo_el}."
    return {
        "janela": titulo,
        "processo": proc,
        "hwnd": info.get("hwnd", 0),
        "resumo": txt,
    }


def formatar_inspecao_texto(dados):
    """Formata a árvore Set-of-Mark [1]..[N] em texto compacto com coordenadas centrais (x, y)."""
    if not isinstance(dados, dict):
        return str(dados)
    if dados.get("erro"):
        return f"Erro ao inspecionar janela: {dados['erro']}"
    proc = f" | {dados.get('processo')}" if dados.get("processo") else ""
    linhas = [
        f"Janela real: '{dados.get('janela') or 'Sem título'}'{proc}",
        f"Controles Set-of-Mark: {dados.get('total_elementos', 0)}",
    ]
    for idx, el in enumerate(dados.get("elementos", []), 1):
        eid = el.get("id", idx)
        nome = el.get("nome") or el.get("automation_id") or "(sem nome)"
        linhas.append(f"[{eid}] {el.get('tipo')} '{nome}' -> ({el.get('x')}, {el.get('y')})")
    if dados.get("screenshot_b64"):
        linhas.append("[Screenshot anotada com caixas [1]..[N] anexada. Use clicar_elemento_id(id).]")
    return "\n".join(linhas)


def apontar_na_tela(x, y, rotulo="", duracao_s=2.0):
    """Desenha uma retícula luminosa click-through com etiqueta em (x, y) para mostrar visualmente onde clicar (estilo Skydive)."""
    ix, iy = int(x), int(y)
    txt = str(rotulo or "Aqui").strip()[:42]
    overlay.apontar(ix, iy, rotulo=txt, duracao_s=float(duracao_s))
    return f"Marcador visual exibido em ({ix}, {iy}): '{txt}'."


def _executar_acao_em_coordenada(cx, cy, nome_exib, tipo_exib, acao, texto, pressionar_enter, regiao=None):
    import pyautogui
    import pyperclip
    from core.overlay import aborto_solicitado

    if aborto_solicitado():
        return "Automação interrompida pelo usuário (duplo Esc)."
    acao_norm = (acao or "clicar").strip().lower()
    hash_antes = _hash_tela(regiao)
    overlay.definir_anotacao(cx, cy, rotulo=nome_exib[:28] or acao_norm, duracao_s=1.2)
    mover_mouse_real(cx, cy, rotulo=f"JARVIS • {nome_exib[:18]}", duration=0.35)
    if aborto_solicitado():
        return "Automação interrompida pelo usuário (duplo Esc)."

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
        f"Ação '{acao_norm}' executada em [{tipo_exib}] '{nome_exib}' "
        f"em ({cx}, {cy}). {status_tela}"
    )


def clicar_elemento_id(elemento_id, acao="clicar", texto="", pressionar_enter=False):
    """Clica ou digita no elemento exato [id] do último mapa Set-of-Mark gerado."""
    try:
        eid = int(elemento_id)
    except (TypeError, ValueError):
        return f"ID de elemento inválido: {elemento_id}"

    mapa = obter_mapa_som_atual()
    alvo = mapa.get(eid)
    if not alvo:
        return (
            f"Elemento [{eid}] não encontrado no mapa Set-of-Mark atual "
            f"(disponíveis: {len(mapa)}). Chame inspecionar_janela_ativa primeiro."
        )

    cx, cy = int(alvo["x"]), int(alvo["y"])
    nome_exib = alvo.get("nome") or alvo.get("tipo") or f"#{eid}"
    with _SOM_LOCK:
        regiao = _ULTIMA_JANELA_REAL.get("retangulo")
    with controle_visual(rotulo=f"JARVIS • [{eid}]"):
        return _executar_acao_em_coordenada(
            cx, cy, nome_exib, alvo.get("tipo", "Control"), acao, texto, pressionar_enter, regiao=regiao
        )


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
    """Localiza elemento real via UIA na janela do usuário, move o mouse real e interage."""
    acao_norm = (acao or "clicar").strip().lower()
    with controle_visual(rotulo=f"JARVIS • {acao_norm}"):
        inspecao = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False)
        elementos = inspecao.get("elementos", [])
        alvo = _encontrar_melhor_elemento(elementos, nome_ou_tipo)
        if not alvo:
            return (
                f"Elemento '{nome_ou_tipo}' não encontrado na janela "
                f"'{inspecao.get('janela') or 'ativa'}'."
            )
        cx, cy = int(alvo["x"]), int(alvo["y"])
        nome_exib = alvo.get("nome") or alvo.get("tipo") or nome_ou_tipo
        return _executar_acao_em_coordenada(
            cx, cy, nome_exib, alvo.get("tipo", "Control"), acao_norm, texto, pressionar_enter,
            regiao=inspecao.get("retangulo"),
        )


def analisar_tela_atual(foco="tela", incluir_ocr=True):
    """Captura direta da tela atual (mss + UIA + RapidOCR) com screenshot pronta para análise multimodal limpa."""
    if str(foco or "").strip().lower() in ("janela", "ativa", "app"):
        dados = inspecionar_janela_ativa(incluir_screenshot=True, set_of_mark=True)
        dados["texto"] = formatar_inspecao_texto(dados)
        return dados
    img = _capturar_imagem(regiao=None)
    info = obter_janela_real_usuario()
    ocr_itens = extrair_texto_ocr(img, offset_x=0, offset_y=0) if incluir_ocr else []
    img_anot, mapa = anotar_set_of_mark(img, ocr_itens[:40], offset_x=0, offset_y=0) if ocr_itens else (img, {})
    if mapa:
        definir_mapa_som(mapa, {"janela": info.get("titulo", "Tela"), "processo": info.get("processo", ""), "retangulo": [0, 0, img.width, img.height]})
    trechos = ", ".join(it.get("nome", "")[:40] for it in ocr_itens[:15] if it.get("nome"))
    resumo = f"Tela capturada ({img.width}x{img.height}). Janela em foco: '{info.get('titulo') or 'Área de Trabalho'}'."
    if trechos:
        resumo += f" Textos visíveis: {trechos}"
    return {
        "janela": info.get("titulo") or "Área de Trabalho",
        "processo": info.get("processo") or "",
        "largura": img.width,
        "altura": img.height,
        "elementos": ocr_itens[:40],
        "mapa_som": mapa,
        "screenshot_b64": _imagem_para_b64(img_anot, largura_max=1024),
        "texto": resumo,
    }


_TEMP_PRINTS_DIR = Path(__file__).resolve().parents[2] / "temp" / "prints"
_LIMPEZA_TEMP_PRINTS = {"ts": 0.0}


def _pasta_temp_prints() -> Path:
    """Pasta de prints temporários em J:\\IA\\meu-jarvis\\temp\\prints (nunca no Desktop), com limpeza automática."""
    import time

    _TEMP_PRINTS_DIR.mkdir(parents=True, exist_ok=True)
    agora = time.monotonic()
    if agora - _LIMPEZA_TEMP_PRINTS["ts"] > 300.0:
        _LIMPEZA_TEMP_PRINTS["ts"] = agora
        limite = datetime.now().timestamp() - 3600.0
        try:
            for f in _TEMP_PRINTS_DIR.glob("jarvis_print_*.png"):
                if f.stat().st_mtime < limite:
                    f.unlink(missing_ok=True)
        except OSError:
            pass
    return _TEMP_PRINTS_DIR


def obter_print_tela(salvar_arquivo=True, anotar_elementos=False, nome_arquivo=None):
    """Captura print real da tela (invisível ao HUD), opcionalmente com Set-of-Mark, e salva em PNG."""
    mapa_som = {}
    if anotar_elementos:
        insp = inspecionar_janela_ativa(incluir_screenshot=True, set_of_mark=True)
        mapa_som = insp.get("mapa_som", {})
        img_bytes = base64.b64decode(insp.get("screenshot_b64", "")) if insp.get("screenshot_b64") else b""
        img = Image.open(io.BytesIO(img_bytes)) if img_bytes else _capturar_imagem()
    else:
        img = _capturar_imagem()

    caminho = ""
    if salvar_arquivo:
        nome = (nome_arquivo or f"jarvis_print_{datetime.now():%Y%m%d_%H%M%S}.png").strip()
        if not nome.lower().endswith(".png"):
            nome += ".png"
        dest = _pasta_temp_prints() / nome
        img.save(dest, format="PNG")
        caminho = str(dest)

    b64 = _imagem_para_b64(img, largura_max=1280)
    resumo = f"Print salvo em {caminho}." if caminho else "Print da tela capturado em memória."
    if anotar_elementos:
        resumo += f" ({len(mapa_som)} elementos numerados)."
    return {
        "caminho": caminho,
        "screenshot_b64": b64,
        "mapa_som": mapa_som,
        "total_elementos": len(mapa_som),
        "texto": resumo,
    }

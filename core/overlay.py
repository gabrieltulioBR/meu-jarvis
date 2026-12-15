"""Overlay visual 32-bit ARGB (bordas líquidas) + troca do cursor real do Windows."""
import atexit
import ctypes
from ctypes import wintypes
import math
import os
import threading
import time
from contextlib import contextmanager

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

GWL_EXSTYLE = -20
WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

CLICK_THROUGH_FLAGS = (
    WS_EX_LAYERED
    | WS_EX_TRANSPARENT
    | WS_EX_TOPMOST
    | WS_EX_TOOLWINDOW
    | WS_EX_NOACTIVATE
)

ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
DIB_RGB_COLORS = 0
SM_CXSCREEN = 0
SM_CYSCREEN = 1
PM_REMOVE = 0x0001
WM_QUIT = 0x0012

OCR_NORMAL = 32512
OCR_HAND = 32649
SPI_SETCURSORS = 0x0057

COR_CIANO = (34, 211, 238)    # #22d3ee
COR_AZUL = (99, 140, 255)     # #638cff
COR_ROXO = (168, 85, 247)     # #a855f7

_WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t,
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
)


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


class _ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", _WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


def _configurar_win32():
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    kernel32 = ctypes.windll.kernel32

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int
    user32.UpdateLayeredWindow.argtypes = [
        wintypes.HWND, wintypes.HDC, ctypes.POINTER(_POINT), ctypes.POINTER(_SIZE),
        wintypes.HDC, ctypes.POINTER(_POINT), wintypes.COLORREF,
        ctypes.POINTER(_BLENDFUNCTION), wintypes.DWORD,
    ]
    user32.UpdateLayeredWindow.restype = wintypes.BOOL
    user32.PeekMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT
    ]
    user32.PeekMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.CreateIconIndirect.argtypes = [ctypes.POINTER(_ICONINFO)]
    user32.CreateIconIndirect.restype = wintypes.HICON
    user32.SetSystemCursor.argtypes = [wintypes.HICON, wintypes.DWORD]
    user32.SetSystemCursor.restype = wintypes.BOOL
    user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.LPVOID, wintypes.UINT]
    user32.SystemParametersInfoW.restype = wintypes.BOOL

    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL
    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC, ctypes.POINTER(_BITMAPINFO), wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
    ]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.CreateBitmap.argtypes = [ctypes.c_int, ctypes.c_int, wintypes.UINT, wintypes.UINT, wintypes.LPVOID]
    gdi32.CreateBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteObject.restype = wintypes.BOOL

    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    return user32, gdi32, kernel32


def obter_posicao_cursor():
    """Retorna a posição real (x, y) atual do cursor do Windows via GetCursorPos."""
    try:
        pt = _POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
    except Exception:
        pass
    return 0, 0


def aplicar_click_through(hwnd):
    """Aplica flags Win32 para janela em camadas 32-bit, topmost e 100% click-through."""
    if not hwnd:
        return 0
    user32 = ctypes.windll.user32
    estilo_atual = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    novo_estilo = estilo_atual | CLICK_THROUGH_FLAGS
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, novo_estilo)
    return novo_estilo


def imagem_rgba_para_bgra_premult(img):
    """Converte Pillow RGBA para buffer BGRA pré-multiplicado exigido por UpdateLayeredWindow (ULW_ALPHA)."""
    arr = np.asarray(img.convert("RGBA"), dtype=np.uint16)
    alpha = arr[:, :, 3:4]
    rgb_pre = (arr[:, :, :3] * alpha + 127) // 255
    bgra = np.empty((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
    bgra[:, :, 0] = rgb_pre[:, :, 2]  # B
    bgra[:, :, 1] = rgb_pre[:, :, 1]  # G
    bgra[:, :, 2] = rgb_pre[:, :, 0]  # R
    bgra[:, :, 3] = alpha[:, :, 0]    # A
    return bgra.tobytes()


def desenhar_cursor_jarvis_rgba(tamanho=32):
    """Desenha cursor ponteiro/retícula brilhante ciano-azul-roxo em memória (RGBA)."""
    s = max(24, int(tamanho))
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    dg = ImageDraw.Draw(glow)

    ponta = (2, 2)
    seta = [
        ponta,
        (2, int(s * 0.78)),
        (int(s * 0.27), int(s * 0.60)),
        (int(s * 0.44), int(s * 0.88)),
        (int(s * 0.56), int(s * 0.82)),
        (int(s * 0.39), int(s * 0.54)),
        (int(s * 0.68), int(s * 0.52)),
    ]
    # Halo luminoso roxo/ciano ao redor do ponteiro
    dg.polygon(seta, fill=(*COR_ROXO, 150), outline=(*COR_CIANO, 220))
    dg.ellipse((0, 0, 12, 12), outline=(*COR_CIANO, 200), width=2)
    glow = glow.filter(ImageFilter.GaussianBlur(radius=2.0))

    draw = ImageDraw.Draw(img)
    draw.polygon(seta, fill=(*COR_AZUL, 245), outline=(*COR_CIANO, 255))
    # Retícula central brilhante próxima à ponta
    draw.ellipse((1, 1, 7, 7), fill=(244, 248, 255, 255), outline=(*COR_CIANO, 255))
    return Image.alpha_composite(glow, img)


def criar_hcursor_rgba(img, hotspot_x=2, hotspot_y=2):
    """Cria um HCURSOR real do Windows em memória usando CreateIconIndirect."""
    user32, gdi32, _ = _configurar_win32()
    rgba = img.convert("RGBA")
    w, h = rgba.size

    hdc_screen = user32.GetDC(0)
    hbm_color = None
    hbm_mask = None
    try:
        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h  # Top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0

        bits_ptr = ctypes.c_void_p()
        hbm_color = gdi32.CreateDIBSection(
            hdc_screen, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits_ptr), None, 0
        )
        if not hbm_color or not bits_ptr.value:
            return None
        bgra = imagem_rgba_para_bgra_premult(rgba)
        ctypes.memmove(bits_ptr.value, bgra, len(bgra))

        mask_stride = ((w + 15) // 16) * 2
        mask_buf = (ctypes.c_ubyte * (mask_stride * h))()
        hbm_mask = gdi32.CreateBitmap(w, h, 1, 1, mask_buf)
        if not hbm_mask:
            return None

        info = _ICONINFO()
        info.fIcon = False
        info.xHotspot = int(hotspot_x)
        info.yHotspot = int(hotspot_y)
        info.hbmMask = hbm_mask
        info.hbmColor = hbm_color
        return user32.CreateIconIndirect(ctypes.byref(info))
    finally:
        if hbm_color:
            gdi32.DeleteObject(hbm_color)
        if hbm_mask:
            gdi32.DeleteObject(hbm_mask)
        if hdc_screen:
            user32.ReleaseDC(0, hdc_screen)


def aplicar_cursor_jarvis():
    """Substitui os cursores reais do Windows (OCR_NORMAL e OCR_HAND) pelo ponteiro do J.A.R.V.I.S."""
    try:
        user32, _, _ = _configurar_win32()
        img = desenhar_cursor_jarvis_rgba(32)
        ok_any = False
        for ocr_id in (OCR_NORMAL, OCR_HAND):
            hcur = criar_hcursor_rgba(img, hotspot_x=2, hotspot_y=2)
            if hcur:
                if user32.SetSystemCursor(hcur, ocr_id):
                    ok_any = True
        return ok_any
    except Exception:
        return False


def restaurar_cursor_windows():
    """Restaura imediatamente os cursores padrão do Windows via SystemParametersInfoW(SPI_SETCURSORS)."""
    try:
        user32, _, _ = _configurar_win32()
        return bool(user32.SystemParametersInfoW(SPI_SETCURSORS, 0, None, 0))
    except Exception:
        return False


def renderizar_quadro_argb(w, h, t, cur_x=0, cur_y=0, rotulo="JARVIS", anotacao=None):
    """Renderiza somente as ondas líquidas suaves e anti-aliased nas 4 bordas da tela (paleta Jarvis)."""
    escala = 4
    sw = max(64, w // escala)
    sh = max(64, h // escala)

    glow_small = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    dg = ImageDraw.Draw(glow_small)
    camadas = (
        ((*COR_ROXO, 155), 5, 0.0, 2.0, 2.6),
        ((*COR_AZUL, 185), 3, 1.4, 2.4, 2.0),
        ((*COR_CIANO, 210), 2, 2.8, 2.8, 1.4),
    )
    passo = 16
    for cor, esp, fase, amp, margem in camadas:
        pts_top = [
            (min(x, sw - 1), max(0.5, margem + math.sin(x * 0.045 + t * 2.2 + fase) * amp))
            for x in range(0, sw + passo, passo)
        ]
        dg.line(pts_top, fill=cor, width=esp, joint="curve")

        pts_bot = [
            (min(x, sw - 1), min(sh - 1.5, sh - 1 - margem - math.cos(x * 0.045 - t * 2.0 + fase) * amp))
            for x in range(0, sw + passo, passo)
        ]
        dg.line(pts_bot, fill=cor, width=esp, joint="curve")

        pts_left = [
            (max(0.5, margem + math.sin(y * 0.05 - t * 2.1 + fase) * amp), min(y, sh - 1))
            for y in range(0, sh + passo, passo)
        ]
        dg.line(pts_left, fill=cor, width=esp, joint="curve")

        pts_right = [
            (min(sw - 1.5, sw - 1 - margem - math.cos(y * 0.05 + t * 2.3 + fase) * amp), min(y, sh - 1))
            for y in range(0, sh + passo, passo)
        ]
        dg.line(pts_right, fill=cor, width=esp, joint="curve")

    glow_small = glow_small.filter(ImageFilter.GaussianBlur(radius=4.5))
    frame = glow_small.resize((w, h), Image.Resampling.BILINEAR)
    if isinstance(anotacao, dict) and "x" in anotacao and "y" in anotacao:
        ax = max(12, min(w - 12, int(anotacao["x"])))
        ay = max(12, min(h - 12, int(anotacao["y"])))
        txt = str(anotacao.get("rotulo") or "").strip()[:42]
        df = ImageDraw.Draw(frame)
        pulso = int(round(4.0 * math.sin(t * 6.0)))
        r_ext = max(14, 24 + pulso)
        r_int = 9
        # Anel externo pulsante roxo/ciano + retícula click-through estilo Skydive
        df.ellipse((ax - r_ext, ay - r_ext, ax + r_ext, ay + r_ext), outline=(*COR_ROXO, 210), width=3)
        df.ellipse((ax - r_int, ay - r_int, ax + r_int, ay + r_int), outline=(*COR_CIANO, 245), width=2)
        df.line((ax - r_ext - 6, ay, ax - r_int - 2, ay), fill=(*COR_CIANO, 235), width=2)
        df.line((ax + r_int + 2, ay, ax + r_ext + 6, ay), fill=(*COR_CIANO, 235), width=2)
        df.line((ax, ay - r_ext - 6, ax, ay - r_int - 2), fill=(*COR_CIANO, 235), width=2)
        df.line((ax, ay + r_int + 2, ax, ay + r_ext + 6), fill=(*COR_CIANO, 235), width=2)
        if txt:
            lx = min(w - 220, ax + r_ext + 10)
            ly = max(12, ay - 14)
            bw = min(210, max(64, len(txt) * 7 + 18))
            df.rounded_rectangle((lx, ly, lx + bw, ly + 24), radius=8, fill=(10, 15, 28, 220), outline=(*COR_CIANO, 225), width=1)
            df.text((lx + 9, ly + 6), txt, fill=(235, 248, 255, 255))
    return frame


VK_ESCAPE = 0x1B
_ABORTO_EVT = threading.Event()


class DetectorDuploEsc:
    """Detecta dois toques rápidos na tecla Esc (< janela_s) para interromper automação na hora (estilo Skydive)."""

    def __init__(self, janela_s=0.85):
        self.janela_s = float(janela_s)
        self._ultimo_toque = 0.0
        self._pressionado_antes = False

    def registrar_toque(self, agora=None) -> bool:
        t = time.monotonic() if agora is None else float(agora)
        if self._ultimo_toque > 0.0 and (t - self._ultimo_toque) <= self.janela_s:
            self._ultimo_toque = 0.0
            return True
        self._ultimo_toque = t
        return False

    def atualizar_estado_tecla(self, pressionado: bool, agora=None) -> bool:
        disparou = False
        if pressionado and not self._pressionado_antes:
            disparou = self.registrar_toque(agora=agora)
        self._pressionado_antes = bool(pressionado)
        return disparou


def aborto_solicitado() -> bool:
    return _ABORTO_EVT.is_set()


def limpar_aborto():
    _ABORTO_EVT.clear()


def disparar_aborto():
    _ABORTO_EVT.set()
    overlay.forcar_encerramento()


class JarvisOverlay:
    """Bordas líquidas 32-bit ARGB + anotação visual de alvo + kill-switch Duplo Esc + cursor real Win32."""

    def __init__(self):
        self._lock = threading.Lock()
        self._refcount = 0
        self._ativo = False
        self._cursor_trocado = False
        self._rotulo = "JARVIS"
        self._alvo = None
        self._anotacao = None
        self._anotacao_expira = 0.0
        self._on_abort = None
        self._thread = None
        self._parar_evt = threading.Event()
        self._pronto_evt = threading.Event()

    def definir_callback_aborto(self, callback):
        with self._lock:
            self._on_abort = callback

    def definir_anotacao(self, x, y, rotulo="", duracao_s=1.8):
        with self._lock:
            self._anotacao = {"x": int(x), "y": int(y), "rotulo": str(rotulo or "").strip()}
            self._anotacao_expira = time.monotonic() + max(0.3, float(duracao_s))

    def apontar(self, x, y, rotulo="", duracao_s=1.8):
        """Mostra retícula pulsante click-through em (x, y) por duracao_s segundos sem bloquear o PC."""
        self.definir_anotacao(x, y, rotulo=rotulo, duracao_s=duracao_s)
        self.ativar(rotulo=rotulo or "JARVIS", alvo=(x, y))

        def _ocultar():
            time.sleep(max(0.3, float(duracao_s)))
            self.desativar()

        threading.Thread(target=_ocultar, name="JarvisPointTimer", daemon=True).start()

    def forcar_encerramento(self):
        """Interrompe imediatamente overlay, restaura cursor Win32 e notifica callback de aborto."""
        cb = None
        worker = None
        precisa_restaurar = False
        with self._lock:
            self._refcount = 0
            self._ativo = False
            self._alvo = None
            self._anotacao = None
            self._parar_evt.set()
            worker = self._thread
            self._thread = None
            cb = self._on_abort
            if self._cursor_trocado:
                self._cursor_trocado = False
                precisa_restaurar = True
        try:
            if worker and worker.is_alive() and worker is not threading.current_thread():
                worker.join(timeout=0.5)
        finally:
            if precisa_restaurar:
                restaurar_cursor_windows()
        if callable(cb):
            try:
                cb()
            except Exception:
                pass

    @property
    def ativo(self):
        with self._lock:
            return self._ativo

    def ativar(self, rotulo="JARVIS", alvo=None):
        precisa_trocar_cursor = False
        with self._lock:
            self._refcount += 1
            self._rotulo = str(rotulo or "JARVIS")
            if alvo is not None:
                self._alvo = (int(alvo[0]), int(alvo[1]))
            self._ativo = True
            if os.getenv("JARVIS_NO_OVERLAY") == "1":
                return
            if not self._cursor_trocado:
                self._cursor_trocado = True
                precisa_trocar_cursor = True
            if self._thread is None or not self._thread.is_alive():
                self._parar_evt.clear()
                self._pronto_evt.clear()
                self._thread = threading.Thread(
                    target=self._executar_win32, name="JarvisOverlayARGB", daemon=True
                )
                self._thread.start()
        if precisa_trocar_cursor:
            aplicar_cursor_jarvis()
        self._pronto_evt.wait(timeout=0.4)

    def atualizar_alvo(self, x, y, rotulo=None):
        with self._lock:
            self._alvo = (int(x), int(y))
            if rotulo is not None:
                self._rotulo = str(rotulo)

    def desativar(self):
        worker = None
        precisa_restaurar = False
        with self._lock:
            if self._refcount > 0:
                self._refcount -= 1
            if self._refcount > 0:
                return
            self._ativo = False
            self._alvo = None
            self._parar_evt.set()
            worker = self._thread
            self._thread = None
            if self._cursor_trocado:
                self._cursor_trocado = False
                precisa_restaurar = True
        try:
            if worker and worker.is_alive() and worker is not threading.current_thread():
                worker.join(timeout=0.8)
        finally:
            if precisa_restaurar:
                restaurar_cursor_windows()

    def _executar_win32(self):
        hwnd = None
        hdc_screen = None
        hdc_mem = None
        hbitmap = None
        old_obj = None
        try:
            user32, gdi32, kernel32 = _configurar_win32()
            hinstance = kernel32.GetModuleHandleW(None)
            w = int(user32.GetSystemMetrics(SM_CXSCREEN)) or 1920
            h = int(user32.GetSystemMetrics(SM_CYSCREEN)) or 1080

            def _wndproc(h_wnd, msg, wparam, lparam):
                return user32.DefWindowProcW(h_wnd, msg, wparam, lparam)

            wndproc_cb = _WNDPROC(_wndproc)
            class_name = f"JarvisOverlayARGB_{threading.get_ident()}"
            wc = _WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
            wc.lpfnWndProc = wndproc_cb
            wc.hInstance = hinstance
            wc.lpszClassName = class_name
            user32.RegisterClassExW(ctypes.byref(wc))

            hwnd = user32.CreateWindowExW(
                CLICK_THROUGH_FLAGS,
                class_name,
                "J.A.R.V.I.S. Overlay",
                WS_POPUP | WS_VISIBLE,
                0,
                0,
                w,
                h,
                0,
                0,
                hinstance,
                None,
            )
            if not hwnd:
                self._pronto_evt.set()
                return
            aplicar_click_through(hwnd)

            hdc_screen = user32.GetDC(0)
            hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)

            bmi = _BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = w
            bmi.bmiHeader.biHeight = -h
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = 0

            bits_ptr = ctypes.c_void_p()
            hbitmap = gdi32.CreateDIBSection(
                hdc_mem, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits_ptr), None, 0
            )
            if not hbitmap or not bits_ptr.value:
                self._pronto_evt.set()
                return
            old_obj = gdi32.SelectObject(hdc_mem, hbitmap)

            pt_dst = _POINT(0, 0)
            pt_src = _POINT(0, 0)
            sz = _SIZE(w, h)
            blend = _BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
            msg = wintypes.MSG()
            buf_size = w * h * 4

            self._pronto_evt.set()
            inicio = time.monotonic()
            esc_det = DetectorDuploEsc(janela_s=0.85)

            while not self._parar_evt.is_set():
                while user32.PeekMessageW(ctypes.byref(msg), hwnd, 0, 0, PM_REMOVE):
                    if msg.message == WM_QUIT:
                        self._parar_evt.set()
                        break
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))

                # Kill-switch instantâneo estilo Skydive: 2 toques em Esc abortam a automação na hora
                try:
                    esc_down = bool(user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000)
                    if esc_det.atualizar_estado_tecla(esc_down):
                        _ABORTO_EVT.set()
                        cb = None
                        with self._lock:
                            self._refcount = 0
                            self._ativo = False
                            self._anotacao = None
                            cb = self._on_abort
                        self._parar_evt.set()
                        if callable(cb):
                            threading.Thread(target=cb, daemon=True).start()
                        break
                except Exception:
                    pass

                agora_mono = time.monotonic()
                t = agora_mono - inicio
                with self._lock:
                    anot_cur = self._anotacao if (self._anotacao and agora_mono <= self._anotacao_expira) else None
                img = renderizar_quadro_argb(w, h, t, anotacao=anot_cur)
                bgra = imagem_rgba_para_bgra_premult(img)
                ctypes.memmove(bits_ptr.value, bgra, buf_size)
                user32.UpdateLayeredWindow(
                    hwnd,
                    hdc_screen,
                    ctypes.byref(pt_dst),
                    ctypes.byref(sz),
                    hdc_mem,
                    ctypes.byref(pt_src),
                    0,
                    ctypes.byref(blend),
                    ULW_ALPHA,
                )
                self._parar_evt.wait(0.036)
        except Exception:
            self._pronto_evt.set()
        finally:
            try:
                user32, gdi32, _ = _configurar_win32()
                if hdc_mem and old_obj:
                    gdi32.SelectObject(hdc_mem, old_obj)
                if hbitmap:
                    gdi32.DeleteObject(hbitmap)
                if hdc_mem:
                    gdi32.DeleteDC(hdc_mem)
                if hdc_screen:
                    user32.ReleaseDC(0, hdc_screen)
                if hwnd:
                    user32.DestroyWindow(hwnd)
            except Exception:
                pass
            precisa_restaurar = False
            with self._lock:
                if self._cursor_trocado and self._refcount == 0:
                    self._cursor_trocado = False
                    precisa_restaurar = True
            if precisa_restaurar:
                restaurar_cursor_windows()


overlay = JarvisOverlay()
atexit.register(lambda: restaurar_cursor_windows() if overlay._cursor_trocado else None)


@contextmanager
def controle_visual(rotulo="JARVIS", alvo=None):
    """Exibe bordas líquidas ARGB + cursor real do J.A.R.V.I.S. + kill-switch Duplo Esc e restaura tudo no finally."""
    if overlay._refcount == 0:
        limpar_aborto()
    overlay.ativar(rotulo=rotulo, alvo=alvo)
    try:
        yield overlay
    finally:
        overlay.desativar()

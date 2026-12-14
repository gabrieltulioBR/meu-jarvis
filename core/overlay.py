"""Overlay visual click-through 32-bit ARGB (UpdateLayeredWindow) do J.A.R.V.I.S."""
import ctypes
from ctypes import wintypes
import math
import os
import threading
import time
from contextlib import contextmanager

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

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

COR_CIANO = (34, 211, 238)    # #22d3ee
COR_AZUL = (99, 140, 255)     # #638cff
COR_ROXO = (168, 85, 247)     # #a855f7
COR_TEXTO = (244, 248, 255, 255)
COR_FUNDO_TAG = (13, 19, 34, 224)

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

    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL
    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC, ctypes.POINTER(_BITMAPINFO), wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
    ]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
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


_FONTE_CACHE = None


def _obter_fonte(tamanho=12):
    global _FONTE_CACHE
    if _FONTE_CACHE is not None:
        return _FONTE_CACHE
    for caminho in (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
    ):
        if os.path.isfile(caminho):
            try:
                _FONTE_CACHE = ImageFont.truetype(caminho, tamanho)
                return _FONTE_CACHE
            except Exception:
                pass
    _FONTE_CACHE = ImageFont.load_default()
    return _FONTE_CACHE


def renderizar_quadro_argb(w, h, t, cur_x, cur_y, rotulo="JARVIS"):
    """Renderiza moldura líquida anti-aliased nas 4 bordas + halo azul e pílula JARVIS no cursor."""
    escala = 4
    sw = max(64, w // escala)
    sh = max(64, h // escala)

    # 1) Brilho líquido suave nas 4 bordas em 1/4 de resolução + GaussianBlur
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

    # 2) Halo azul suave ao redor da posição real do cursor do Windows
    pulso = 2.0 * math.sin(t * 4.0)
    cx = int(max(0, min(w - 1, cur_x)))
    cy = int(max(0, min(h - 1, cur_y)))
    raio_box = 42
    patch_sz = raio_box * 2
    halo = Image.new("RGBA", (patch_sz, patch_sz), (0, 0, 0, 0))
    dh = ImageDraw.Draw(halo)
    r_ext = 20 + pulso
    r_mid = 13 + pulso * 0.5
    dh.ellipse(
        (raio_box - r_ext, raio_box - r_ext, raio_box + r_ext, raio_box + r_ext),
        outline=(*COR_ROXO, 180),
        width=4,
    )
    dh.ellipse(
        (raio_box - r_mid, raio_box - r_mid, raio_box + r_mid, raio_box + r_mid),
        outline=(*COR_CIANO, 230),
        width=3,
    )
    halo_blur = halo.filter(ImageFilter.GaussianBlur(radius=3.5))
    halo_comp = Image.alpha_composite(halo_blur, halo)
    frame.alpha_composite(halo_comp, dest=(max(0, cx - raio_box), max(0, cy - raio_box)))

    # 3) Pílula anti-aliased "JARVIS" próxima ao cursor real
    draw = ImageDraw.Draw(frame)
    draw.ellipse((cx - 10, cy - 10, cx + 10, cy + 10), outline=(*COR_CIANO, 230), width=2)
    draw.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), fill=(*COR_AZUL, 240))

    texto_tag = str(rotulo or "JARVIS").strip()[:28]
    fonte = _obter_fonte(12)
    bbox_txt = draw.textbbox((0, 0), texto_tag, font=fonte)
    tw = max(44, bbox_txt[2] - bbox_txt[0])
    th = max(14, bbox_txt[3] - bbox_txt[1])
    tag_w = tw + 22
    tag_h = th + 12
    tx = min(max(14, cx + 18), max(14, w - tag_w - 14))
    ty = min(max(14, cy + 18), max(14, h - tag_h - 14))

    draw.rounded_rectangle(
        (tx, ty, tx + tag_w, ty + tag_h),
        radius=tag_h // 2,
        fill=COR_FUNDO_TAG,
        outline=(*COR_CIANO, 220),
        width=2,
    )
    draw.text(
        (tx + (tag_w - tw) / 2, ty + (tag_h - th) / 2 - 1),
        texto_tag,
        fill=COR_TEXTO,
        font=fonte,
    )
    return frame


class JarvisOverlay:
    """Gerencia o overlay Win32 32-bit ARGB (UpdateLayeredWindow) com desligamento automático."""

    def __init__(self):
        self._lock = threading.Lock()
        self._refcount = 0
        self._ativo = False
        self._rotulo = "JARVIS"
        self._alvo = None
        self._thread = None
        self._parar_evt = threading.Event()
        self._pronto_evt = threading.Event()

    @property
    def ativo(self):
        with self._lock:
            return self._ativo

    def ativar(self, rotulo="JARVIS", alvo=None):
        with self._lock:
            self._refcount += 1
            self._rotulo = str(rotulo or "JARVIS")
            if alvo is not None:
                self._alvo = (int(alvo[0]), int(alvo[1]))
            self._ativo = True
            if os.getenv("JARVIS_NO_OVERLAY") == "1":
                return
            if self._thread is None or not self._thread.is_alive():
                self._parar_evt.clear()
                self._pronto_evt.clear()
                self._thread = threading.Thread(
                    target=self._executar_win32, name="JarvisOverlayARGB", daemon=True
                )
                self._thread.start()
        self._pronto_evt.wait(timeout=0.4)

    def atualizar_alvo(self, x, y, rotulo=None):
        with self._lock:
            self._alvo = (int(x), int(y))
            if rotulo is not None:
                self._rotulo = str(rotulo)

    def desativar(self):
        worker = None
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
        if worker and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=0.8)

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
            bmi.bmiHeader.biHeight = -h  # Top-down DIB
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = 0  # BI_RGB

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

            while not self._parar_evt.is_set():
                while user32.PeekMessageW(ctypes.byref(msg), hwnd, 0, 0, PM_REMOVE):
                    if msg.message == WM_QUIT:
                        self._parar_evt.set()
                        break
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))

                with self._lock:
                    rotulo = self._rotulo

                # Acompanha a posição REAL do cursor do Windows
                cur_x, cur_y = obter_posicao_cursor()
                t = time.monotonic() - inicio

                img = renderizar_quadro_argb(w, h, t, cur_x, cur_y, rotulo=rotulo)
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


overlay = JarvisOverlay()


@contextmanager
def controle_visual(rotulo="JARVIS", alvo=None):
    """Exibe o overlay 32-bit ARGB enquanto a ação de controle roda e oculta ao concluir."""
    overlay.ativar(rotulo=rotulo, alvo=alvo)
    try:
        yield overlay
    finally:
        overlay.desativar()

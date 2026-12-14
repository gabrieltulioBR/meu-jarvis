"""Overlay visual click-through de controle remoto do J.A.R.V.I.S. (Windows)."""
import ctypes
import math
import os
import threading
import time
from contextlib import contextmanager

GWL_EXSTYLE = -20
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

CHROMA_KEY = "#010101"
COR_CIANO = "#22d3ee"
COR_AZUL = "#638cff"
COR_ROXO = "#a855f7"
COR_TEXTO = "#f4f8ff"
COR_FUNDO_TAG = "#0d1322"


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def obter_posicao_cursor():
    """Retorna a posição atual (x, y) do mouse no Windows."""
    try:
        pt = _POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
    except Exception:
        pass
    return 0, 0


def aplicar_click_through(hwnd):
    """Aplica flags Win32 para janela transparente, sempre no topo e 100% click-through."""
    if not hwnd:
        return 0
    user32 = ctypes.windll.user32
    estilo_atual = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    novo_estilo = estilo_atual | CLICK_THROUGH_FLAGS
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, novo_estilo)
    return novo_estilo


class JarvisOverlay:
    """Gerencia a moldura de ondas líquidas nas 4 bordas e o cursor indicador 'J.A.R.V.I.S.'."""

    def __init__(self):
        self._lock = threading.Lock()
        self._refcount = 0
        self._ativo = False
        self._rotulo = "J.A.R.V.I.S."
        self._alvo = None
        self._thread = None
        self._parar_evt = threading.Event()
        self._pronto_evt = threading.Event()

    @property
    def ativo(self):
        with self._lock:
            return self._ativo

    def ativar(self, rotulo="J.A.R.V.I.S.", alvo=None):
        with self._lock:
            self._refcount += 1
            self._rotulo = str(rotulo or "J.A.R.V.I.S.")
            if alvo is not None:
                self._alvo = (int(alvo[0]), int(alvo[1]))
            self._ativo = True
            if os.getenv("JARVIS_NO_OVERLAY") == "1":
                return
            if self._thread is None or not self._thread.is_alive():
                self._parar_evt.clear()
                self._pronto_evt.clear()
                self._thread = threading.Thread(
                    target=self._executar_tk, name="JarvisOverlay", daemon=True
                )
                self._thread.start()
        self._pronto_evt.wait(timeout=0.35)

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

    def _desenhar_quadro(self, canvas, w, h, t, cur_x, cur_y, rotulo):
        canvas.delete("all")
        # 3 camadas finas de ondas líquidas nas 4 bordas na paleta oficial do Jarvis
        camadas = (
            (COR_ROXO, 5, 0.0, 2.2, 6.0),
            (COR_AZUL, 3, 1.3, 3.0, 4.5),
            (COR_CIANO, 2, 2.6, 3.8, 3.0),
        )
        passo = 48

        for cor, largura, fase, amp, margem in camadas:
            # Borda superior
            pts_top = []
            for x in range(0, w + passo, passo):
                xx = min(x, w)
                y = margem + math.sin(xx * 0.012 + t * 2.4 + fase) * amp
                pts_top.extend((xx, max(1.0, y)))
            canvas.create_line(*pts_top, fill=cor, width=largura, smooth=True)

            # Borda inferior
            pts_bot = []
            for x in range(0, w + passo, passo):
                xx = min(x, w)
                y = h - margem - math.cos(xx * 0.012 - t * 2.1 + fase) * amp
                pts_bot.extend((xx, min(h - 1.0, y)))
            canvas.create_line(*pts_bot, fill=cor, width=largura, smooth=True)

            # Borda esquerda
            pts_left = []
            for y in range(0, h + passo, passo):
                yy = min(y, h)
                x = margem + math.sin(yy * 0.014 - t * 2.2 + fase) * amp
                pts_left.extend((max(1.0, x), yy))
            canvas.create_line(*pts_left, fill=cor, width=largura, smooth=True)

            # Borda direita
            pts_right = []
            for y in range(0, h + passo, passo):
                yy = min(y, h)
                x = w - margem - math.cos(yy * 0.014 + t * 2.5 + fase) * amp
                pts_right.extend((min(w - 1.0, x), yy))
            canvas.create_line(*pts_right, fill=cor, width=largura, smooth=True)

        # Indicador azul brilhante do cursor + etiqueta J.A.R.V.I.S.
        pulso = 2.5 * math.sin(t * 4.2)
        r_ext = 17 + pulso
        r_mid = 11 + pulso * 0.5
        canvas.create_oval(
            cur_x - r_ext, cur_y - r_ext, cur_x + r_ext, cur_y + r_ext,
            outline=COR_ROXO, width=2,
        )
        canvas.create_oval(
            cur_x - r_mid, cur_y - r_mid, cur_x + r_mid, cur_y + r_mid,
            outline=COR_CIANO, width=2.5,
        )
        canvas.create_oval(
            cur_x - 4, cur_y - 4, cur_x + 4, cur_y + 4,
            fill=COR_AZUL, outline=COR_CIANO, width=1.5,
        )

        texto_tag = (rotulo or "J.A.R.V.I.S.")[:34]
        tag_w = max(92, len(texto_tag) * 7 + 20)
        tag_h = 24
        tx = min(max(14, cur_x + 18), max(14, w - tag_w - 14))
        ty = min(max(14, cur_y + 18), max(14, h - tag_h - 14))
        canvas.create_rectangle(
            tx, ty, tx + tag_w, ty + tag_h,
            fill=COR_FUNDO_TAG, outline=COR_CIANO, width=1.5,
        )
        canvas.create_text(
            tx + tag_w / 2, ty + tag_h / 2,
            text=texto_tag, fill=COR_TEXTO, font=("Segoe UI", 9, "bold"),
        )

    def _executar_tk(self):
        root = None
        try:
            import tkinter as tk

            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            root.configure(bg=CHROMA_KEY)
            root.wm_attributes("-transparentcolor", CHROMA_KEY)

            w = root.winfo_screenwidth()
            h = root.winfo_screenheight()
            root.geometry(f"{w}x{h}+0+0")

            canvas = tk.Canvas(
                root, width=w, height=h, bg=CHROMA_KEY, highlightthickness=0, bd=0
            )
            canvas.pack(fill="both", expand=True)
            root.update_idletasks()

            hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
            aplicar_click_through(hwnd)
            self._pronto_evt.set()

            cx, cy = obter_posicao_cursor()
            inicio = time.monotonic()

            def tick():
                nonlocal cx, cy
                if self._parar_evt.is_set():
                    try:
                        root.destroy()
                    except Exception:
                        pass
                    return
                with self._lock:
                    alvo = self._alvo
                    rotulo = self._rotulo
                tx, ty = alvo if alvo is not None else obter_posicao_cursor()
                cx += (tx - cx) * 0.38
                cy += (ty - cy) * 0.38
                t = time.monotonic() - inicio
                try:
                    self._desenhar_quadro(canvas, w, h, t, cx, cy, rotulo)
                except Exception:
                    pass
                root.after(33, tick)

            tick()
            root.mainloop()
        except Exception:
            self._pronto_evt.set()
        finally:
            if root is not None:
                try:
                    root.destroy()
                except Exception:
                    pass


overlay = JarvisOverlay()


@contextmanager
def controle_visual(rotulo="J.A.R.V.I.S.", alvo=None):
    """Exibe o overlay enquanto a ação de controle do PC roda e garante desligamento automático."""
    overlay.ativar(rotulo=rotulo, alvo=alvo)
    try:
        yield overlay
    finally:
        overlay.desativar()

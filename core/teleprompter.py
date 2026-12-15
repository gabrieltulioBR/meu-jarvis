"""Teleprompter flutuante nativo do J.A.R.V.I.S. (inspirado no f/textream).

Abre sob demanda em janela translúcida sempre no topo, invisível em gravações/prints (WDA_EXCLUDEFROMCAPTURE),
com rolagem suave controlada por teclado (Espaço = pausar, ↑/↓ = velocidade, +/- = fonte, R = topo, Esc = fechar).
0 dependências extras, 0 MB de RAM quando fechado.
"""
import ctypes
import threading

WDA_EXCLUDEFROMCAPTURE = 0x00000011


def _ocultar_da_captura_hwnd(hwnd: int):
    try:
        if hwnd:
            ctypes.windll.user32.SetWindowDisplayAffinity(int(hwnd), WDA_EXCLUDEFROMCAPTURE)
    except Exception:
        pass


def _executar_janela_teleprompter(texto: str, velocidade: float = 1.0, tamanho_fonte: int = 24):
    import tkinter as tk

    root = tk.Tk()
    root.title("J.A.R.V.I.S. Teleprompter")
    root.configure(bg="#090d16")
    root.attributes("-topmost", True)
    try:
        root.attributes("-alpha", 0.90)
    except Exception:
        pass

    sw = root.winfo_screenwidth()
    w = min(780, max(480, int(sw * 0.46)))
    h = 260
    x = max(20, (sw - w) // 2)
    y = 66
    root.geometry(f"{w}x{h}+{x}+{y}")
    root.update_idletasks()
    _ocultar_da_captura_hwnd(root.winfo_id())

    estado = {
        "pausado": False,
        "velocidade": max(0.3, min(4.0, float(velocidade or 1.0))),
        "fonte": max(16, min(42, int(tamanho_fonte or 24))),
        "y_off": 90.0,
    }

    barra = tk.Frame(root, bg="#0f172a", height=30)
    barra.pack(fill="x", side="top")
    lbl_info = tk.Label(
        barra,
        text="J.A.R.V.I.S. Teleprompter • [Espaço] Pausar  [↑/↓] Velocidade  [+/-] Fonte  [R] Topo  [Esc] Fechar",
        bg="#0f172a",
        fg="#7dd3fc",
        font=("Segoe UI", 9, "bold"),
        padx=10,
    )
    lbl_info.pack(side="left", pady=4)

    canvas = tk.Canvas(root, bg="#090d16", highlightthickness=0)
    canvas.pack(fill="both", expand=True)

    # Linha guia central de leitura
    canvas.create_line(18, 86, w - 18, 86, fill="#22d3ee", width=1, dash=(4, 4))
    texto_id = canvas.create_text(
        w // 2,
        int(estado["y_off"]),
        text=str(texto or "").strip(),
        fill="#f1f5f9",
        font=("Segoe UI", estado["fonte"], "bold"),
        width=w - 56,
        anchor="n",
        justify="center",
    )

    def _atualizar_titulo():
        st = "PAUSADO" if estado["pausado"] else f"{estado['velocidade']:.1f}x"
        lbl_info.config(
            text=f"Teleprompter ({st} • {estado['fonte']}pt) • [Espaço] Pausar  [↑/↓] Vel.  [+/-] Fonte  [R] Topo  [Esc] Fechar"
        )

    def _tick():
        if not root.winfo_exists():
            return
        if not estado["pausado"]:
            estado["y_off"] -= 1.05 * estado["velocidade"]
            canvas.coords(texto_id, w // 2, estado["y_off"])
            bbox = canvas.bbox(texto_id)
            if bbox and bbox[3] < 40:
                estado["pausado"] = True
                _atualizar_titulo()
        root.after(33, _tick)

    def _on_key(ev):
        k = (ev.keysym or "").lower()
        if k == "escape":
            root.destroy()
        elif k == "space":
            estado["pausado"] = not estado["pausado"]
            _atualizar_titulo()
        elif k == "up":
            estado["velocidade"] = min(4.0, estado["velocidade"] + 0.25)
            _atualizar_titulo()
        elif k == "down":
            estado["velocidade"] = max(0.3, estado["velocidade"] - 0.25)
            _atualizar_titulo()
        elif k in ("plus", "equal", "kp_add"):
            estado["fonte"] = min(42, estado["fonte"] + 2)
            canvas.itemconfig(texto_id, font=("Segoe UI", estado["fonte"], "bold"))
            _atualizar_titulo()
        elif k in ("minus", "kp_subtract"):
            estado["fonte"] = max(16, estado["fonte"] - 2)
            canvas.itemconfig(texto_id, font=("Segoe UI", estado["fonte"], "bold"))
            _atualizar_titulo()
        elif k == "r":
            estado["y_off"] = 90.0
            estado["pausado"] = False
            canvas.coords(texto_id, w // 2, estado["y_off"])
            _atualizar_titulo()

    root.bind("<Key>", _on_key)
    _atualizar_titulo()
    root.after(450, _tick)
    root.mainloop()


def abrir_teleprompter(texto: str, velocidade: float = 1.0, tamanho_fonte: int = 24) -> str:
    """Inicia o teleprompter flutuante (invisível em gravações) em thread separada sem travar o J.A.R.V.I.S."""
    txt = str(texto or "").strip()
    if not txt:
        return "Informe o roteiro/texto para exibir no teleprompter."
    threading.Thread(
        target=_executar_janela_teleprompter,
        args=(txt, velocidade, tamanho_fonte),
        daemon=True,
        name="jarvis-teleprompter",
    ).start()
    return "Teleprompter flutuante aberto no topo da tela (invisível para gravações). Use Espaço para pausar, ↑/↓ para velocidade e Esc para fechar."

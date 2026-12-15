"""Gera e aplica o ícone nativo da Orbe do J.A.R.V.I.S. (substitui o ícone padrão do Python na barra de tarefas)."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import math

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ICON_PATH = ROOT / "ui" / "jarvis_icon.ico"

WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040


def gerar_icone_jarvis(destino: Path | None = None, forcar: bool = False) -> Path:
    """Desenha a Orbe luminosa (obsidian + aurora azul/roxa Ender + núcleo ciano) e salva .ico multi-resolução."""
    alvo = Path(destino) if destino else ICON_PATH
    if alvo.is_file() and not forcar and alvo.stat().st_size > 2048:
        return alvo

    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cx, cy = size // 2, size // 2

    # Fundo circular preto obsidian com leve halo Ender-Aurora
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((14, 14, size - 14, size - 14), fill=(59, 130, 246, 130))
    gd.ellipse((32, 22, size - 22, size - 32), fill=(124, 58, 237, 135))
    glow = glow.filter(ImageFilter.GaussianBlur(14))
    img = Image.alpha_composite(img, glow)

    base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(base)
    bd.ellipse((18, 18, size - 18, size - 18), fill=(6, 9, 18, 255), outline=(56, 189, 248, 220), width=5)
    img = Image.alpha_composite(img, base)

    # Núcleo de plasma aurora (azul royal + violeta Ender + ciano)
    core = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core)
    cd.ellipse((54, 48, 198, 192), fill=(37, 99, 235, 195))
    cd.ellipse((78, 72, 206, 200), fill=(139, 92, 246, 185))
    cd.ellipse((72, 64, 178, 170), fill=(34, 211, 238, 210))
    cd.ellipse((98, 92, 158, 152), fill=(224, 247, 255, 245))
    core = core.filter(ImageFilter.GaussianBlur(10))
    img = Image.alpha_composite(img, core)

    # Anéis holográficos nítidos estilo J.A.R.V.I.S.
    rings = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rings)
    rd.arc((36, 36, size - 36, size - 36), start=20, end=210, fill=(34, 211, 238, 230), width=5)
    rd.arc((48, 48, size - 48, size - 48), start=220, end=350, fill=(168, 85, 247, 220), width=4)
    for ang_deg in (45, 165, 290):
        rad = math.radians(ang_deg)
        px = cx + int(84 * math.cos(rad))
        py = cy + int(84 * math.sin(rad))
        rd.ellipse((px - 5, py - 5, px + 5, py + 5), fill=(186, 230, 253, 255))
    img = Image.alpha_composite(img, rings)

    alvo.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(alvo), format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return alvo


def definir_app_id_windows(app_id: str = "Jarvis.Assistant.Desktop.2"):
    """Separa o processo do ícone padrão do Python na barra de tarefas do Windows."""
    try:
        fn = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
        fn.argtypes = [wintypes.LPCWSTR]
        fn.restype = ctypes.c_long
        fn(str(app_id))
    except Exception:
        pass


def aplicar_icone_janela(hwnd: int, caminho_ico: Path | None = None) -> bool:
    """Aplica o ícone .ico do J.A.R.V.I.S. no HWND Win32 com assinaturas 64-bit seguras (zero truncamento de ponteiro)."""
    if not hwnd:
        return False
    try:
        ico = gerar_icone_jarvis(caminho_ico)
        user32 = ctypes.windll.user32
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.SendMessageTimeoutW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
            wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
        ]
        user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t

        h_big = user32.LoadImageW(None, str(ico), IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
        h_small = user32.LoadImageW(None, str(ico), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        res = ctypes.c_size_t(0)
        if h_big:
            user32.SendMessageTimeoutW(int(hwnd), WM_SETICON, ICON_BIG, int(h_big), 0x0002, 250, ctypes.byref(res))
        if h_small:
            user32.SendMessageTimeoutW(int(hwnd), WM_SETICON, ICON_SMALL, int(h_small), 0x0002, 250, ctypes.byref(res))
        return bool(h_big or h_small)
    except Exception:
        return False

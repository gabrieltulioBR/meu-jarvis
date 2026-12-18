"""Primitivas Win32 de janelas (EnumWindows / WM_CLOSE), sem dependências além de ctypes/psutil.

Apps da Microsoft Store (UWP) no Windows 11 rodam dentro de um quadro do
ApplicationFrameHost.exe: o processo dono da janela visível NÃO é o app. O processo
real (ex.: CalculatorApp.exe) é dono da janela filha "Windows.UI.Core.CoreWindow".
Aqui expomos as duas informações para quem fecha apps nunca matar o
ApplicationFrameHost (derrubaria todos os apps da Store abertos).
"""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

WM_CLOSE = 0x0010
GW_OWNER = 4
CLASSE_QUADRO_UWP = "ApplicationFrameWindow"
CLASSE_CORE_UWP = "Windows.UI.Core.CoreWindow"
PROCESSO_QUADRO_UWP = "applicationframehost.exe"

_user32 = None


def _u32():
    """Instância própria de user32 (argtypes 64-bit sem mexer no ctypes.windll global)."""
    global _user32
    if _user32 is None:
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM), wintypes.LPARAM]
        u.EnumChildWindows.argtypes = [
            wintypes.HWND, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM), wintypes.LPARAM,
        ]
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.IsWindow.argtypes = [wintypes.HWND]
        u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetWindow.restype = wintypes.HWND
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        _user32 = u
    return _user32


_Callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _pid_de(hwnd) -> int:
    pid = wintypes.DWORD(0)
    _u32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _texto(hwnd) -> str:
    u = _u32()
    n = int(u.GetWindowTextLengthW(hwnd) or 0)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value.strip()


def _classe(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    _u32().GetClassNameW(hwnd, buf, 256)
    return buf.value


def _nome_processo(pid: int) -> str:
    try:
        import psutil

        return str(psutil.Process(int(pid)).name() or "")
    except Exception:
        return ""


def _pid_real_uwp(hwnd_quadro, pid_quadro: int) -> int:
    """PID do app de verdade dentro do quadro UWP (0 se o app estiver suspenso/sem CoreWindow)."""
    achado = []

    def _cb(filho, _):
        if _classe(filho) == CLASSE_CORE_UWP:
            pid = _pid_de(filho)
            if pid and pid != pid_quadro:
                achado.append(pid)
                return False
        return True

    try:
        _u32().EnumChildWindows(hwnd_quadro, _Callback(_cb), 0)
    except Exception:
        pass
    return achado[0] if achado else 0


def listar_janelas() -> list[dict]:
    """Janelas de topo visíveis, com título, sem dono. Para quadros UWP inclui o processo real.

    Cada item: {hwnd, pid, processo, titulo, classe, pid_real, processo_real}.
    Exclui as janelas do próprio Jarvis.
    """
    meu_pid = os.getpid()
    itens: list[dict] = []

    def _cb(hwnd, _):
        try:
            u = _u32()
            if not u.IsWindowVisible(hwnd) or u.GetWindow(hwnd, GW_OWNER):
                return True
            titulo = _texto(hwnd)
            if not titulo:
                return True
            pid = _pid_de(hwnd)
            if not pid or pid == meu_pid:
                return True
            classe = _classe(hwnd)
            processo = _nome_processo(pid)
            pid_real, processo_real = pid, processo
            if classe == CLASSE_QUADRO_UWP or processo.lower() == PROCESSO_QUADRO_UWP:
                pid_real = _pid_real_uwp(hwnd, pid)
                processo_real = _nome_processo(pid_real) if pid_real else ""
            itens.append(
                {
                    "hwnd": int(hwnd),
                    "pid": pid,
                    "processo": processo,
                    "titulo": titulo,
                    "classe": classe,
                    "pid_real": pid_real,
                    "processo_real": processo_real,
                }
            )
        except Exception:
            pass
        return True

    try:
        _u32().EnumWindows(_Callback(_cb), 0)
    except Exception:
        return []
    return itens


def enviar_wm_close(hwnd) -> bool:
    """Pede para a janela fechar como o botão X faria (o app pode perguntar se quer salvar)."""
    try:
        return bool(_u32().PostMessageW(int(hwnd), WM_CLOSE, 0, 0))
    except Exception:
        return False


def janela_aberta(hwnd) -> bool:
    try:
        u = _u32()
        return bool(u.IsWindow(int(hwnd))) and bool(u.IsWindowVisible(int(hwnd)))
    except Exception:
        return False

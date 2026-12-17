"""Launcher confiável do J.A.R.V.I.S. (rodar com .venv\\Scripts\\pythonw.exe).

- Instância única: se já houver um Jarvis rodando, só traz a barra flutuante para frente.
- Qualquer falha de boot (import, WebView2, etc.) vai para logs/startup.log e aparece
  numa caixa de mensagem — nunca morre em silêncio sob o pythonw.exe.
- Ao fechar a janela o processo termina de verdade (os._exit), sem threads fantasmas.

Uso: pythonw.exe jarvis_launcher.pyw [--aguardar-lock SEGUNDOS]
"""

from __future__ import annotations

import datetime as _dt
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "logs" / "startup.log"


def _log(msg: str) -> None:
    try:
        LOG.parent.mkdir(exist_ok=True)
        # Mantém o arquivo pequeno: corta para as últimas ~200 KB.
        if LOG.exists() and LOG.stat().st_size > 400_000:
            LOG.write_bytes(LOG.read_bytes()[-200_000:])
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"[{_dt.datetime.now():%Y-%m-%d %H:%M:%S}] pid={os.getpid()} {msg}\n")
    except OSError:
        pass


def _caixa_erro(texto: str) -> None:
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, texto, "J.A.R.V.I.S. — falha ao iniciar", 0x10 | 0x40000)
    except Exception:
        pass


def main() -> int:
    os.chdir(ROOT)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    # Modelos do Ollama (só fallback offline) ficam no J:, nunca no C: lotado.
    os.environ.setdefault("OLLAMA_MODELS", r"J:\IA\ollama_models")

    espera = 0.0
    if "--aguardar-lock" in sys.argv:
        try:
            espera = float(sys.argv[sys.argv.index("--aguardar-lock") + 1])
        except (IndexError, ValueError):
            espera = 15.0

    from core.instancia_unica import InstanciaUnica, pedir_para_mostrar

    lock = InstanciaUnica()
    limite = time.monotonic() + espera
    while not lock.adquirir():
        if time.monotonic() >= limite:
            if pedir_para_mostrar():
                _log("Já existe uma instância ativa: barra flutuante trazida para frente.")
                return 0
            _log("Porta de lock ocupada mas a instância não responde (processo travado?).")
            _caixa_erro(
                "Já existe um J.A.R.V.I.S. rodando, mas ele não respondeu.\n\n"
                "Rode Parar-Jarvis.cmd (na pasta do projeto) e abra de novo."
            )
            return 2
        time.sleep(0.5)

    _log(f"Boot iniciado ({sys.executable}).")
    try:
        import main as jarvis_main

        jarvis_main.iniciar(lock=lock)
        _log("Encerrado normalmente.")
        return 0
    except BaseException as exc:  # noqa: BLE001 - registrar QUALQUER falha de boot
        if isinstance(exc, SystemExit) and not exc.code:
            return 0
        _log("FALHA NO BOOT:\n" + traceback.format_exc())
        _caixa_erro(f"{type(exc).__name__}: {exc}\n\nDetalhes em:\n{LOG}")
        return 1
    finally:
        lock.liberar()


if __name__ == "__main__":
    codigo = main()
    # Garante que nenhuma thread não-daemon (worker, TTS, bridge) mantenha um processo fantasma.
    os._exit(codigo)

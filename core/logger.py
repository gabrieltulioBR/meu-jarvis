"""Caixa-preta de Observabilidade e Logs do J.A.R.V.I.S. (rotativo, sanitizado, 0 MB extra).

Centraliza todos os eventos e erros com arquivo/linha/traceback exatos em:
- logs/jarvis.log     -> linha do tempo completa (boot, voz/TTS, LLM, ferramentas, UI, rede)
- logs/erros.log      -> somente WARNING/ERROR/CRITICAL + tracebacks completos + erros JS do WebView2
- logs/crash_cpp.log  -> dump nativo do Python faulthandler em caso de Access Violation / crash C++

Todo texto gravado passa por sanitização automática para nunca gravar chaves de API ou tokens.
"""
import faulthandler
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re
import sys
import threading
import traceback

ROOT = Path(__file__).resolve().parents[1]
LOGS_DIR = ROOT / "logs"
LOG_GERAL = LOGS_DIR / "jarvis.log"
LOG_ERROS = LOGS_DIR / "erros.log"
LOG_CRASH = LOGS_DIR / "crash_cpp.log"

_PADRAO_SEGREDO = re.compile(
    r"(?:gsk_[A-Za-z0-9_\-]{10,}|AIza[0-9A-Za-z_\-]{15,}|nvapi-[A-Za-z0-9_\-]{10,}|"
    r"sk-or-v1-[A-Za-z0-9_\-]{10,}|sk-[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9_\-]{12,}|"
    r"github_pat_[A-Za-z0-9_\-]{12,}|(?<=Bearer\s)[A-Za-z0-9._\-]{12,})"
)

_INIT_LOCK = threading.Lock()
_INICIALIZADO = False
_CRASH_FH = None


def sanitizar_log(texto) -> str:
    return _PADRAO_SEGREDO.sub("[REDACTED]", str(texto or ""))


class _FiltroSanitizador(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            record.msg = sanitizar_log(msg)
            record.args = ()
        except Exception:
            pass
        return True


def inicializar_logs(ativar_faulthandler: bool = True) -> logging.Logger:
    """Configura handlers rotativos (2 MB x 3) + sys/threading excepthook + faulthandler C++."""
    global _INICIALIZADO, _CRASH_FH
    logger = logging.getLogger("jarvis")
    with _INIT_LOCK:
        if _INICIALIZADO:
            return logger
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        logger.setLevel(logging.DEBUG)
        logger.propagate = False

        fmt = logging.Formatter(
            "%(asctime)s | %(levelname)-7s | %(threadName)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        filtro = _FiltroSanitizador()

        h_geral = RotatingFileHandler(
            str(LOG_GERAL), maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8", delay=True
        )
        h_geral.setLevel(logging.INFO)
        h_geral.setFormatter(fmt)
        h_geral.addFilter(filtro)

        h_erros = RotatingFileHandler(
            str(LOG_ERROS), maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8", delay=True
        )
        h_erros.setLevel(logging.WARNING)
        h_erros.setFormatter(fmt)
        h_erros.addFilter(filtro)

        logger.handlers.clear()
        logger.addHandler(h_geral)
        logger.addHandler(h_erros)

        # Hook global para exceções não tratadas na thread principal
        orig_sys_hook = sys.excepthook

        def _sys_hook(exc_type, exc_val, exc_tb):
            tb_txt = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
            logger.critical("EXCECAO_NAO_TRATADA:\n%s", sanitizar_log(tb_txt))
            try:
                orig_sys_hook(exc_type, exc_val, exc_tb)
            except Exception:
                pass

        sys.excepthook = _sys_hook

        # Hook global para exceções em threads secundárias
        orig_th_hook = threading.excepthook

        def _th_hook(args):
            tb_txt = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
            nome_th = getattr(args.thread, "name", "Thread")
            logger.critical("EXCECAO_THREAD [%s]:\n%s", nome_th, sanitizar_log(tb_txt))
            try:
                orig_th_hook(args)
            except Exception:
                pass

        threading.excepthook = _th_hook

        # Dump nativo C++ / segfault / access violation em arquivo dedicado
        if ativar_faulthandler:
            try:
                _CRASH_FH = open(LOG_CRASH, "a", encoding="utf-8")
                faulthandler.enable(file=_CRASH_FH, all_threads=True)
            except Exception:
                pass

        _INICIALIZADO = True
        logger.info("=== SESSAO J.A.R.V.I.S. INICIADA (logs em %s) ===", LOGS_DIR)
        return logger


def get_logger(modulo: str = "core") -> logging.Logger:
    if not _INICIALIZADO:
        inicializar_logs(ativar_faulthandler=False)
    nome = modulo if str(modulo).startswith("jarvis") else f"jarvis.{modulo}"
    return logging.getLogger(nome)


def log_evento(modulo: str, mensagem: str):
    try:
        get_logger(modulo).info("%s", sanitizar_log(mensagem))
    except Exception:
        pass


def log_aviso(modulo: str, mensagem: str):
    try:
        get_logger(modulo).warning("%s", sanitizar_log(mensagem))
    except Exception:
        pass


def log_erro(modulo: str, contexto: str, exc: BaseException | None = None):
    """Grava erro com arquivo, linha e traceback completo em logs/erros.log e logs/jarvis.log."""
    try:
        lg = get_logger(modulo)
        if exc is not None:
            tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
            lg.error("%s | %s: %s\n%s", sanitizar_log(contexto), type(exc).__name__, sanitizar_log(exc), sanitizar_log(tb))
        else:
            lg.error("%s", sanitizar_log(contexto))
    except Exception:
        pass


def log_erro_frontend(origem: str, mensagem: str, arquivo: str = "", linha=None, stack: str = ""):
    """Registra erros de JavaScript/WebView2 vindos da UI diretamente em logs/erros.log."""
    try:
        loc = f"{arquivo}:{linha}" if arquivo else "ui"
        det = f"[JS:{origem}] {loc} -> {mensagem}"
        if stack:
            det += f"\n{stack[:1500]}"
        get_logger("ui").error("%s", sanitizar_log(det))
    except Exception:
        pass


def ler_ultimos_logs(linhas: int = 60, tipo: str = "erros") -> dict:
    """Lê as últimas N linhas de logs/erros.log, logs/jarvis.log ou logs/crash_cpp.log."""
    mapa = {"erros": LOG_ERROS, "geral": LOG_GERAL, "crash": LOG_CRASH}
    alvo = mapa.get(str(tipo or "erros").strip().lower(), LOG_ERROS)
    n = max(5, min(300, int(linhas or 60)))
    if not alvo.is_file():
        return {"ok": True, "arquivo": str(alvo), "linhas": 0, "texto": f"Nenhum registro ainda em {alvo.name}."}
    try:
        conteudo = alvo.read_text("utf-8", errors="ignore").splitlines()
        trecho = conteudo[-n:]
        return {
            "ok": True,
            "arquivo": str(alvo),
            "linhas": len(trecho),
            "texto": "\n".join(trecho) if trecho else f"Arquivo {alvo.name} está vazio.",
        }
    except Exception as exc:
        return {"ok": False, "arquivo": str(alvo), "linhas": 0, "texto": f"Erro ao ler log: {exc}"}

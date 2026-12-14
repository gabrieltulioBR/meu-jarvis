"""Síntese local Kokoro PT-BR (in-memory ou via ponte leve Python 3.12 .piper / Applio)."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
KOKORO_DIR = ROOT / "tiny-voca-ptbr-kokoro"
MODEL_ONNX = KOKORO_DIR / "model" / "tiny-voca-ptbr.onnx"
KOKORO_V1_ONNX = ROOT / "vozes" / "kokoro-v1.0.onnx"
KOKORO_V1_VOICES = ROOT / "vozes" / "voices-v1.0.bin"
APPLIO = Path(os.getenv("APPLIO_HOME", Path.home() / "AppData/Local/Applio"))

# Garante que o eSpeak NG no Windows esteja no PATH
ESPEAK_WIN = r"C:\Program Files\eSpeak NG"
if os.path.isdir(ESPEAK_WIN) and ESPEAK_WIN not in os.environ.get("PATH", ""):
    os.environ["PATH"] = ESPEAK_WIN + os.pathsep + os.environ.get("PATH", "")

_voice_instance = None
_kokoro_falhou_sessao = False
_runtime_disponivel_cache = None
_py312_bridge_cache = None


def resetar_estado_kokoro():
    global _voice_instance, _kokoro_falhou_sessao, _runtime_disponivel_cache, _py312_bridge_cache
    _voice_instance = None
    _kokoro_falhou_sessao = False
    _runtime_disponivel_cache = None
    _py312_bridge_cache = None


def _encontrar_ponte_python312():
    """Encontra um ambiente Python 3.12 (.piper ou Applio) com onnxruntime + soundfile + numpy."""
    global _py312_bridge_cache
    if _py312_bridge_cache is not None:
        return _py312_bridge_cache or None
    speak_py = KOKORO_DIR / "speak.py"
    if not speak_py.is_file():
        _py312_bridge_cache = ""
        return None
    candidatos = [
        ROOT / ".piper",
        APPLIO / "data/runtime/.venv",
    ]
    obrigatorios = ("onnxruntime", "soundfile", "numpy")
    for venv_dir in candidatos:
        py_exe = venv_dir / "Scripts" / "python.exe"
        site_pkgs = venv_dir / "Lib" / "site-packages"
        if py_exe.is_file() and site_pkgs.is_dir():
            if all((site_pkgs / m).exists() or (site_pkgs / f"{m}.py").exists() for m in obrigatorios):
                _py312_bridge_cache = str(py_exe)
                return _py312_bridge_cache
    _py312_bridge_cache = ""
    return None


def kokoro_runtime_disponivel() -> bool:
    global _runtime_disponivel_cache
    if _kokoro_falhou_sessao:
        return False
    if _runtime_disponivel_cache is not None:
        return _runtime_disponivel_cache
    direto_ok = (
        importlib.util.find_spec("soundfile") is not None
        and importlib.util.find_spec("onnxruntime") is not None
    )
    _runtime_disponivel_cache = direto_ok or bool(_encontrar_ponte_python312())
    return _runtime_disponivel_cache


def _modelo_kokoro_presente() -> bool:
    tiny_ok = MODEL_ONNX.is_file() and MODEL_ONNX.stat().st_size > 1_000_000
    v1_ok = KOKORO_V1_ONNX.is_file() and KOKORO_V1_VOICES.is_file()
    return tiny_ok or v1_ok


def kokoro_instalado() -> bool:
    if _kokoro_falhou_sessao:
        return False
    return _modelo_kokoro_presente() and kokoro_runtime_disponivel()


def _obter_voice_direta():
    global _voice_instance
    if _voice_instance is not None:
        return _voice_instance
    if str(KOKORO_DIR) not in sys.path:
        sys.path.insert(0, str(KOKORO_DIR))
    cwd_antigo = os.getcwd()
    try:
        os.chdir(str(KOKORO_DIR))
        from tiny_voca_ptbr import Voice

        _voice_instance = Voice()
        return _voice_instance
    finally:
        os.chdir(cwd_antigo)


def gerar_kokoro_wav(texto: str, destino_wav: str, genero: str = "M") -> bool:
    global _kokoro_falhou_sessao
    if _kokoro_falhou_sessao or not (texto or "").strip():
        return False
    if not _modelo_kokoro_presente():
        _kokoro_falhou_sessao = True
        return False
    if not kokoro_runtime_disponivel():
        _kokoro_falhou_sessao = True
        return False

    genero = "F" if str(genero).upper().startswith("F") else "M"
    destino = str(Path(destino_wav).resolve())
    os.makedirs(os.path.dirname(destino), exist_ok=True)

    # Tentativa 1: execução direta em memória
    if (
        importlib.util.find_spec("soundfile") is not None
        and importlib.util.find_spec("onnxruntime") is not None
    ):
        try:
            import soundfile as sf

            voice = _obter_voice_direta()
            audio, _ = voice.speak(texto.strip(), genero)
            sf.write(destino, audio, 24000, subtype="PCM_16")
            if os.path.isfile(destino) and os.path.getsize(destino) > 1024:
                return True
        except Exception:
            pass

    # Tentativa 2: worker JSON-RPC persistente (.piper Python 3.12 com auto-unload 60s)
    try:
        from core.ai_worker import sintetizar_kokoro_worker

        if sintetizar_kokoro_worker(texto.strip(), destino, genero=genero):
            return True
    except Exception:
        pass

    # Tentativa 3: fallback subprocesso Python 3.12 (.piper ou Applio)
    py_alt = _encontrar_ponte_python312()
    speak_py = KOKORO_DIR / "speak.py"
    if py_alt and speak_py.is_file():
        try:
            res = subprocess.run(
                [py_alt, str(speak_py), "--text", texto.strip(), "--voice", genero, "--output", destino],
                cwd=str(KOKORO_DIR),
                env=os.environ.copy(),
                capture_output=True,
                text=True,
                timeout=20,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if res.returncode == 0 and os.path.isfile(destino) and os.path.getsize(destino) > 1024:
                return True
        except Exception:
            pass

    _kokoro_falhou_sessao = True
    return False

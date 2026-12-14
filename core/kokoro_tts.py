import os
import sys
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KOKORO_DIR = ROOT / "tiny-voca-ptbr-kokoro"
MODEL_ONNX = KOKORO_DIR / "model" / "tiny-voca-ptbr.onnx"

# Garante que o eSpeak NG no Windows esteja no PATH
ESPEAK_WIN = r"C:\Program Files\eSpeak NG"
if os.path.isdir(ESPEAK_WIN) and ESPEAK_WIN not in os.environ.get("PATH", ""):
    os.environ["PATH"] = ESPEAK_WIN + os.pathsep + os.environ.get("PATH", "")

_voice_instance = None


def kokoro_instalado() -> bool:
    return MODEL_ONNX.is_file() and MODEL_ONNX.stat().st_size > 1_000_000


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
    if not kokoro_instalado() or not (texto or "").strip():
        return False
    genero = "F" if str(genero).upper().startswith("F") else "M"
    destino = str(Path(destino_wav).resolve())
    os.makedirs(os.path.dirname(destino), exist_ok=True)

    # Tentativa 1: execução direta em memória (mais rápida, >30x tempo real)
    try:
        import soundfile as sf
        voice = _obter_voice_direta()
        audio, _ = voice.speak(texto.strip(), genero)
        sf.write(destino, audio, 24000, subtype="PCM_16")
        return os.path.isfile(destino) and os.path.getsize(destino) > 500
    except Exception:
        pass

    # Tentativa 2: fallback via ambiente Python 3.12 (.piper) caso o .venv 3.15 não tenha wheel ONNX
    py_alt = ROOT / ".piper" / "Scripts" / "python.exe"
    speak_py = KOKORO_DIR / "speak.py"
    if py_alt.is_file() and speak_py.is_file():
        try:
            env = os.environ.copy()
            res = subprocess.run(
                [str(py_alt), str(speak_py), "--text", texto.strip(), "--voice", genero, "--output", destino],
                cwd=str(KOKORO_DIR),
                env=env,
                capture_output=True,
                text=True,
                timeout=25,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            return res.returncode == 0 and os.path.isfile(destino) and os.path.getsize(destino) > 500
        except Exception:
            pass
    return False

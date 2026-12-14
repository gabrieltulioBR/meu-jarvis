"""Baixa apenas a voz Faber e verifica a síntese local antes de habilitar."""
import json
from pathlib import Path
import subprocess
import tempfile
import urllib.request
import shutil
import wave

ROOT = Path(__file__).resolve().parents[1]
URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/faber/medium/"
NAME = "pt_BR-faber-medium.onnx"


def instalar():
    dest = ROOT / "vozes"
    dest.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        for nome in (NAME, NAME+".json", "MODEL_CARD"):
            path = Path(tmp) / nome
            print("Baixando", nome)
            with urllib.request.urlopen(URL + nome, timeout=45) as r, path.open("wb") as f:
                shutil.copyfileobj(r, f)
        model = Path(tmp) / NAME
        json.loads(Path(str(model) + ".json").read_text("utf-8"))
        if model.stat().st_size < 1000000:
            raise ValueError("Download do modelo incompleto")
        wav = Path(tmp) / "teste.wav"
        subprocess.run([ROOT/".piper/Scripts/piper.exe", "-m", model, "-f", wav],
                       input=b"Pronto, senhor.\n", check=True, timeout=40)
        with wave.open(str(wav)) as f:
            if f.getnframes() < 3000:
                raise ValueError("O Piper não produziu áudio")
        for nome in (NAME+".json", "MODEL_CARD", NAME):
            (Path(tmp) / nome).replace(dest / nome)


if __name__ == "__main__":
    instalar()

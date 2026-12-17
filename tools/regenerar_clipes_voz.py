"""Regenera os clipes de voz em cache (vozes/*.wav e vozes/clipes_studio/*.wav)
com a voz masculina pt-BR-AntonioNeural, aplicando o mesmo filtro FFmpeg usado
em tempo real por core/speech.py. Rodar manualmente após trocar a voz padrão."""
import asyncio
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import edge_tts  # noqa: E402

from core.speech import FFMPEG, FILTER, VOICES, CLIPES_STUDIO  # noqa: E402

HELLO = "Olá, em que posso ajudar?"
PREVIEW = "À sua disposição, Gabriel. O que manda hoje?"
VOZ = "pt-BR-AntonioNeural"


async def _tts(texto, mp3_destino, pitch_hz=-6, rate_pct=-2):
    voz = edge_tts.Communicate(
        texto, VOZ, rate=f"{rate_pct:+d}%", pitch=f"{pitch_hz:+d}Hz",
    )
    await voz.save(str(mp3_destino))


def _ffmpeg_filtrar(mp3_origem, wav_destino):
    ffmpeg_bin = FFMPEG if FFMPEG.exists() else "ffmpeg"
    subprocess.run(
        [str(ffmpeg_bin), "-loglevel", "error", "-y", "-i", str(mp3_origem), "-af", FILTER, str(wav_destino)],
        check=True,
    )


def gerar(texto, destino_wav, *, neutro=False):
    pitch, rate = (0, 0) if neutro else (-6, -2)
    with tempfile.TemporaryDirectory(prefix="jarvis-voz-") as tmp:
        mp3 = Path(tmp) / "base.mp3"
        asyncio.run(_tts(texto, mp3, pitch, rate))
        _ffmpeg_filtrar(mp3, destino_wav)
    tam = destino_wav.stat().st_size
    print(f"OK {destino_wav.relative_to(ROOT)} ({tam} bytes)")


def main():
    CLIPES_STUDIO.mkdir(parents=True, exist_ok=True)
    gerar(HELLO, VOICES / "saudacao.wav")
    gerar("Ok, senhor.", VOICES / "ok.wav")
    gerar("Desligando. Até logo, senhor.", VOICES / "desligando.wav")
    gerar(PREVIEW, VOICES / "rapida.wav")
    gerar(PREVIEW, VOICES / "rvc.wav", neutro=True)
    gerar(HELLO, VOICES / "saudacao_rvc.wav", neutro=True)

    gerar(HELLO, CLIPES_STUDIO / "saudacao.wav")
    gerar("Ok, senhor.", CLIPES_STUDIO / "ok.wav")
    gerar("Concluído, senhor.", CLIPES_STUDIO / "concluido.wav")
    gerar("Desligando. Até logo, senhor.", CLIPES_STUDIO / "desligando.wav")
    gerar(PREVIEW, CLIPES_STUDIO / "preview_studio.wav")


if __name__ == "__main__":
    main()

"""Analisador Multimodal de Áudio e Vídeo do J.A.R.V.I.S. (0 MB RAM em repouso).

- analisar_audio(caminho): converte qualquer áudio (.mp3, .wav, .ogg, .opus, .m4a, .aac, .flac)
  via ffmpeg (shell=False) para PCM 16 kHz mono e transcreve via Groq whisper-large-v3 (online)
  ou worker local faster-whisper small/int8 (offline).
- analisar_video(caminho, max_frames=6): extrai a faixa de áudio (transcrevendo o que é dito)
  e gera um storyboard HD 3x2 com timestamps visuais em JPEG subsampling=0 para o modelo de visão
  enxergar o vídeo e compreender a fala simultaneamente.
"""
import base64
import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

from PIL import Image, ImageDraw

from core.connectivity import esta_online
from core.tools.documents import resolver_caminho

FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EXT_AUDIO = {".mp3", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".flac", ".wma", ".webm"}
EXT_VIDEO = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".m4v"}


def _ffmpeg_bin() -> str:
    return shutil.which("ffmpeg") or str(Path.home() / "scoop/apps/ffmpeg/current/bin/ffmpeg.exe")


def _ffprobe_bin() -> str:
    return shutil.which("ffprobe") or str(Path.home() / "scoop/apps/ffmpeg/current/bin/ffprobe.exe")


def _resolver_midia(caminho: str, exts_validas: set[str]) -> Path | None:
    bruto = str(caminho or "").strip().strip('"').strip("'")
    if bruto and bruto.lower() not in ("ultimo", "último", "ultimo audio", "último áudio", "ultimo video", "último vídeo"):
        p = Path(bruto)
        if p.is_file():
            return p
        for pasta in ("downloads", "desktop", "documentos"):
            cand = Path(resolver_caminho(pasta, bruto))
            if cand.is_file():
                return cand

    # Busca o arquivo mais recente compatível em Downloads, Desktop e Videos
    candidatos = []
    pastas = [
        Path.home() / "Downloads",
        Path.home() / "Desktop",
        Path.home() / "Videos",
        Path.home() / "Music",
    ]
    for pasta in pastas:
        if not pasta.is_dir():
            continue
        try:
            for arq in pasta.iterdir():
                if arq.is_file() and arq.suffix.lower() in exts_validas:
                    if bruto and bruto.lower() not in ("ultimo", "último", "ultimo audio", "último áudio", "ultimo video", "último vídeo"):
                        if bruto.lower() not in arq.name.lower():
                            continue
                    candidatos.append((arq.stat().st_mtime, arq))
        except OSError:
            continue
    if candidatos:
        candidatos.sort(key=lambda x: x[0], reverse=True)
        return candidatos[0][1]
    return None


def _obter_duracao_s(arquivo: Path) -> float:
    try:
        r = subprocess.run(
            [_ffprobe_bin(), "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(arquivo)],
            capture_output=True, text=True, timeout=8, shell=False, creationflags=FLAGS,
        )
        return max(0.0, float((r.stdout or "0").strip()))
    except Exception:
        return 0.0


def _transcrever_wav_16k(wav_path: Path) -> str:
    """Transcreve WAV 16 kHz mono usando Groq whisper-large-v3 (online) ou Faster-Whisper local (offline)."""
    if not wav_path.is_file() or wav_path.stat().st_size < 512:
        return ""
    wav_bytes = wav_path.read_bytes()
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        pcm = w.readframes(w.getnframes())

    # 1) Online: Groq whisper-large-v3 (rápido e bilíngue)
    groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if groq_key and esta_online():
        try:
            from openai import OpenAI

            cli = OpenAI(api_key=groq_key, base_url="https://api.groq.com/openai/v1")
            res = cli.audio.transcriptions.create(
                model="whisper-large-v3",
                file=(wav_path.name, wav_bytes),
                timeout=25.0,
            )
            txt = (getattr(res, "text", "") or "").strip()
            if txt:
                return txt
        except Exception:
            pass

    # 2) Offline / fallback: Faster-Whisper no worker Python 3.12 (.piper)
    try:
        from core.ai_worker import transcrever_offline_worker

        txt_loc = transcrever_offline_worker(pcm)
        if txt_loc:
            return txt_loc.strip()
    except Exception:
        pass
    return ""


def analisar_audio(caminho: str = "ultimo") -> dict:
    """Analisa e transcreve qualquer arquivo de áudio (.mp3, .wav, .ogg, .opus, .m4a, etc.)."""
    arq = _resolver_midia(caminho, EXT_AUDIO)
    if arq is None:
        return {"ok": False, "texto": f"Não encontrei nenhum arquivo de áudio compatível para '{caminho}'."}

    dur = _obter_duracao_s(arq)
    with tempfile.TemporaryDirectory(prefix="jarvis-aud-") as tmp:
        wav_16k = Path(tmp) / "audio16k.wav"
        r = subprocess.run(
            [_ffmpeg_bin(), "-loglevel", "error", "-y", "-i", str(arq), "-vn", "-ac", "1", "-ar", "16000", "-t", "180", str(wav_16k)],
            capture_output=True, text=True, timeout=30, shell=False, creationflags=FLAGS,
        )
        if r.returncode != 0 or not wav_16k.is_file():
            return {"ok": False, "texto": f"Não consegui decodificar o áudio '{arq.name}'."}
        transcricao = _transcrever_wav_16k(wav_16k)

    dur_txt = f"{dur:.1f}s" if dur > 0 else "desconhecida"
    if transcricao:
        resumo = f"Áudio analisado: '{arq.name}' (duração {dur_txt}).\nTranscrição:\n{transcricao}"
    else:
        resumo = f"Áudio '{arq.name}' lido (duração {dur_txt}), mas não havia fala inteligível (pode ser música/ruído ou silêncio)."
    return {
        "ok": True,
        "arquivo": str(arq),
        "duracao_s": round(dur, 2),
        "transcricao": transcricao,
        "texto": resumo,
    }


def analisar_video(caminho: str = "ultimo", max_frames: int = 6) -> dict:
    """Analisa um vídeo extraindo transcrição de áudio + storyboard HD de keyframes com timestamps."""
    arq = _resolver_midia(caminho, EXT_VIDEO)
    if arq is None:
        return {"ok": False, "texto": f"Não encontrei nenhum arquivo de vídeo compatível para '{caminho}'."}

    dur = _obter_duracao_s(arq)
    n_frames = max(2, min(9, int(max_frames or 6)))
    transcricao = ""
    frames_imgs = []

    with tempfile.TemporaryDirectory(prefix="jarvis-vid-") as tmp:
        tmp_dir = Path(tmp)
        # 1) Extrai áudio (se houver) e transcreve
        wav_16k = tmp_dir / "faixa.wav"
        r_aud = subprocess.run(
            [_ffmpeg_bin(), "-loglevel", "error", "-y", "-i", str(arq), "-vn", "-ac", "1", "-ar", "16000", "-t", "180", str(wav_16k)],
            capture_output=True, timeout=30, shell=False, creationflags=FLAGS,
        )
        if r_aud.returncode == 0 and wav_16k.is_file() and wav_16k.stat().st_size > 1024:
            transcricao = _transcrever_wav_16k(wav_16k)

        # 2) Extrai keyframes igualmente espaçados ao longo do vídeo
        instantes = (
            [dur * (i + 0.5) / n_frames for i in range(n_frames)]
            if dur > 0.8
            else [0.0]
        )
        for idx, ts in enumerate(instantes):
            fp = tmp_dir / f"f{idx}.jpg"
            r_f = subprocess.run(
                [_ffmpeg_bin(), "-loglevel", "error", "-y", "-ss", f"{ts:.2f}", "-i", str(arq), "-frames:v", "1", "-q:v", "3", str(fp)],
                capture_output=True, timeout=15, shell=False, creationflags=FLAGS,
            )
            if r_f.returncode == 0 and fp.is_file():
                try:
                    im = Image.open(fp).convert("RGB")
                    frames_imgs.append((ts, im))
                except Exception:
                    pass

    if not frames_imgs:
        return {"ok": False, "texto": f"Não foi possível extrair frames do vídeo '{arq.name}'."}

    # Monta Storyboard HD (3 colunas x 2 linhas) com carimbo de tempo em cada quadro
    cols = min(3, len(frames_imgs))
    rows = (len(frames_imgs) + cols - 1) // cols
    cell_w, cell_h = 520, 300
    grid = Image.new("RGB", (cols * cell_w, rows * cell_h), (8, 10, 16))
    draw = ImageDraw.Draw(grid)
    for i, (ts, im) in enumerate(frames_imgs):
        r_i, c_i = divmod(i, cols)
        im_fit = im.copy()
        im_fit.thumbnail((cell_w - 8, cell_h - 8), Image.Resampling.LANCZOS)
        ox = c_i * cell_w + (cell_w - im_fit.width) // 2
        oy = r_i * cell_h + (cell_h - im_fit.height) // 2
        grid.paste(im_fit, (ox, oy))
        mm, ss = divmod(int(ts), 60)
        tag = f" {mm:02d}:{ss:02d} "
        draw.rectangle((c_i * cell_w + 8, r_i * cell_h + 8, c_i * cell_w + 68, r_i * cell_h + 26), fill=(10, 14, 24))
        draw.text((c_i * cell_w + 12, r_i * cell_h + 11), tag, fill=(226, 232, 244))

    buf = io.BytesIO()
    grid.save(buf, format="JPEG", quality=88, subsampling=0, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    dur_txt = f"{dur:.1f}s" if dur > 0 else "desconhecida"
    texto = (
        f"Vídeo analisado: '{arq.name}' (duração {dur_txt}, {len(frames_imgs)} quadros-chave em storyboard HD anexado).\n"
        + (f"Transcrição do áudio do vídeo:\n{transcricao}" if transcricao else "Áudio do vídeo: sem fala detectada ou vídeo mudo.")
    )
    return {
        "ok": True,
        "arquivo": str(arq),
        "duracao_s": round(dur, 2),
        "frames": len(frames_imgs),
        "transcricao": transcricao,
        "texto": texto,
        "screenshot_b64": b64,
    }

"""Síntese PT-BR híbrida (RVC oficial do J.A.R.V.I.S. com fallback offline automático)."""
from core.kokoro_tts import kokoro_instalado, gerar_kokoro_wav
import asyncio
import json
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from collections import OrderedDict

import edge_tts

ROOT = Path(__file__).resolve().parents[1]
VOICES = ROOT / "vozes"
APPLIO = Path(os.getenv("APPLIO_HOME", Path.home() / "AppData/Local/Applio"))
PYTHON = APPLIO / "data/runtime/.venv/Scripts/python.exe"
PIPER = ROOT / ".piper/Scripts/piper.exe"
MODEL = VOICES / "pt_BR-faber-medium.onnx"
FLAGS = subprocess.CREATE_NO_WINDOW
FFMPEG = Path.home() / "scoop/apps/ffmpeg/current/bin/ffmpeg.exe"
FILTER = ("aresample=24000,asetrate=21600,aresample=24000,atempo=1.10,"
          "highpass=f=65,bass=g=3:f=145,acompressor=threshold=0.08:ratio=2:"
          "attack=10:release=140:makeup=1.6,alimiter=limit=0.90")
MIX = "[0:a]aresample=48000,volume=1.4[a];[1:a]lowpass=f=6600[b];[a][b]amix=inputs=2:weights='0.33 0.67':duration=first,asetrate=43200,aresample=24000,atempo=1.12,highpass=f=65,bass=g=3:f=145,acompressor=threshold=0.09:ratio=2:attack=10:release=140:makeup=1.45,alimiter=limit=0.90"
HELLO = "Ok, senhor. Estou por aqui. Em que posso ajudar?"
PREVIEW = "À sua disposição, Gabriel. O que manda hoje?"


def limpar(texto):
    texto = re.sub(r"https?://\S+|\x60{3}.*?\x60{3}", " ", texto, flags=re.S)
    texto = re.sub(r"(?i)\bj\.?a\.?r\.?v\.?i\.?s\.?", "Járvis", texto)
    texto = re.sub(r"(\d)\.(\d)", r"\1,\2", texto)
    texto = re.sub(r"(\d{1,2}):(\d{2})\b", r"\1 horas e \2 minutos", texto)
    for palavra, voz in {"CPU": "cê pê u", "RAM": "ram", "GB": "gigabytes",
                         "VS Code": "vê ésse côude", "GitHub": "guít hâb",
                         "WhatsApp": "uáts áp", "YouTube": "iutúbe",
                         "ABNT": "a bê êne tê", "PDF": "pê dê éfe"}.items():
        texto = re.sub(r"\b" + palavra + r"\b", voz, texto, flags=re.I)
    texto = texto.replace("%", " por cento").replace("_", " ")
    return " ".join(re.sub(r"[^\w\s.,!?;:\-]", " ", texto).split())


def quebrar_frases(texto, limite=220, permitir_bloco_unico=False):
    """Divide o texto por sentenças (., !, ?) ou mantém contínuo quando curto/médio."""
    texto = " ".join((texto or "").split())
    if not texto:
        return []
    if permitir_bloco_unico and len(texto) <= 260:
        return [texto]
    brutas = re.split(r"(?<=[.!?])\s+", texto)
    resultado = []
    for sentenca in brutas:
        sentenca = sentenca.strip()
        if not sentenca:
            continue
        if len(sentenca) <= limite:
            resultado.append(sentenca)
            continue
        atual = ""
        for palavra in sentenca.split():
            if atual and len(atual) + 1 + len(palavra) > limite:
                resultado.append(atual)
                atual = palavra
            else:
                atual = f"{atual} {palavra}".strip()
        if atual:
            resultado.append(atual)
    return resultado


def piper_instalado():
    return PIPER.exists() and MODEL.exists() and MODEL.with_suffix(".onnx.json").exists()


def rvc_disponivel():
    return PYTHON.is_file() and (VOICES / "jarvis_weights.pt").is_file()


def rvc_padrao_disponivel():
    return rvc_disponivel() and (ROOT / ".piper").is_dir()


class Conversor:
    """Reutiliza um único processo aquecido e o libera depois de um minuto parado."""
    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.timer = None

    def fechar(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
            if self.proc:
                self.proc.kill()
                self.proc.wait(timeout=5)
                self.proc.stdin.close()
                self.proc.stdout.close()
                self.proc = None

    def converter(self, origem, saida, cancel):
        with self.lock:
            if self.timer:
                self.timer.cancel()
            if not self.proc or self.proc.poll() is not None:
                self.proc = subprocess.Popen(
                    [str(PYTHON), "-u", str(ROOT / "core/rvc_worker.py")],
                    cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, creationflags=FLAGS, text=True,
                    encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
            proc = self.proc
            resposta = queue.Queue()

            def ler():
                try:
                    line = proc.stdout.readline()
                    if line.startswith("ready "):
                        line = proc.stdout.readline()
                    resposta.put(line.startswith("ok "))
                except (ValueError, OSError):
                    resposta.put(False)

            proc.stdin.write(json.dumps(dict(src=str(origem), dst=str(saida))) + "\n")
            proc.stdin.flush()
            threading.Thread(target=ler, daemon=True).start()
            fim = time.monotonic() + 50
            while not cancel.is_set() and time.monotonic() < fim:
                try:
                    ok = resposta.get(timeout=0.1)
                    self.timer = threading.Timer(60, self.fechar)
                    self.timer.daemon = True
                    self.timer.start()
                    return ok
                except queue.Empty:
                    pass
            proc.kill()
            proc.wait(timeout=5)
            return False


async def _edge(texto, arquivo, cancel, timeout=2.5):
    voz = edge_tts.Communicate(
        texto,
        "pt-BR-AntonioNeural",
        rate="-2%",
        connect_timeout=min(2.0, timeout),
        receive_timeout=timeout,
        max_retries=0,
    )
    task = asyncio.create_task(voz.save(str(arquivo)))
    limite = time.monotonic() + float(timeout)
    try:
        while not task.done():
            if cancel.is_set() or time.monotonic() >= limite:
                raise TimeoutError
            await asyncio.wait([task], timeout=0.06)
        await task
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def _run(*args, data=None):
    subprocess.run([str(a) for a in args], input=data, check=True, timeout=12,
                   capture_output=True, creationflags=FLAGS)


def _gerar_sapi_offline(texto, destino_wav):
    """Fallback 100% local via Windows SAPI5 (System.Speech) quando Edge, Piper e Kokoro não estão disponíveis."""
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'pt*' } | Select-Object -First 1; "
        "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
        "$s.Rate = 0; "
        "$s.SetOutputToWaveFile($env:JARVIS_SAPI_WAV); "
        "$s.Speak($env:JARVIS_SAPI_TXT); "
        "$s.Dispose()"
    )
    env = {**os.environ, "JARVIS_SAPI_WAV": str(destino_wav), "JARVIS_SAPI_TXT": texto}
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=10, env=env, creationflags=FLAGS
        )
        p = Path(destino_wav)
        return res.returncode == 0 and p.is_file() and p.stat().st_size > 1000
    except Exception:
        return False


def _gerar_base_offline(texto, base_wav):
    """Gera áudio base 100% offline na ordem: Piper local -> Kokoro -> Windows SAPI5."""
    if piper_instalado():
        try:
            _run(PIPER, "-m", MODEL, "-f", base_wav, data=(texto + "\n").encode("utf-8"))
            if base_wav.is_file() and base_wav.stat().st_size > 500:
                return "piper"
        except Exception:
            pass
    if gerar_kokoro_wav(texto, str(base_wav), "M"):
        if base_wav.is_file() and base_wav.stat().st_size > 500:
            return "kokoro"
    if _gerar_sapi_offline(texto, base_wav):
        return "sapi"
    return None


class Sintese:
    def __init__(self):
        self.rvc = Conversor()
        self.cache = OrderedDict()
        self._kokoro_aviso_exibido = False

    def gerar_stream_com_texto(self, texto, modo, cancel, aviso, limite=220):
        """Sintetiza em fluxo contínuo produzindo pares (frase, wav) para rastrear o que já foi falado."""
        frases = quebrar_frases(
            texto,
            limite=limite,
            permitir_bloco_unico=(modo != "rvc"),
        )
        if not frases:
            return
        fila = queue.Queue(maxsize=3)
        fim = object()

        def produtor():
            try:
                for frase in frases:
                    if cancel.is_set():
                        break
                    wav = self.gerar(frase, modo, cancel, aviso)
                    if cancel.is_set():
                        break
                    if wav:
                        while not cancel.is_set():
                            try:
                                fila.put((frase, wav), timeout=0.05)
                                break
                            except queue.Full:
                                continue
            except Exception as exc:
                try:
                    fila.put(exc, timeout=0.2)
                except queue.Full:
                    pass
            finally:
                try:
                    fila.put(fim, timeout=0.2)
                except queue.Full:
                    pass

        worker = threading.Thread(target=produtor, daemon=True)
        worker.start()
        try:
            while not cancel.is_set():
                try:
                    item = fila.get(timeout=0.05)
                except queue.Empty:
                    if not worker.is_alive():
                        break
                    continue
                if item is fim:
                    break
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            worker.join(timeout=0.5)

    def gerar_stream(self, texto, modo, cancel, aviso, limite=220):
        """Compatibilidade: gera apenas os bytes WAV em fluxo contínuo."""
        for _, wav in self.gerar_stream_com_texto(texto, modo, cancel, aviso, limite=limite):
            yield wav

    def gerar(self, frase, modo, cancel, aviso):
        clipes = {HELLO: "saudacao", "Ok, senhor.": "ok", "Desligando.": "desligando",
                  PREVIEW: "rvc" if modo == "rvc" else "rapida"}
        if frase in clipes and modo not in ("piper", "kokoro_m", "kokoro_f"):
            arquivo = VOICES / (clipes[frase] + ".wav")
            if arquivo.is_file():
                return arquivo.read_bytes()
        texto = limpar(frase)
        if not texto or cancel.is_set():
            return None
        key = modo, texto
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        with tempfile.TemporaryDirectory(prefix="jarvis-") as temp:
            base = Path(temp) / "base.mp3"
            base_wav = Path(temp) / "base.wav"
            saida = Path(temp) / "fala.wav"
            convertido = Path(temp) / "convertido.wav"

            if modo in ("kokoro_m", "kokoro_f"):
                genero = "F" if modo == "kokoro_f" else "M"
                if gerar_kokoro_wav(texto, str(base_wav), genero):
                    if cancel.is_set():
                        return None
                    wav = base_wav.read_bytes()
                    if not cancel.is_set() and modo == key[0]:
                        self.cache[key] = wav
                        while len(self.cache) > 12:
                            self.cache.popitem(last=False)
                    return wav
                if cancel.is_set():
                    return None
                if not self._kokoro_aviso_exibido:
                    aviso("Kokoro indisponível. Usando voz padrão.")
                    self._kokoro_aviso_exibido = True
                modo = "rvc" if rvc_disponivel() else "rapida"

            if cancel.is_set():
                return None

            if modo == "piper":
                origem_off = _gerar_base_offline(texto, base_wav)
                if not origem_off:
                    return None
                base = base_wav
            elif modo in ("rapida", "rvc"):
                edge_ok = False
                try:
                    asyncio.run(_edge(texto, base, cancel, timeout=2.5 if modo == "rvc" else 4.5))
                    edge_ok = base.is_file() and base.stat().st_size > 200
                except Exception:
                    edge_ok = False
                if cancel.is_set():
                    return None
                if not edge_ok:
                    # Fallback automático 100% offline (Piper -> Kokoro -> SAPI5) sem exibir erro de rede
                    origem_off = _gerar_base_offline(texto, base_wav)
                    if not origem_off:
                        return None
                    base = base_wav

            if cancel.is_set():
                return None

            ffmpeg_bin = FFMPEG if FFMPEG.exists() else "ffmpeg"
            args = [ffmpeg_bin, "-loglevel", "error", "-y", "-i", base]

            if modo == "rvc":
                try:
                    ok = self.rvc.converter(base, convertido, cancel)
                except (OSError, subprocess.SubprocessError):
                    ok = False
                if cancel.is_set():
                    return None
                if ok and convertido.is_file() and convertido.stat().st_size > 500:
                    _run(*args, "-i", convertido, "-filter_complex", MIX, saida)
                else:
                    # Mesmo se o conversor RVC falhar pontualmente, entrega a voz tratada sem quebrar a fala
                    _run(*args, "-af", FILTER, saida)
            else:
                _run(*args, "-af", FILTER, saida)

            wav = saida.read_bytes()
            if not cancel.is_set() and modo == key[0]:
                self.cache[key] = wav
                while len(self.cache) > 12:
                    self.cache.popitem(last=False)
            return wav

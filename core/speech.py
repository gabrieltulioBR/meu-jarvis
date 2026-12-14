"""Síntese PT-BR híbrida com validação obrigatória de WAV e fallback sem silêncio."""
import asyncio
from collections import OrderedDict
import io
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import tempfile
import threading
import time
import wave

import edge_tts

from core.connectivity import esta_online, reportar_falha_rede, reportar_sucesso_rede
from core.kokoro_tts import gerar_kokoro_wav, kokoro_instalado

ROOT = Path(__file__).resolve().parents[1]
VOICES = ROOT / "vozes"
APPLIO = Path(os.getenv("APPLIO_HOME", Path.home() / "AppData/Local/Applio"))
PYTHON = APPLIO / "data/runtime/.venv/Scripts/python.exe"
PIPER = ROOT / ".piper/Scripts/piper.exe"
MODEL = VOICES / "pt_BR-faber-medium.onnx"
FLAGS = subprocess.CREATE_NO_WINDOW
FFMPEG = Path.home() / "scoop/apps/ffmpeg/current/bin/ffmpeg.exe"
FILTER = ("aresample=24000,highpass=f=65,acompressor=threshold=0.09:ratio=2:"
          "attack=10:release=140:makeup=1.2,alimiter=limit=0.92")
MIX = "[1:a]aresample=24000,highpass=f=65,lowpass=f=7600,acompressor=threshold=0.09:ratio=2:attack=10:release=140:makeup=1.15,alimiter=limit=0.92"
HELLO = "Ok, senhor. Estou por aqui. Em que posso ajudar?"
PREVIEW = "À sua disposição, Gabriel. O que manda hoje?"


def validar_wav(wav_bytes) -> bool:
    """Valida obrigatoriamente que o WAV existe, tem > 1024 bytes e frames PCM 16-bit válidos."""
    if not isinstance(wav_bytes, (bytes, bytearray)) or len(wav_bytes) <= 1024:
        return False
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as f:
            return (
                f.getsampwidth() == 2
                and f.getnchannels() in (1, 2)
                and f.getframerate() >= 8000
                and f.getnframes() > 200
            )
    except Exception:
        return False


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
    if permitir_bloco_unico and len(texto) <= 140:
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

    def converter(self, origem, saida, cancel, timeout_s=18.0):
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
            fim = time.monotonic() + float(timeout_s)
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
            self.proc = None
            return False


async def _edge(texto, arquivo, cancel, timeout=6):
    # edge-tts 7.4+ exige int para connect_timeout e receive_timeout!
    c_to = int(max(3, min(5, round(timeout))))
    r_to = int(max(5, round(timeout)))
    voz = edge_tts.Communicate(
        texto,
        "pt-BR-AntonioNeural",
        rate="+4%",
        connect_timeout=c_to,
        receive_timeout=r_to,
        max_retries=0,
    )
    task = asyncio.create_task(voz.save(str(arquivo)))
    limite = time.monotonic() + float(timeout)
    try:
        while not task.done():
            if cancel.is_set() or time.monotonic() >= limite:
                raise TimeoutError("Edge TTS timeout")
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
    """Fallback 100% local via Windows SAPI5 (System.Speech)."""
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
        return res.returncode == 0 and p.is_file() and validar_wav(p.read_bytes())
    except Exception:
        return False


def _gerar_base_offline(texto, base_wav, genero="M", cancel=None):
    """Gera áudio base 100% offline validado: Kokoro -> Piper local -> Windows SAPI5, respeitando cancel."""
    if cancel is not None and cancel.is_set():
        return None
    if gerar_kokoro_wav(texto, str(base_wav), genero):
        if base_wav.is_file() and validar_wav(base_wav.read_bytes()):
            return "kokoro"
    if cancel is not None and cancel.is_set():
        return None
    if piper_instalado():
        try:
            _run(PIPER, "-m", MODEL, "-f", base_wav, data=(texto + "\n").encode("utf-8"))
            if base_wav.is_file() and validar_wav(base_wav.read_bytes()):
                return "piper"
        except Exception:
            pass
    if cancel is not None and cancel.is_set():
        return None
    if _gerar_sapi_offline(texto, base_wav):
        return "sapi"
    return None


class Sintese:
    def __init__(self):
        self.rvc = Conversor()
        self.cache = OrderedDict()
        self._kokoro_aviso_exibido = False
        self.ultimo_motor = ""

    def gerar_stream_com_texto(self, texto, modo, cancel, aviso, limite=220):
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
                    if wav and validar_wav(wav):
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
        for _, wav in self.gerar_stream_com_texto(texto, modo, cancel, aviso, limite=limite):
            yield wav

    def _tratar_com_ffmpeg(self, base, saida, convertido=None):
        ffmpeg_bin = FFMPEG if FFMPEG.exists() else "ffmpeg"
        args = [ffmpeg_bin, "-loglevel", "error", "-y", "-i", base]
        try:
            if convertido is not None:
                _run(*args, "-i", convertido, "-filter_complex", MIX, saida)
            else:
                _run(*args, "-af", FILTER, saida)
            if saida.is_file():
                wav = saida.read_bytes()
                if validar_wav(wav):
                    return wav
        except Exception:
            pass
        # Se FFmpeg falhar mas a base já for um WAV válido, toca a base direto sem nunca ficar mudo!
        if base.is_file() and base.suffix.lower() == ".wav":
            bruto = base.read_bytes()
            if validar_wav(bruto):
                return bruto
        return None

    def gerar(self, frase, modo, cancel, aviso):
        clipes = {HELLO: "saudacao", "Ok, senhor.": "ok", "Desligando.": "desligando",
                  PREVIEW: "rvc" if modo == "rvc" else "rapida"}
        if frase in clipes and modo not in ("piper", "kokoro_m", "kokoro_f"):
            arquivo = VOICES / (clipes[frase] + ".wav")
            if arquivo.is_file():
                dados = arquivo.read_bytes()
                if validar_wav(dados):
                    self.ultimo_motor = "Jarvis RVC" if modo == "rvc" else "Edge Neural"
                    return dados
        texto = limpar(frase)
        if not texto or cancel.is_set():
            return None
        key = modo, texto
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]

        with tempfile.TemporaryDirectory(prefix="jarvis-") as temp:
            base_mp3 = Path(temp) / "base.mp3"
            base_wav = Path(temp) / "base.wav"
            saida = Path(temp) / "fala.wav"
            convertido = Path(temp) / "convertido.wav"
            base = None
            motor_base = ""

            # 1) Modo Kokoro direto (com fallback automático para Edge Neural -> SAPI5)
            if modo in ("kokoro_m", "kokoro_f"):
                genero = "F" if modo == "kokoro_f" else "M"
                if gerar_kokoro_wav(texto, str(base_wav), genero):
                    wav = base_wav.read_bytes() if base_wav.is_file() else b""
                    if not cancel.is_set() and validar_wav(wav):
                        self.ultimo_motor = "Kokoro Fem." if genero == "F" else "Kokoro Masc."
                        self.cache[key] = wav
                        while len(self.cache) > 12:
                            self.cache.popitem(last=False)
                        return wav
                if cancel.is_set():
                    return None
                modo = "rapida"

            # 2) Geração da base conforme modo e conectividade
            if modo == "piper":
                origem_off = _gerar_base_offline(texto, base_wav, cancel=cancel)
                if origem_off:
                    base = base_wav
                    motor_base = {"piper": "Piper local", "kokoro": "Kokoro PT-BR", "sapi": "SAPI5 local"}[origem_off]
            elif modo in ("rapida", "rvc"):
                edge_ok = False
                if esta_online():
                    try:
                        asyncio.run(_edge(texto, base_mp3, cancel, timeout=6.0))
                        edge_ok = base_mp3.is_file() and base_mp3.stat().st_size > 1024
                        if edge_ok:
                            reportar_sucesso_rede()
                            base = base_mp3
                            motor_base = "Edge Neural"
                    except TimeoutError:
                        edge_ok = False
                    except Exception as exc:
                        edge_ok = False
                        msg_low = str(exc or "").lower()
                        if isinstance(exc, OSError) or any(k in msg_low for k in ("connect", "dns", "network", "gaierror", "unreachable")):
                            reportar_falha_rede()
                if cancel.is_set():
                    return None
                if not edge_ok:
                    origem_off = _gerar_base_offline(texto, base_wav, cancel=cancel)
                    if origem_off:
                        base = base_wav
                        motor_base = {"piper": "Piper local", "kokoro": "Kokoro PT-BR", "sapi": "SAPI5 local"}[origem_off]

            if cancel.is_set() or base is None:
                # Última linha de defesa: SAPI5 local garantido
                if not cancel.is_set() and _gerar_sapi_offline(texto, base_wav):
                    wav = base_wav.read_bytes()
                    if validar_wav(wav):
                        self.ultimo_motor = "SAPI5 local"
                        return wav
                return None

            # 3) Conversão RVC (se falhar ou demorar, toca a base tratada sem nunca ficar mudo)
            wav = None
            if modo == "rvc":
                ok_rvc = False
                try:
                    ok_rvc = self.rvc.converter(base, convertido, cancel)
                except (OSError, subprocess.SubprocessError):
                    ok_rvc = False
                if cancel.is_set():
                    return None
                if ok_rvc and convertido.is_file() and validar_wav(convertido.read_bytes()):
                    wav = self._tratar_com_ffmpeg(base, saida, convertido=convertido)
                    if wav:
                        self.ultimo_motor = f"Jarvis RVC ({motor_base})"
                if wav is None:
                    wav = self._tratar_com_ffmpeg(base, saida)
                    if wav:
                        self.ultimo_motor = motor_base or "Edge Neural"
            else:
                wav = self._tratar_com_ffmpeg(base, saida)
                if wav:
                    self.ultimo_motor = motor_base or "Edge Neural"

            # 4) Validação final obrigatória + garantia anti-mudez
            if not validar_wav(wav):
                if _gerar_sapi_offline(texto, base_wav):
                    wav = base_wav.read_bytes()
                    self.ultimo_motor = "SAPI5 local"
                else:
                    return None

            if not cancel.is_set() and modo == key[0]:
                self.cache[key] = wav
                while len(self.cache) > 12:
                    self.cache.popitem(last=False)
            return wav

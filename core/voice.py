import array
import io
import json
import math
import os
import re
import threading
import time
import wave
from collections import deque
from statistics import median

import sounddevice as sd

from core.speech import ROOT, Sintese

WAKE = re.compile(r"^(?:(?:ei|oi|hey|ok|olá)[\s,]+)?(?:j[áa]rvi[sz]|jarves|j[áa]rvisse|j\.a\.r\.v\.i\.s\.?)(?=\W|$)[\s,.?!:;-]*", re.I)


def partes(texto, limite):
    atual = ""
    for palavra in texto.split():
        if atual and len(atual) + len(palavra) >= limite:
            yield atual
            atual = ""
        atual = (atual + " " + palavra).strip()
        if len(atual) > 32 and atual.endswith((".", "!", "?")):
            yield atual
            atual = ""
    if atual:
        yield atual


def tocar(wav, cancel, medidor=None):
    with wave.open(io.BytesIO(wav)) as f:
        if f.getsampwidth() != 2:
            raise ValueError("Áudio incompatível")
        with sd.RawOutputStream(samplerate=f.getframerate(), channels=f.getnchannels(),
                                dtype="int16", latency="low") as out:
            while not cancel.is_set() and (data := f.readframes(960)):
                out.write(data)
                if medidor:
                    # O HUD recebe apenas a intensidade do bloco que está tocando.
                    pcm = array.array("h", data)
                    rms = math.sqrt(sum(x*x for x in pcm) / len(pcm))
                    medidor(min(1.0, math.sqrt(rms / 5000)))
            if cancel.is_set():
                out.abort()


class VoiceEngine:
    def __init__(self, on_estado, on_transcript, on_comando, on_mic, ocupado, groq):
        self.estado, self.aviso, self.comando = on_estado, on_transcript, on_comando
        self.on_mic, self.ocupado = on_mic, ocupado
        self.groq = groq
        self.mic_ativo = self.falando = self.modo_wake = False
        self.estado_atual = "idle"
        self.modo = "rapida"
        self.sintese = Sintese()
        self.cancel = threading.Event()
        self.audio_lock = threading.Lock()
        self.mic_lock = threading.Lock()
        self.sessao = 0
        self.retomar = 0
        self.vosk = None
        self.tentar_groq = 0
        self.nivel = (0, 0)

    def _definir_estado(self, nome):
        self.estado_atual = nome
        self.estado(nome)

    def _medir(self, valor):
        self.nivel = (time.monotonic(), round(valor, 2))

    def _bloqueado_anti_eco(self):
        return (
            self.falando
            or self.estado_atual == "falando"
            or self.ocupado()
            or time.monotonic() < self.retomar
        )

    def repouso(self):
        if not self.ocupado() and not self.falando:
            self._definir_estado("ouvindo" if self.mic_ativo else "idle")

    def parar_audio(self):
        self.cancel.set()
        self._medir(0)
        self.retomar = time.monotonic() + 0.25
        self.falando = False
        self.repouso()

    def falar(self, texto, on_done=None):
        self.cancel.set()
        cancel = self.cancel = threading.Event()
        modo = self.modo
        if modo == "mudo":
            self.falando = False
            self.repouso()
            if on_done:
                on_done()
            return
        self.falando = True

        def executar():
            try:
                with self.audio_lock:
                    limite = 85 if modo == "rvc" else 190
                    self._definir_estado("gerando")
                    for wav in self.sintese.gerar_stream(texto[:1200], modo, cancel, self.aviso, limite=limite):
                        if cancel.is_set():
                            break
                        self._definir_estado("falando")
                        tocar(wav, cancel, self._medir)
            except Exception as exc:
                if not cancel.is_set():
                    self.aviso("Falha de áudio • " + type(exc).__name__)
            finally:
                if self.cancel is cancel and not cancel.is_set():
                    self._medir(0)
                    # Anti-eco: libera a escuta somente 250ms após terminar de falar
                    self.retomar = time.monotonic() + 0.25
                    self.falando = False
                    self.repouso()
                    if on_done:
                        on_done()

        threading.Thread(target=executar, daemon=True).start()

    def transcrever(self, pcm):
        if self.groq and time.monotonic() >= self.tentar_groq:
            try:
                buf = io.BytesIO()
                with wave.open(buf, "wb") as f:
                    f.setparams((1, 2, 16000, 0, "NONE", ""))
                    f.writeframes(pcm)
                res = self.groq.audio.transcriptions.create(
                    model="whisper-large-v3-turbo",
                    file=("audio.wav", buf.getvalue()),
                    language="pt",
                    timeout=6.0,
                    prompt=(
                        "Comandos para J.A.R.V.I.S., ABNT, PDF, WhatsApp, GitHub, "
                        "PowerShell, Alan Santos, abrir programas, Gabriel, Windows, "
                        "Premiere, After Effects, VS Code, Spotify, YouTube"
                    ),
                )
                return res.text.strip()
            except Exception:
                self.tentar_groq = time.monotonic() + 60
        import vosk
        if self.vosk is None:
            vosk.SetLogLevel(-1)
            self.vosk = vosk.Model(str(ROOT / "model-pt"))
        rec = vosk.KaldiRecognizer(self.vosk, 16000)
        rec.AcceptWaveform(pcm)
        return json.loads(rec.FinalResult()).get("text", "").strip()

    def alternar_microfone(self, ativo):
        if self.mic_ativo == bool(ativo):
            return
        self.sessao += 1
        self.mic_ativo = bool(ativo)
        self.on_mic(self.mic_ativo)
        if self.mic_ativo:
            threading.Thread(target=self._loop, args=(self.sessao,), daemon=True).start()
        else:
            self.aviso("")
            self.repouso()

    def _loop(self, sessao):
        def ler(stream):
            raw = bytes(stream.read(800)[0])
            samples = array.array("h", raw)
            return raw, math.sqrt(sum(x*x for x in samples) / len(samples))

        def atual():
            return self.mic_ativo and self.sessao == sessao

        try:
            with self.mic_lock, sd.RawInputStream(samplerate=16000, channels=1,
                    dtype="int16", blocksize=800) as stream:
                if not atual():
                    return
                self.repouso()
                self.aviso("Calibrando microfone…")
                base = max(170, min(2200, median(ler(stream)[1] for _ in range(8)) * 2.3))
                self.aviso("")
                antes = deque(maxlen=6)
                frames = []
                silencio = voz = 0
                while atual():
                    raw, rms = ler(stream)
                    if self._bloqueado_anti_eco():
                        antes.clear()
                        frames.clear()
                        silencio = voz = 0
                        continue
                    self._medir(min(1.0, math.sqrt(max(0, rms - base * .58) / 3900)))
                    if not frames:
                        antes.append(raw)
                        if rms <= base:
                            continue
                        frames = list(antes)
                        antes.clear()
                        self.aviso("Escutando…")
                    else:
                        frames.append(raw)
                    if rms > base * .72:
                        voz += 1
                        silencio = 0
                    else:
                        silencio += 1
                    if silencio < 11 and len(frames) < 300:
                        continue
                    pcm = b"".join(frames) if voz >= 4 else None
                    frames.clear()
                    silencio = voz = 0
                    if not pcm:
                        self.aviso("")
                        continue
                    if self._bloqueado_anti_eco():
                        self.aviso("")
                        continue
                    self.aviso("Transcrevendo…")
                    texto = self.transcrever(pcm)
                    if not atual() or self._bloqueado_anti_eco():
                        continue
                    self.aviso("")
                    if not texto.strip(" .?!,") or "amara.org" in texto.lower():
                        continue
                    if self.modo_wake and not WAKE.match(texto):
                        continue
                    self.comando(WAKE.sub("", texto) or "Jarvis")
        except Exception as exc:
            if atual():
                self.alternar_microfone(False)
                self.aviso("Microfone ou transcrição indisponível • " + type(exc).__name__)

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

import numpy as np
import sounddevice as sd

from core.speech import ROOT, Sintese

WAKE = re.compile(
    r"^(?:(?:ei|oi|hey|ok|olá)[\s,]+)?(?:j[áa]rvi[sz]|jarves|j[áa]rvisse|j\.a\.r\.v\.i\.s\.?)(?=\W|$)[\s,.?!:;-]*",
    re.I,
)
_SOLETRADO = re.compile(r"(?<!\w)(?:[A-Za-zÀ-ÿ]\.?(?:[\s\-]+)){2,}[A-Za-zÀ-ÿ]\.?(?!\w)")
_SIGLAS_MAIUSCULAS = {
    "ABNT", "PDF", "CPU", "RAM", "USB", "URL", "API", "SSH", "GIT", "SQL",
    "HTML", "CSS", "TCC", "GPT", "LLM", "STT", "TTS", "RVC", "HUD", "UIA",
    "CMD", "EXE", "PNG", "JPG", "WAV", "MP3", "MP4", "PIX", "CPF", "CNPJ",
}


def juntar_letras_soletradas(texto):
    """Junta sequências de letras soletradas isoladas (ex: 'H A L L A N' -> 'Hallan')."""
    if not texto:
        return ""

    def _substituir(match):
        bruto = match.group(0)
        letras = re.sub(r"[\s\-.]+", "", bruto)
        if len(letras) < 3:
            return bruto
        upper = letras.upper()
        if upper in _SIGLAS_MAIUSCULAS:
            return upper
        if any(c.isupper() for c in letras):
            return letras.capitalize()
        return letras.lower()

    return _SOLETRADO.sub(_substituir, str(texto))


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


def detectar_barge_in(rms, limiar_base, nivel_saida_rms):
    """Detecta voz do usuário acima do eco da caixa de som durante a fala do assistente."""
    return float(rms) > max(float(limiar_base) * 2.5, float(nivel_saida_rms) * 1.7)


def estimar_trecho_falado(frase, progresso):
    """Estima as palavras efetivamente reproduzidas de uma frase dada a fração [0..1] tocada."""
    palavras = str(frase or "").split()
    if not palavras or progresso <= 0.0:
        return ""
    if progresso >= 0.96:
        return " ".join(palavras)
    qtd = max(1, min(len(palavras), round(len(palavras) * progresso)))
    return " ".join(palavras[:qtd])


def gerar_bip_escuta(sr=24000, duracao_s=0.05, volume=0.08):
    """Gera um bip suave/discreto (~50 ms em volume baixo) sinalizando escuta pós-barge-in."""
    n = max(1, int(sr * duracao_s))
    t = np.linspace(0.0, duracao_s, n, endpoint=False, dtype=np.float32)
    freq = np.linspace(860.0, 1140.0, n, dtype=np.float32)
    fase = 2.0 * np.pi * np.cumsum(freq) / sr
    envelope = np.sin(np.linspace(0.0, np.pi, n, dtype=np.float32))
    return (np.sin(fase) * envelope * float(volume)).astype(np.float32)


def tocar_bip_escuta():
    """Reproduz bip discreto de escuta (~50 ms) sem bloquear o loop de captura."""
    try:
        tom = gerar_bip_escuta()
        sd.play(tom, samplerate=24000, blocking=False)
    except Exception:
        pass


def _parar_sd_seguro():
    try:
        sd.stop()
    except Exception:
        pass


class _StreamSaidaContinuo:
    """Mantém o mesmo RawOutputStream aberto entre trechos consecutivos (0 ms de pausa)."""

    def __init__(self):
        self.stream = None
        self.formato = None

    def obter(self, samplerate, channels):
        fmt = (samplerate, channels)
        if self.stream is not None and self.formato != fmt:
            self.fechar(abortar=False)
        if self.stream is None:
            self.stream = sd.RawOutputStream(
                samplerate=samplerate,
                channels=channels,
                dtype="int16",
                latency="low",
            )
            self.stream.start()
            self.formato = fmt
        return self.stream

    def fechar(self, abortar=False):
        if self.stream is not None:
            try:
                if abortar:
                    self.stream.abort()
                else:
                    self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
            self.formato = None


def tocar(wav, cancel, medidor=None, on_rms=None, stream_ctx=None, on_progresso=None):
    """Reproduz WAV int16 retornando a fração [0..1] efetivamente reproduzida antes de terminar/cortar."""
    progresso = 0.0
    with wave.open(io.BytesIO(wav)) as f:
        if f.getsampwidth() != 2:
            raise ValueError("Áudio incompatível")
        sr = f.getframerate()
        ch = f.getnchannels()
        total_frames = max(1, f.getnframes())
        frames_tocados = 0
        bytes_por_frame = ch * 2

        def _tocar_no_stream(out):
            nonlocal frames_tocados, progresso
            while not cancel.is_set() and (data := f.readframes(640)):
                out.write(data)
                frames_tocados += len(data) // bytes_por_frame
                progresso = min(1.0, frames_tocados / total_frames)
                if on_progresso:
                    on_progresso(progresso)
                pcm = array.array("h", data)
                rms = math.sqrt(sum(x * x for x in pcm) / len(pcm)) if pcm else 0.0
                if on_rms:
                    on_rms(rms)
                if medidor:
                    medidor(min(1.0, math.sqrt(rms / 5000)))

        if stream_ctx is not None:
            out = stream_ctx.obter(sr, ch)
            _tocar_no_stream(out)
            if cancel.is_set():
                stream_ctx.fechar(abortar=True)
                _parar_sd_seguro()
        else:
            with sd.RawOutputStream(
                samplerate=sr, channels=ch, dtype="int16", latency="low"
            ) as out:
                _tocar_no_stream(out)
                if cancel.is_set():
                    out.abort()
                    _parar_sd_seguro()
    if on_rms:
        on_rms(0.0)
    return progresso


class VoiceEngine:
    def __init__(self, on_estado, on_transcript, on_comando, on_mic, ocupado, groq):
        self.estado, self.aviso, self.comando = on_estado, on_transcript, on_comando
        self.on_mic, self.ocupado = on_mic, ocupado
        self.groq = groq
        self.mic_ativo = self.falando = self.modo_wake = False
        self.estado_atual = "idle"
        self.modo = "rvc"
        self.sintese = Sintese()
        self.cancel = threading.Event()
        self._turno_lock = threading.Lock()
        self._turno_id = 0
        self._cancelar_turno = threading.Event()
        self._nivel_saida_rms = 0.0
        self._falado_lock = threading.Lock()
        self._frases_concluidas = []
        self._frase_em_curso = ""
        self._progresso_em_curso = 0.0
        self.texto_falado_ate_corte = ""
        self._interrupcao_pendente = ""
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

    def _definir_nivel_saida(self, rms):
        self._nivel_saida_rms = float(rms)

    def _snapshot_texto_falado(self):
        with self._falado_lock:
            partes_txt = list(self._frases_concluidas)
            if self._frase_em_curso and self._progresso_em_curso > 0.0:
                parcial = estimar_trecho_falado(self._frase_em_curso, self._progresso_em_curso)
                if parcial:
                    partes_txt.append(parcial)
            return " ".join(partes_txt).strip()

    def _limpar_rastreio_fala(self):
        with self._falado_lock:
            self._frases_concluidas = []
            self._frase_em_curso = ""
            self._progresso_em_curso = 0.0

    def consumir_interrupcao(self):
        """Retorna e limpa o trecho falado até o corte por barge-in para injetar no histórico do Cerebro."""
        with self._falado_lock:
            trecho = self._interrupcao_pendente
            self._interrupcao_pendente = ""
            return trecho

    def novo_turno(self):
        """Inicia um novo turno, cancelando imediatamente áudio e processamento anteriores (<50ms)."""
        with self._turno_lock:
            estava_falando = self.falando or self.estado_atual == "falando"
            self._turno_id += 1
            self._cancelar_turno.set()
            self.cancel.set()
            self._cancelar_turno = threading.Event()
            self._nivel_saida_rms = 0.0
            self.falando = False
            turno = self._turno_id
            evt = self._cancelar_turno
        _parar_sd_seguro()
        if estava_falando:
            trecho = self._snapshot_texto_falado()
            if trecho:
                with self._falado_lock:
                    self.texto_falado_ate_corte = trecho
                    if not self._interrupcao_pendente:
                        self._interrupcao_pendente = trecho
        self._medir(0)
        return turno, evt

    def interromper_turno(self, tocar_bip=False):
        """Interrupção imediata por barge-in: corta em <50ms, salva texto falado e toca bip discreto."""
        trecho = self._snapshot_texto_falado()
        turno, _ = self.novo_turno()
        if trecho:
            with self._falado_lock:
                self.texto_falado_ate_corte = trecho
                self._interrupcao_pendente = trecho
        self.retomar = 0
        if tocar_bip:
            tocar_bip_escuta()
        self.repouso()
        return turno

    def turno_ativo(self, turno_id):
        with self._turno_lock:
            return turno_id == self._turno_id and not self._cancelar_turno.is_set()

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
        _parar_sd_seguro()
        self._nivel_saida_rms = 0.0
        self._medir(0)
        self.retomar = time.monotonic() + 0.12
        self.falando = False
        self.repouso()

    def falar(self, texto, on_done=None, turno_id=None):
        self.cancel.set()
        cancel = self.cancel = threading.Event()
        modo = self.modo
        if turno_id is not None and not self.turno_ativo(turno_id):
            return
        self._limpar_rastreio_fala()
        if modo == "mudo":
            self.falando = False
            self.repouso()
            if on_done:
                on_done()
            return
        self.falando = True

        def executar():
            stream_ctx = _StreamSaidaContinuo()
            try:
                with self.audio_lock:
                    limite = 85 if modo == "rvc" else 220
                    self._definir_estado("gerando")
                    for frase_trecho, wav in self.sintese.gerar_stream_com_texto(
                        texto[:1500], modo, cancel, self.aviso, limite=limite
                    ):
                        if cancel.is_set() or (turno_id is not None and not self.turno_ativo(turno_id)):
                            break
                        self.aviso("")
                        with self._falado_lock:
                            self._frase_em_curso = frase_trecho
                            self._progresso_em_curso = 0.0

                        def _atualizar_prog(p):
                            with self._falado_lock:
                                self._progresso_em_curso = p

                        self._definir_estado("falando")
                        prog = tocar(
                            wav,
                            cancel,
                            self._medir,
                            on_rms=self._definir_nivel_saida,
                            stream_ctx=stream_ctx,
                            on_progresso=_atualizar_prog,
                        )
                        with self._falado_lock:
                            if not cancel.is_set():
                                self._frases_concluidas.append(frase_trecho)
                                self._frase_em_curso = ""
                                self._progresso_em_curso = 0.0
                            else:
                                if isinstance(prog, (int, float)) and prog > 0:
                                    self._progresso_em_curso = float(prog)
                                self.texto_falado_ate_corte = self._snapshot_texto_falado_unsafe()
            except Exception as exc:
                if not cancel.is_set():
                    self.aviso("Falha de áudio • " + type(exc).__name__)
            finally:
                stream_ctx.fechar(abortar=cancel.is_set())
                self._nivel_saida_rms = 0.0
                if self.cancel is cancel and not cancel.is_set():
                    self._medir(0)
                    self.retomar = time.monotonic() + 0.18
                    self.falando = False
                    self.repouso()
                    if on_done:
                        on_done()

        threading.Thread(target=executar, daemon=True).start()

    def _snapshot_texto_falado_unsafe(self):
        partes_txt = list(self._frases_concluidas)
        if self._frase_em_curso and self._progresso_em_curso > 0.0:
            parcial = estimar_trecho_falado(self._frase_em_curso, self._progresso_em_curso)
            if parcial:
                partes_txt.append(parcial)
        return " ".join(partes_txt).strip()

    def transcrever(self, pcm):
        texto = ""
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
                        "PowerShell, Alan Santos, Hallan Anderson, abrir programas, Gabriel, Windows, "
                        "Premiere, After Effects, VS Code, Spotify, YouTube"
                    ),
                )
                texto = res.text.strip()
            except Exception:
                self.tentar_groq = time.monotonic() + 60
        if not texto:
            import vosk

            if self.vosk is None:
                vosk.SetLogLevel(-1)
                self.vosk = vosk.Model(str(ROOT / "model-pt"))
            rec = vosk.KaldiRecognizer(self.vosk, 16000)
            rec.AcceptWaveform(pcm)
            texto = json.loads(rec.FinalResult()).get("text", "").strip()
        return juntar_letras_soletradas(texto)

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
            return raw, math.sqrt(sum(x * x for x in samples) / len(samples))

        def atual():
            return self.mic_ativo and self.sessao == sessao

        try:
            with self.mic_lock, sd.RawInputStream(
                samplerate=16000, channels=1, dtype="int16", blocksize=800
            ) as stream:
                if not atual():
                    return
                self.repouso()
                self.aviso("Calibrando microfone…")
                base = max(170, min(2200, median(ler(stream)[1] for _ in range(8)) * 2.3))
                self.aviso("")
                antes = deque(maxlen=6)
                barge_buf = deque(maxlen=6)
                barge_hits = 0
                frames = []
                silencio = voz = 0
                while atual():
                    raw, rms = ler(stream)
                    em_atividade = (
                        self.falando
                        or self.estado_atual in ("falando", "gerando", "pensando")
                        or self.ocupado()
                    )
                    if em_atividade:
                        if detectar_barge_in(rms, base, self._nivel_saida_rms):
                            barge_hits += 1
                            barge_buf.append(raw)
                            if barge_hits >= 4:
                                self.interromper_turno(tocar_bip=True)
                                frames = list(barge_buf)
                                barge_buf.clear()
                                antes.clear()
                                voz = barge_hits
                                silencio = 0
                                barge_hits = 0
                                self.aviso("Escutando…")
                                continue
                        else:
                            barge_hits = 0
                            barge_buf.clear()
                        continue

                    if time.monotonic() < self.retomar and not frames:
                        antes.clear()
                        continue

                    self._medir(min(1.0, math.sqrt(max(0, rms - base * 0.58) / 3900)))
                    if not frames:
                        antes.append(raw)
                        if rms <= base:
                            continue
                        frames = list(antes)
                        antes.clear()
                        self.aviso("Escutando…")
                    else:
                        frames.append(raw)
                    if rms > base * 0.72:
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
                    self.aviso("Transcrevendo…")
                    texto = self.transcrever(pcm)
                    if not atual():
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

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

from core.connectivity import esta_online, reportar_falha_rede, reportar_sucesso_rede
from core.speech import ROOT, Sintese, validar_wav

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

PROMPT_STT_BILINGUE = (
    "Transcrição em Português do Brasil com palavras e títulos em inglês como "
    "Stranger Things, WhatsApp, Firefox, GitHub, PDF, ABNT, PowerShell, Manmis, Hallan Anderson."
)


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


def detectar_barge_in(rms, limiar_base, nivel_saida_rms, prob_vad=None):
    """Detecta voz humana acima do eco combinando Silero VAD neural (quando disponível) com RMS dinâmico."""
    rms_val = float(rms)
    base_val = float(limiar_base)
    saida_val = float(nivel_saida_rms)
    if prob_vad is not None:
        p = float(prob_vad)
        # Silero VAD rejeita ventoinha, cliques de teclado e ruído não vocal
        if p < 0.45:
            return False
        # Com fala humana confirmada (prob >= 0.55), exige energia acima do eco local
        return p >= 0.55 and rms_val > max(base_val * 1.8, saida_val * 1.35)
    return rms_val > max(base_val * 2.5, saida_val * 1.7)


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
    freq = np.linspace(860.0, 1140.0, n, dtype=np.float32)
    fase = 2.0 * np.pi * np.cumsum(freq) / sr
    envelope = np.sin(np.linspace(0.0, np.pi, n, dtype=np.float32))
    return (np.sin(fase) * envelope * float(volume)).astype(np.float32)


def tocar_bip_escuta():
    """Toca bip curto em stream isolado que fecha logo após ~50 ms, sem travar nem cancelar o playback."""
    def _tocar():
        try:
            tom = gerar_bip_escuta()
            with sd.OutputStream(samplerate=24000, channels=1, dtype="float32", latency="low") as s:
                s.write(tom.reshape(-1, 1))
        except Exception:
            pass

    threading.Thread(target=_tocar, name="JarvisBeep", daemon=True).start()


class _StreamSaidaContinuo:
    """Mantém o mesmo RawOutputStream aberto entre trechos consecutivos (0 ms de pausa) com abort seguro."""

    def __init__(self):
        self._lock = threading.Lock()
        self.stream = None
        self.formato = None

    def obter(self, samplerate, channels):
        with self._lock:
            fmt = (samplerate, channels)
            if self.stream is not None and self.formato != fmt:
                self._fechar_unsafe(abortar=False)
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

    def _fechar_unsafe(self, abortar=False):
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

    def fechar(self, abortar=False):
        with self._lock:
            self._fechar_unsafe(abortar=abortar)


def tocar(wav, cancel, medidor=None, on_rms=None, stream_ctx=None, on_progresso=None):
    """Valida e reproduz WAV int16 retornando a fração [0..1] tocada antes de terminar/cortar."""
    if not validar_wav(wav):
        raise ValueError("WAV inválido ou vazio")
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
        else:
            with sd.RawOutputStream(
                samplerate=sr, channels=ch, dtype="int16", latency="low"
            ) as out:
                _tocar_no_stream(out)
                if cancel.is_set():
                    out.abort()
    if on_rms:
        on_rms(0.0)
    return progresso


class VoiceEngine:
    def __init__(self, on_estado, on_transcript, on_comando, on_mic, ocupado, groq, on_motor_voz=None):
        self.estado, self.aviso, self.comando = on_estado, on_transcript, on_comando
        self.on_mic, self.ocupado = on_mic, ocupado
        self.on_motor_voz = on_motor_voz
        self.groq = groq
        self.mic_ativo = self.falando = self.modo_wake = False
        self.estado_atual = "idle"
        self.modo = "rvc"
        self.motor_ativo = "rvc"
        self.sintese = Sintese()
        self.cancel = threading.Event()
        self._turno_lock = threading.Lock()
        self._turno_id = 0
        self._cancelar_turno = threading.Event()
        self._nivel_saida_rms = 0.0
        self._stream_ativo = None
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
        self.faster_whisper = None
        self._vad_habilitado = True
        self._vad_falhas = 0
        self.tentar_groq = 0
        self.nivel = (0, 0)

    def _definir_estado(self, nome):
        self.estado_atual = nome
        self.estado(nome)

    def _medir(self, valor):
        self.nivel = (time.monotonic(), round(valor, 2))

    def _definir_nivel_saida(self, rms):
        self._nivel_saida_rms = float(rms)

    def _abortar_stream_atual(self):
        s = self._stream_ativo
        if s is not None:
            s.fechar(abortar=True)

    def _notificar_motor_voz(self, motor):
        if motor and motor != self.motor_ativo:
            self.motor_ativo = motor
            if self.on_motor_voz:
                try:
                    self.on_motor_voz(motor)
                except Exception:
                    pass

    def _snapshot_texto_falado(self):
        with self._falado_lock:
            return self._snapshot_texto_falado_unsafe()

    def _snapshot_texto_falado_unsafe(self):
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
        with self._falado_lock:
            trecho = self._interrupcao_pendente
            self._interrupcao_pendente = ""
            return trecho

    def novo_turno(self):
        """Inicia novo turno cancelando áudio anterior em <50ms sem usar sd.stop() global."""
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
        self._abortar_stream_atual()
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

    def _avaliar_vad_neural(self, pcm_bytes):
        """Consulta Silero VAD v6 no worker Python 3.12 (desativa na sessão após falhas consecutivas)."""
        if not self._vad_habilitado:
            return None
        try:
            from core.ai_worker import detectar_voz_vad_worker

            prob = detectar_voz_vad_worker(pcm_bytes, sr=16000, timeout=0.6)
            if prob is not None:
                self._vad_falhas = 0
                return prob
        except Exception:
            pass
        self._vad_falhas += 1
        if self._vad_falhas >= 3:
            self._vad_habilitado = False
        return None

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
        self._abortar_stream_atual()
        self._nivel_saida_rms = 0.0
        self._medir(0)
        self.retomar = time.monotonic() + 0.12
        self.falando = False
        self.repouso()

    def falar(self, texto, on_done=None, turno_id=None):
        with self._turno_lock:
            if turno_id is not None and (turno_id != self._turno_id or self._cancelar_turno.is_set()):
                return
            self.cancel.set()
            cancel = self.cancel = threading.Event()
            turno_evt = self._cancelar_turno if turno_id is not None else None
            modo = self.modo
            if modo != "mudo":
                self.falando = True
        self._abortar_stream_atual()
        self._limpar_rastreio_fala()
        if modo == "mudo":
            self.falando = False
            self.repouso()
            if on_done:
                on_done()
            return

        def executar():
            stream_ctx = _StreamSaidaContinuo()
            self._stream_ativo = stream_ctx
            try:
                with self.audio_lock:
                    limite = 85 if modo == "rvc" else 220
                    self._definir_estado("gerando")
                    for frase_trecho, wav in self.sintese.gerar_stream_com_texto(
                        texto[:1500], modo, cancel, self.aviso, limite=limite
                    ):
                        if cancel.is_set() or (turno_evt is not None and turno_evt.is_set()) or (turno_id is not None and not self.turno_ativo(turno_id)):
                            cancel.set()
                            break
                        if not validar_wav(wav):
                            continue
                        self.aviso("")
                        self._notificar_motor_voz(self.sintese.ultimo_motor or modo)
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
                if self._stream_ativo is stream_ctx:
                    self._stream_ativo = None
                self._nivel_saida_rms = 0.0
                if self.cancel is cancel and not cancel.is_set():
                    self._medir(0)
                    self.retomar = time.monotonic() + 0.18
                    self.falando = False
                    self.repouso()
                    if on_done:
                        on_done()

        threading.Thread(target=executar, daemon=True).start()

    def _transcrever_offline(self, pcm):
        # 1) Worker persistente Python 3.12 (.piper) com faster-whisper (small/int8, bilíngue, auto-unload 60s)
        try:
            from core.ai_worker import transcrever_offline_worker

            txt_worker = transcrever_offline_worker(pcm, prompt=PROMPT_STT_BILINGUE)
            if txt_worker:
                return txt_worker
        except Exception:
            pass

        # 2) Fallback Vosk local (leve, sem rede, 100% compatível com Python 3.15)
        modelo_vosk = ROOT / "model-pt"
        if not modelo_vosk.is_dir():
            return ""
        try:
            import vosk

            if self.vosk is None:
                vosk.SetLogLevel(-1)
                self.vosk = vosk.Model(str(modelo_vosk))
            rec = vosk.KaldiRecognizer(self.vosk, 16000)
            rec.AcceptWaveform(pcm)
            return json.loads(rec.FinalResult()).get("text", "").strip()
        except Exception:
            return ""

    def transcrever(self, pcm):
        texto = ""
        if self.groq and time.monotonic() >= self.tentar_groq and esta_online():
            try:
                buf = io.BytesIO()
                with wave.open(buf, "wb") as f:
                    f.setparams((1, 2, 16000, 0, "NONE", ""))
                    f.writeframes(pcm)
                # Modelo completo whisper-large-v3 SEM travar language="pt" para transcrição bilíngue PT-BR + Inglês
                res = self.groq.audio.transcriptions.create(
                    model="whisper-large-v3",
                    file=("audio.wav", buf.getvalue()),
                    timeout=8.0,
                    prompt=PROMPT_STT_BILINGUE,
                )
                texto = (res.text or "").strip()
                reportar_sucesso_rede()
            except Exception as exc:
                self.tentar_groq = time.monotonic() + 30
                status = getattr(exc, "status_code", None)
                msg_low = str(exc or "").lower()
                eh_erro_api = status in (400, 401, 403, 429) or any(k in msg_low for k in ("429", "401", "403", "rate limit", "invalid api key"))
                if not eh_erro_api:
                    reportar_falha_rede()
        if not texto:
            texto = self._transcrever_offline(pcm)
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
                        prob_vad = None
                        if rms > max(base * 1.6, self._nivel_saida_rms * 1.2):
                            prob_vad = self._avaliar_vad_neural(raw)
                        if detectar_barge_in(rms, base, self._nivel_saida_rms, prob_vad=prob_vad):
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
                    try:
                        from core.voice_auth import verificar_pcm_dono, voice_auth_ativo

                        if voice_auth_ativo():
                            chk = verificar_pcm_dono(pcm)
                            if not chk.get("autorizado", True):
                                self.aviso("Voz não reconhecida")
                                continue
                    except Exception:
                        pass
                    self.comando(WAKE.sub("", texto) or "Jarvis")
        except Exception as exc:
            if atual():
                self.alternar_microfone(False)
                self.aviso("Microfone ou transcrição indisponível • " + type(exc).__name__)

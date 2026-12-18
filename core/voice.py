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
from contextlib import contextmanager
from statistics import median

import numpy as np
import sounddevice as sd

from core.connectivity import esta_online, reportar_falha_rede, reportar_sucesso_rede
from core.logger import log_aviso, log_erro, log_evento
from core.speech import ROOT, Sintese, resolver_modo_tts, validar_wav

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
    "J.A.R.V.I.S., Gabriel, WhatsApp, Firefox, GitHub, PowerShell, PDF, ABNT, Python, Stranger Things."
)

SAMPLE_RATE_STT = 16000
FRAME_SAMPLES = 800  # 50 ms em 16 kHz
PRE_BUFFER_FRAMES = 8  # 400 ms de pré-buffering antes do disparo de fala
PAUSA_SILENCIO_FRAMES = 18  # 900 ms de tolerância de pausa no meio da frase
POS_PADDING_SILENCIO_FRAMES = 3  # 150 ms de padding final limpo
MIN_VOZ_FRAMES = 5  # 250 ms mínimos de fala ativa para filtrar ruídos curtos
MAX_FALA_FRAMES = 240  # 12 s máximos por turno para nunca travar em ruído contínuo
RETOMADA_MIC_APOS_ERRO_S = 0.6  # atraso antes de reabrir o stream após erro transitório de áudio
RETOMADA_MIC_MAX_S = 15.0  # teto do backoff crescente entre tentativas de reabrir o microfone
REINICIAR_PORTAUDIO_A_CADA = 3  # a partir da 3ª falha seguida (e a cada 3), reinicia o PortAudio p/ reler a lista de dispositivos
MAX_FALHAS_MIC_SEGUIDAS = 20  # só desliga o mic de vez após várias falhas seguidas (nunca em silêncio após 1 erro)

def atraso_backoff_mic(falhas: int) -> float:
    """Backoff exponencial 0,6 → 1,2 → 2,4 … limitado a RETOMADA_MIC_MAX_S (headset trocado leva mais que 12 s)."""
    n = max(1, int(falhas))
    return min(RETOMADA_MIC_MAX_S, RETOMADA_MIC_APOS_ERRO_S * (2 ** (n - 1)))


def _sinalizar_fim_stt(fila) -> None:
    """Entrega o sentinela `None` ao worker de transcrição MESMO com a fila cheia.
    Antes `put_nowait` falhava em silêncio quando a fila (maxsize=2) estava cheia e o worker
    ficava bloqueado em `get()` para sempre (thread vazada). Aqui descartamos o mais antigo e repetimos."""
    import queue as _q

    for _ in range(8):
        try:
            fila.put_nowait(None)
            return
        except _q.Full:
            try:
                fila.get_nowait()
            except _q.Empty:
                pass


_ALUCINACOES_STT_SUB = (
    "amara.org",
    "legendas pela comunidade",
    "legendado por",
    "obrigado por assistir",
    "obrigada por assistir",
    "inscreva-se no canal",
    "se inscreva no canal",
    "deixe seu like",
    "subtitles by",
    "thanks for watching",
    "mbc 뉴스",
    "transcrição em português do brasil",
    "j.a.r.v.i.s., gabriel, whatsapp",
)
_ALUCINACOES_STT_EXATAS = {
    "[musica]", "(musica)", "musica", "[silencio]", "(silencio)",
    "[aplausos]", "(aplausos)", "[risos]", "(risos)", "♪", "…",
}


def normalizar_audio_pcm(pcm_bytes, alvo_rms=3200.0, ganho_max=3.5):
    """Remove DC/hum grave (<80 Hz) e normaliza volume PCM int16 sem amplificar silêncio nem gerar clipping."""
    if not pcm_bytes or len(pcm_bytes) < 4:
        return pcm_bytes or b""
    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
    if samples.size == 0:
        return pcm_bytes
    # Remove offset DC típico de microfones USB (ex.: ME6S) antes de medir RMS
    sem_dc = samples - float(np.mean(samples))
    rms = float(np.sqrt(np.mean(sem_dc * sem_dc)))
    pico = float(np.max(np.abs(sem_dc)))
    # Não amplifica ruído de fundo/silêncio puro
    if rms < 65.0 or pico < 140.0:
        return pcm_bytes
    # Filtro passa-alta suave (~80 Hz em 16 kHz) para limpar zumbido elétrico/ventoinha preservando a voz
    limpo = sem_dc
    if sem_dc.size >= 400:
        win = 200
        kernel = np.ones(win, dtype=np.float32) / float(win)
        limpo = sem_dc - np.convolve(sem_dc, kernel, mode="same")
        rms = float(np.sqrt(np.mean(limpo * limpo))) or rms
        pico = float(np.max(np.abs(limpo))) or pico
    ganho = min(float(ganho_max), float(alvo_rms) / max(rms, 1.0), 28000.0 / max(pico, 1.0))
    if ganho <= 1.05 and pico <= 29500.0:
        return np.clip(limpo, -32767.0, 32767.0).astype(np.int16).tobytes()
    ajustado = np.clip(limpo * ganho, -32767.0, 32767.0).astype(np.int16)
    return ajustado.tobytes()


def filtrar_transcricao_stt(texto):
    """Remove ruído curto, pontuação isolada e alucinações clássicas de silêncio do Whisper."""
    limpo = juntar_letras_soletradas(str(texto or "").strip())
    if not limpo:
        return ""
    low = limpo.lower().strip()
    if any(m in low for m in _ALUCINACOES_STT_SUB):
        return ""
    sem_acento = (
        low.replace("ú", "u").replace("ê", "e").replace("é", "e")
        .replace("á", "a").replace("í", "i").replace("ó", "o")
    )
    if sem_acento in _ALUCINACOES_STT_EXATAS:
        return ""
    alnum = re.sub(r"[^0-9A-Za-zÀ-ÿ]+", "", limpo)
    if len(alnum) < 2:
        return ""
    return limpo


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
    def __init__(self, on_estado, on_transcript, on_comando, on_mic, ocupado, groq, on_motor_voz=None, on_voz_rejeitada=None, on_fallback_facial=None):
        self.estado, self.aviso, self.comando = on_estado, on_transcript, on_comando
        self.on_mic, self.ocupado = on_mic, ocupado
        self.on_motor_voz = on_motor_voz
        self.on_voz_rejeitada = on_voz_rejeitada
        self.on_fallback_facial = on_fallback_facial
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
        self._pausa_lock = threading.Lock()
        self._pausa_externa = threading.Event()
        self._pausa_contador = 0
        self._mic_antes_pausa = False
        self.sessao = 0
        self.retomar = 0
        self.vosk = None
        self.faster_whisper = None
        self._vad_habilitado = True
        self._vad_falhas = 0
        self.tentar_groq = 0
        self.nivel = (0, 0)
        self._sessao_vocal_liberada_ate = 0.0
        self._falhas_mic_seguidas = 0
        self._suspensoes = 0  # >0 enquanto dentro de escuta_suspensa (garantido pelo finally, nunca vaza)

    def marcar_sessao_autenticada(self, ttl_s=14400.0):
        """Marca o titular como autenticado na sessão atual para não re-perguntar voz/rosto a cada frase."""
        self._sessao_vocal_liberada_ate = time.monotonic() + max(60.0, float(ttl_s))

    def invalidar_sessao_autenticada(self):
        self._sessao_vocal_liberada_ate = 0.0

    def sessao_autenticada(self) -> bool:
        return time.monotonic() < float(self._sessao_vocal_liberada_ate or 0.0)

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
        """Consulta Silero VAD v6 no worker Python 3.12 com throttle anti-travamento."""
        if not self._vad_habilitado:
            return None
        agora = time.monotonic()
        if (agora - getattr(self, "_ultimo_vad_ts", 0.0)) < 0.14:
            return None
        self._ultimo_vad_ts = agora
        try:
            from core.ai_worker import detectar_voz_vad_worker

            prob = detectar_voz_vad_worker(pcm_bytes, sr=16000, timeout=0.25)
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
            self._pausa_externa.is_set()
            or self.falando
            or self.estado_atual == "falando"
            or self.ocupado()
            or time.monotonic() < self.retomar
        )

    def pausar_escuta_externa(self, timeout_lock=1.2):
        """Suspende o microfone principal e bloqueia barge-in (ex.: teste/calibração de voz), aguardando liberação do stream."""
        with self._pausa_lock:
            self._pausa_contador += 1
            primeira = self._pausa_contador == 1
            if primeira:
                self._mic_antes_pausa = bool(self.mic_ativo)
                self._pausa_externa.set()
        if primeira:
            self.novo_turno()
            self.parar_audio()
            if self.mic_ativo:
                self.alternar_microfone(False)
            # Garante que o RawInputStream do _loop fechou antes de abrir outro stream de gravação
            adquirido = self.mic_lock.acquire(timeout=float(timeout_lock))
            if adquirido:
                self.mic_lock.release()
            self.aviso("Escuta pausada • Calibração")
        return self._mic_antes_pausa

    def retomar_escuta_externa(self, atraso_s=0.35):
        """Retoma a escuta principal se estava ativa antes da pausa externa, com cooldown anti-eco."""
        reativar = False
        with self._pausa_lock:
            if self._pausa_contador > 0:
                self._pausa_contador -= 1
            if self._pausa_contador == 0:
                reativar = self._mic_antes_pausa
                self._mic_antes_pausa = False
                self._pausa_externa.clear()
        if not self._pausa_externa.is_set():
            self.retomar = time.monotonic() + max(0.35, float(atraso_s))
            self.aviso("")
            if reativar:
                if atraso_s > 0:
                    time.sleep(min(0.6, float(atraso_s)))
                if not self._pausa_externa.is_set():
                    self.alternar_microfone(True)
            else:
                self.repouso()
        return reativar

    @contextmanager
    def escuta_suspensa(self, atraso_retomada=0.45):
        """Context manager que garante silêncio total do ouvinte principal durante biometria/calibração."""
        with self._pausa_lock:
            self._suspensoes += 1
        try:
            self.pausar_escuta_externa()
            try:
                yield
            finally:
                self.retomar_escuta_externa(atraso_s=atraso_retomada)
        finally:
            with self._pausa_lock:
                self._suspensoes = max(0, self._suspensoes - 1)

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

    def falar(self, texto, on_done=None, turno_id=None, depois=None):
        if on_done is None and depois is not None:
            on_done = depois
        # Silêncio total durante biometria/calibração (escuta_suspensa), com o mic ligado ou não.
        # Uma pausa "solta" (pausar_escuta_externa sem retomar) com o mic desligado continua NÃO calando o Jarvis.
        if self._pausa_externa.is_set() and (self.mic_ativo or self._suspensoes > 0):
            if on_done:
                on_done()
            return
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
                    modo_efetivo = resolver_modo_tts(modo)
                    limite = 85 if modo_efetivo == "rvc" else 220
                    self._definir_estado("gerando")
                    for frase_trecho, wav in self.sintese.gerar_stream_com_texto(
                        texto[:1500], modo_efetivo, cancel, self.aviso, limite=limite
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
                log_erro("voice.falar", f"Erro no playback/TTS (modo={modo})", exc)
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
        if not pcm or len(pcm) < FRAME_SAMPLES * 2:
            return ""
        pcm_norm = normalizar_audio_pcm(pcm)
        texto = ""
        if self.groq and time.monotonic() >= self.tentar_groq and esta_online():
            buf = io.BytesIO()
            with wave.open(buf, "wb") as f:
                f.setparams((1, 2, SAMPLE_RATE_STT, 0, "NONE", ""))
                f.writeframes(pcm_norm)
            wav_bytes = buf.getvalue()
            falha_principal = None
            try:
                # 1) Groq whisper-large-v3 (temperature=0.0 contra alucinações, bilíngue PT-BR + Inglês)
                res = self.groq.audio.transcriptions.create(
                    model="whisper-large-v3",
                    file=("audio.wav", wav_bytes),
                    timeout=8.0,
                    language="pt",
                    prompt=PROMPT_STT_BILINGUE,
                    temperature=0.0,
                )
                texto = (res.text or "").strip()
                reportar_sucesso_rede()
            except Exception as exc:
                falha_principal = exc
                log_aviso("voice.stt", f"Groq whisper-large-v3 falhou ({type(exc).__name__}); tentando whisper-large-v3-turbo.")
                # 2) Fallback imediato para whisper-large-v3-turbo (cota independente na Groq, ~500 ms)
                try:
                    res_t = self.groq.audio.transcriptions.create(
                        model="whisper-large-v3-turbo",
                        file=("audio.wav", wav_bytes),
                        timeout=6.0,
                        language="pt",
                        prompt=PROMPT_STT_BILINGUE,
                        temperature=0.0,
                    )
                    texto = (res_t.text or "").strip()
                    reportar_sucesso_rede()
                except Exception as exc2:
                    log_erro("voice.stt", "Falha transcrição Groq (large-v3 + turbo)", exc2)
                    self.tentar_groq = time.monotonic() + 30
                    status = getattr(exc2, "status_code", None) or getattr(falha_principal, "status_code", None)
                    msg_low = f"{falha_principal} {exc2}".lower()
                    eh_erro_api = status in (400, 401, 403, 429) or any(
                        k in msg_low for k in ("429", "401", "403", "rate limit", "invalid api key")
                    )
                    if not eh_erro_api:
                        reportar_falha_rede()
        if not texto:
            texto = self._transcrever_offline(pcm_norm)
        return filtrar_transcricao_stt(texto)

    def alternar_microfone(self, ativo):
        if ativo and self._pausa_externa.is_set():
            return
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

    def _confirmar_fala_silero(self, pcm_bytes) -> bool:
        """Gate neural pré-STT (1 chamada por frase): descarta ruído puro de ventoinha/teclado sem bloquear fala real."""
        if not self._vad_habilitado:
            return True
        try:
            from core.ai_worker import detectar_voz_vad_worker

            # Avalia até os primeiros 3 segundos do bloco normalizado em < 25 ms
            amostra = normalizar_audio_pcm(pcm_bytes)[: SAMPLE_RATE_STT * 2 * 3]
            prob = detectar_voz_vad_worker(amostra, sr=16000, reset=True, timeout=0.6)
            if prob is not None:
                self._vad_falhas = 0
                return float(prob) >= 0.28
        except Exception:
            pass
        return True

    def _processar_segmento_voz(self, pcm, atual_fn):
        """Processa transcrição + biometria + disparo fora da thread do microfone (evita overflow PortAudio)."""
        try:
            if not pcm or not atual_fn() or self._pausa_externa.is_set():
                return
            if not self._confirmar_fala_silero(pcm):
                self.aviso("")
                return
            self.aviso("Transcrevendo…")
            texto = self.transcrever(pcm)
            if not atual_fn() or self._pausa_externa.is_set():
                return
            self.aviso("")
            if not texto:
                return
            if self.modo_wake and not WAKE.match(texto):
                return
            try:
                from core.voice_auth import verificar_pcm_dono, voice_auth_ativo

                if voice_auth_ativo() and not self.sessao_autenticada():
                    chk = verificar_pcm_dono(pcm)
                    if chk.get("autorizado", False):
                        log_evento("voice.auth", f"Voz autorizada (score={chk.get('score')}) -> sessão liberada")
                        self.marcar_sessao_autenticada(14400.0)
                    else:
                        motivo = chk.get("motivo") or "Acesso vocal negado: voz não reconhecida."
                        log_aviso("voice.auth", f"Voz rejeitada (score={chk.get('score')}): {motivo}")
                        cmd_pendente = WAKE.sub("", texto) or "Jarvis"
                        if callable(self.on_fallback_facial):
                            self.aviso("Confirmando pelo rosto…")
                            liberado = bool(self.on_fallback_facial(pcm, cmd_pendente, motivo, chk))
                            if liberado:
                                self.marcar_sessao_autenticada(14400.0)
                                if not self._pausa_externa.is_set():
                                    self.comando(cmd_pendente)
                                return
                        self.aviso("Confirmar voz" if chk.get("diferenca_detectada") else "Voz bloqueada")
                        if callable(self.on_voz_rejeitada):
                            self.on_voz_rejeitada(motivo)
                        self.repouso()
                        return
            except Exception:
                pass
            if self._pausa_externa.is_set():
                return
            self.comando(WAKE.sub("", texto) or "Jarvis")
        except Exception as exc:
            log_erro("voice.stt_worker", "Erro no worker assíncrono de transcrição", exc)
            self.aviso("")

    def _reiniciar_portaudio(self) -> bool:
        """Reinicia o PortAudio para reler os dispositivos (headset trocado/reconectado). Só com áudio e mic ociosos."""
        if not self.audio_lock.acquire(timeout=3.0):
            return False
        try:
            if not self.mic_lock.acquire(timeout=1.0):
                return False
            try:
                sd._terminate()
                sd._initialize()
                log_evento("voice.mic", "PortAudio reiniciado para redetectar dispositivos de áudio")
                return True
            except Exception as exc:
                log_erro("voice.mic", "Falha ao reiniciar o PortAudio", exc)
                return False
            finally:
                self.mic_lock.release()
        finally:
            self.audio_lock.release()

    def _reconectar_mic_apos_erro(self, sessao, atraso=None):
        """Reabre o stream de microfone sozinho após erro transitório, sem exigir clique do usuário.
        O atraso cresce (backoff) com as falhas seguidas e, de tempos em tempos, o PortAudio é reiniciado."""
        falhas = int(self._falhas_mic_seguidas)
        espera = atraso_backoff_mic(falhas) if atraso is None else float(atraso)

        def _retomar():
            time.sleep(max(0.1, espera))
            if not (self.mic_ativo and self.sessao == sessao and not self._pausa_externa.is_set()):
                return
            if atraso is None and falhas >= REINICIAR_PORTAUDIO_A_CADA and falhas % REINICIAR_PORTAUDIO_A_CADA == 0:
                self._reiniciar_portaudio()
                if not (self.mic_ativo and self.sessao == sessao and not self._pausa_externa.is_set()):
                    return
            threading.Thread(target=self._loop, args=(sessao,), daemon=True).start()

        threading.Thread(target=_retomar, daemon=True, name="jarvis-mic-reconectar").start()

    def _loop(self, sessao):
        import queue as _q

        def ler(stream):
            raw = bytes(stream.read(800)[0])
            samples = array.array("h", raw)
            if not samples:
                return raw, 0.0
            # AC RMS (remove DC bias típico de microfones USB)
            media = sum(samples) / len(samples)
            return raw, math.sqrt(sum((x - media) * (x - media) for x in samples) / len(samples))

        def atual():
            return self.mic_ativo and self.sessao == sessao and not self._pausa_externa.is_set()

        fila_stt = _q.Queue(maxsize=2)

        def _worker_stt():
            while True:
                item = fila_stt.get()
                if item is None:
                    break
                self._processar_segmento_voz(item, atual)

        t_stt = threading.Thread(target=_worker_stt, name=f"JarvisSTT-{sessao}", daemon=True)
        t_stt.start()

        try:
            with self.mic_lock, sd.RawInputStream(
                samplerate=16000, channels=1, dtype="int16", blocksize=800
            ) as stream:
                if not atual():
                    return
                # Stream abriu com sucesso: zera o contador de falhas seguidas (dispositivo está saudável de novo).
                self._falhas_mic_seguidas = 0
                self.repouso()
                self.aviso("Calibrando microfone…")
                leituras = sorted(ler(stream)[1] for _ in range(10))
                # Percentil 30% ignora cliques/tosses na calibração inicial para nunca ensurdecer o mic
                p30 = leituras[3] if len(leituras) >= 10 else median(leituras)
                base = max(140.0, min(1400.0, p30 * 2.15))
                self.aviso("")
                antes = deque(maxlen=PRE_BUFFER_FRAMES)
                barge_buf = deque(maxlen=PRE_BUFFER_FRAMES)
                barge_hits = 0
                frames = []
                silencio = voz = 0
                while atual():
                    raw, rms = ler(stream)
                    if self._pausa_externa.is_set():
                        frames.clear()
                        barge_buf.clear()
                        antes.clear()
                        break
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
                            # Adapta suavemente ao ruído ambiente contínuo (ventoinha/AC) sem travar
                            base = max(140.0, min(1400.0, base * 0.985 + (rms * 2.15) * 0.015))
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
                    if silencio < PAUSA_SILENCIO_FRAMES and len(frames) < MAX_FALA_FRAMES:
                        continue
                    if voz >= MIN_VOZ_FRAMES:
                        excesso_silencio = max(0, silencio - POS_PADDING_SILENCIO_FRAMES)
                        if excesso_silencio and len(frames) > excesso_silencio + MIN_VOZ_FRAMES:
                            frames = frames[:-excesso_silencio]
                        pcm = b"".join(frames)
                    else:
                        pcm = None
                    frames.clear()
                    silencio = voz = 0
                    if not pcm:
                        self.aviso("")
                        continue
                    try:
                        fila_stt.put_nowait(pcm)
                    except _q.Full:
                        # Descarta bloco antigo se houver backlog para manter latência em tempo real
                        try:
                            fila_stt.get_nowait()
                        except _q.Empty:
                            pass
                        try:
                            fila_stt.put_nowait(pcm)
                        except _q.Full:
                            pass
        except Exception as exc:
            log_erro("voice.mic", "Erro no loop de microfone/captura", exc)
            if atual():
                # BUG 2 (microfone desligando sozinho): erro transitório de áudio (overflow do PortAudio,
                # dispositivo ocupado por um instante, etc.) NUNCA desliga o microfone sozinho — só reconecta
                # automaticamente. Só desliga de vez após muitas falhas seguidas (dispositivo realmente sumiu),
                # e mesmo assim o usuário só precisa clicar de novo; nunca silenciamos sem avisar.
                self._falhas_mic_seguidas += 1
                if self._falhas_mic_seguidas <= MAX_FALHAS_MIC_SEGUIDAS:
                    self.aviso(f"Reconectando microfone… ({type(exc).__name__})")
                    self._reconectar_mic_apos_erro(sessao)
                else:
                    self.alternar_microfone(False)
                    self.aviso("Microfone indisponível após várias tentativas • " + type(exc).__name__)
        finally:
            _sinalizar_fim_stt(fila_stt)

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
from core.logger import log_aviso, log_erro, log_evento

ROOT = Path(__file__).resolve().parents[1]
VOICES = ROOT / "vozes"
APPLIO = Path(os.getenv("APPLIO_HOME", Path.home() / "AppData/Local/Applio"))
PYTHON = APPLIO / "data/runtime/.venv/Scripts/python.exe"
PIPER = ROOT / ".piper/Scripts/piper.exe"
MODEL = VOICES / "pt_BR-faber-medium.onnx"
FLAGS = subprocess.CREATE_NO_WINDOW
FFMPEG = Path.home() / "scoop/apps/ffmpeg/current/bin/ffmpeg.exe"
FILTER = (
    "aresample=24000,highpass=f=55,lowpass=f=7800,"
    "equalizer=f=115:t=q:w=0.9:g=3.2,equalizer=f=500:t=q:w=1.2:g=-2.0,"
    "equalizer=f=3200:t=q:w=1.2:g=1.0,"
    "acompressor=threshold=0.09:ratio=2.0:attack=8:release=140:makeup=1.2,alimiter=limit=0.92"
)
MIX = (
    "[1:a]aresample=24000,highpass=f=55,lowpass=f=7800,"
    "equalizer=f=115:t=q:w=0.9:g=2.6,equalizer=f=500:t=q:w=1.2:g=-1.8,"
    "equalizer=f=3200:t=q:w=1.2:g=1.0,acompressor=threshold=0.09:ratio=2.0:"
    "attack=8:release=140:makeup=1.18,alimiter=limit=0.92"
)
CLIPES_STUDIO = VOICES / "clipes_studio"
CACHE_STUDIO = VOICES / "cache_studio"
_VS_HEALTH_CACHE = {"ts": 0.0, "ok": False, "backoff_ate": 0.0}
_VS_BUSY_LOCK = threading.Lock()
_VS_PROFILE_CACHE: dict[str, str] = {}
_VS_MIN_RAM_MB = 450
_VS_CACHE_MAX_FILES = 24
PROMPT_VOICE_DESIGN_JARVIS = (
    "Voz masculina brasileira adulta (35-45 anos), timbre grave, sereno e sofisticado, "
    "dicção impecável, ritmo calmo e confiante de assistente de inteligência artificial executivo, "
    "tom levemente irônico e elegante, sem gírias, áudio limpo de estúdio."
)
HELLO = "Olá, em que posso ajudar?"
PREVIEW = "À sua disposição, Gabriel. O que manda hoje?"


def tocar_som_chamada(blocking: bool = True) -> bool:
    """Toca um toque clássico suave e futurista de chamada ('ligando para o J.A.R.V.I.S.') sem arquivos externos."""
    try:
        import numpy as np
        import sounddevice as sd

        sr = 24000
        # Pulso 1 (tom de chamada suave 440Hz + 554Hz) + pausa + Pulso 2 (acorde quente ascendente)
        t1 = np.linspace(0, 0.26, int(sr * 0.26), endpoint=False)
        env1 = np.sin(np.pi * t1 / 0.26) ** 0.6
        p1 = 0.22 * env1 * (0.65 * np.sin(2 * np.pi * 440.0 * t1) + 0.35 * np.sin(2 * np.pi * 554.37 * t1))

        pausa = np.zeros(int(sr * 0.14), dtype=np.float32)

        t2 = np.linspace(0, 0.34, int(sr * 0.34), endpoint=False)
        env2 = np.exp(-3.2 * t2) * np.minimum(1.0, t2 / 0.02)
        p2 = 0.24 * env2 * (
            0.55 * np.sin(2 * np.pi * 523.25 * t2)
            + 0.30 * np.sin(2 * np.pi * 659.25 * t2)
            + 0.15 * np.sin(2 * np.pi * 783.99 * t2)
        )
        onda = np.concatenate([p1, pausa, p2]).astype(np.float32)
        sd.play(onda, sr, blocking=bool(blocking))
        return True
    except Exception:
        return False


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
    # Garantia absoluta anti-vazamento: remove qualquer bloco <think>...</think> antes da síntese de voz
    texto = re.sub(r"<think>[\s\S]*?(?:</think>|$)", " ", str(texto or ""), flags=re.I)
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


def obter_calibracao_tts() -> dict:
    """Lê tom (pitch_hz) e velocidade (rate_pct) calibrados para timbre masculino barítono natural."""
    try:
        pitch = max(-14, min(8, int(os.getenv("JARVIS_TTS_PITCH_HZ", "-6"))))
    except ValueError:
        pitch = -6
    try:
        rate = max(-15, min(20, int(os.getenv("JARVIS_TTS_RATE_PCT", "-2"))))
    except ValueError:
        rate = -2
    return {
        "pitch_hz": pitch,
        "rate_pct": rate,
        "voicestudio_url": voicestudio_url(),
        "voicestudio_voice": os.getenv("VOICESTUDIO_VOICE", "af57aaf8").strip() or "af57aaf8",
        "voicestudio_model": os.getenv("VOICESTUDIO_MODEL", "omnivoice").strip() or "omnivoice",
        "prompt_voice_design": PROMPT_VOICE_DESIGN_JARVIS,
    }


def salvar_calibracao_tts(pitch_hz=None, rate_pct=None, vs_url=None, vs_voice=None, env_path=None) -> dict:
    """Persiste calibração de timbre/velocidade e URL/voz do VoiceStudio no .env e os.environ."""
    caminho = Path(env_path) if env_path else (ROOT / ".env")
    pares = {}
    if pitch_hz is not None:
        pares["JARVIS_TTS_PITCH_HZ"] = str(max(-14, min(8, int(pitch_hz))))
    if rate_pct is not None:
        pares["JARVIS_TTS_RATE_PCT"] = str(max(-15, min(20, int(rate_pct))))
    if vs_url is not None:
        u = str(vs_url).strip().rstrip("/")
        if u and not u.startswith(("http://", "https://")):
            return {"ok": False, "mensagem": "URL do VoiceStudio deve iniciar com http:// ou https://."}
        pares["VOICESTUDIO_URL"] = u
    if vs_voice is not None and str(vs_voice).strip():
        pares["VOICESTUDIO_VOICE"] = str(vs_voice).strip()[:64]

    linhas = caminho.read_text("utf-8").splitlines() if caminho.is_file() else []
    restantes = dict(pares)
    novas = []
    for ln in linhas:
        trocou = False
        for k, v in list(restantes.items()):
            if ln.strip().startswith(f"{k}="):
                novas.append(f"{k}={v}")
                restantes.pop(k, None)
                trocou = True
                break
        if not trocou:
            novas.append(ln)
    for k, v in restantes.items():
        novas.append(f"{k}={v}")
    caminho.write_text("\n".join(novas).rstrip() + "\n", encoding="utf-8")
    for k, v in pares.items():
        os.environ[k] = v
    return {"ok": True, "calibracao": obter_calibracao_tts(), "mensagem": "Calibração vocal aplicada com sucesso."}


def voicestudio_url() -> str:
    return os.getenv("VOICESTUDIO_URL", "").strip().rstrip("/")


def voicestudio_disponivel() -> bool:
    """Retorna True se VOICESTUDIO_URL (debpalash/VoiceStudio local API) estiver configurado no .env."""
    return bool(voicestudio_url())


def _ram_livre_mb() -> float:
    """Retorna RAM disponível em MB sem alocar recursos pesados (fallback seguro se psutil falhar)."""
    try:
        import psutil

        return psutil.virtual_memory().available / (1024 * 1024)
    except Exception:
        return 1024.0


def _cache_studio_chave(texto: str, voz_id: str) -> Path:
    import hashlib

    h = hashlib.sha1(f"{voz_id}|{texto}".encode("utf-8")).hexdigest()[:16]
    return CACHE_STUDIO / f"vs_{h}.wav"


def _ler_cache_studio(texto: str, voz_id: str) -> bytes | None:
    if len(texto) > 160:
        return None
    arq = _cache_studio_chave(texto, voz_id)
    if arq.is_file():
        dados = arq.read_bytes()
        if validar_wav(dados):
            try:
                arq.touch()
            except OSError:
                pass
            return dados
    return None


def _salvar_cache_studio(texto: str, voz_id: str, dados: bytes):
    if len(texto) > 160 or not validar_wav(dados):
        return
    try:
        CACHE_STUDIO.mkdir(parents=True, exist_ok=True)
        _cache_studio_chave(texto, voz_id).write_bytes(dados)
        arqs = sorted(CACHE_STUDIO.glob("vs_*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
        for velho in arqs[_VS_CACHE_MAX_FILES:]:
            velho.unlink(missing_ok=True)
    except OSError:
        pass


def _extrair_wav_b64_mcp(raw_txt: str) -> bytes | None:
    """Extrai wav_base64 de resposta MCP Streamable HTTP (JSON puro, SSE data: ou texto JSON escapado)."""
    import base64

    if not raw_txt:
        return None
    for pat in (
        r'"wav_base64"\s*:\s*"([A-Za-z0-9+/=]+)"',
        r'\\"wav_base64\\"\s*:\s*\\"([A-Za-z0-9+/=]+)\\"',
    ):
        m = re.search(pat, raw_txt)
        if m:
            try:
                dados = base64.b64decode(m.group(1))
                if validar_wav(dados):
                    return dados
            except Exception:
                pass
    return None


def _resolver_profile_id_mcp(mcp_url: str, headers: dict, voz_alvo: str) -> str:
    """Resolve nome de perfil (ex.: 'jarvis') para o profile_id real via list_voices com cache leve."""
    alvo = str(voz_alvo or "").strip()
    if not alvo:
        return "af57aaf8"
    if re.fullmatch(r"[0-9a-f]{8}", alvo.lower()):
        return alvo
    chave = alvo.lower()
    if chave in _VS_PROFILE_CACHE:
        return _VS_PROFILE_CACHE[chave]
    import urllib.request

    try:
        body = json.dumps({
            "jsonrpc": "2.0", "id": 99, "method": "tools/call",
            "params": {"name": "list_voices", "arguments": {}},
        }).encode("utf-8")
        req = urllib.request.Request(mcp_url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            txt = resp.read().decode("utf-8", errors="ignore")
        # Procura par id/name no JSON (direto ou escapado em SSE)
        limpo = txt.replace('\\"', '"')
        for m in re.finditer(r'"id"\s*:\s*"([^"]+)"[^\}]{0,180}?"name"\s*:\s*"([^"]+)"', limpo):
            pid, pname = m.group(1).strip(), m.group(2).strip().lower()
            if pname == chave or chave in pname:
                _VS_PROFILE_CACHE[chave] = pid
                return pid
    except Exception:
        pass
    return alvo


def _voicestudio_ativo_agora(url: str) -> bool:
    """Healthcheck ultraleve (250ms, cache 10s + circuit-breaker 30s após falha) para VoiceStudio local."""
    if not url:
        return False
    agora = time.monotonic()
    if agora < float(_VS_HEALTH_CACHE.get("backoff_ate") or 0.0):
        return False
    if agora - _VS_HEALTH_CACHE["ts"] < 10.0:
        return bool(_VS_HEALTH_CACHE["ok"])
    import socket
    from urllib.parse import urlparse

    ok = False
    try:
        parsed = urlparse(url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        with socket.create_connection((host, port), timeout=0.25):
            ok = True
    except Exception:
        ok = False
    _VS_HEALTH_CACHE["ts"] = agora
    _VS_HEALTH_CACHE["ok"] = ok
    if not ok:
        _VS_HEALTH_CACHE["backoff_ate"] = agora + 15.0
    return ok


def _gerar_voicestudio_wav(texto: str, destino_wav: Path, timeout_s=12.0, cancel=None) -> bool:
    """Chama VoiceStudio local (MCP /mcp/ ou REST /v1/audio/speech) com cache em disco, guarda de RAM, lock de fila e circuit-breaker."""
    url = voicestudio_url()
    voz_cfg = os.getenv("VOICESTUDIO_VOICE", "af57aaf8").strip() or "af57aaf8"

    # 0) Cache leve em disco: 0 ms e 0 MB RAM mesmo com o VoiceStudio fechado!
    cached = _ler_cache_studio(texto, voz_cfg)
    if cached:
        destino_wav.write_bytes(cached)
        return True

    if cancel is not None and cancel.is_set():
        return False
    if not url or not _voicestudio_ativo_agora(url):
        return False

    # Guarda de memória (máquina 8 GB RAM): se RAM disponível < 450 MB, usa fallback leve imediato
    ram_mb = _ram_livre_mb()
    if ram_mb < _VS_MIN_RAM_MB:
        log_aviso("speech.voicestudio", f"RAM livre crítica ({ram_mb:.0f} MB < {_VS_MIN_RAM_MB} MB); usando fallback leve.")
        return False

    # Proteção contra fila ocupada na GPU/CPU: nunca empilha 2 sínteses simultâneas no VoiceStudio
    if not _VS_BUSY_LOCK.acquire(blocking=False):
        log_aviso("speech.voicestudio", "Fila do VoiceStudio ocupada; aplicando fallback leve imediato.")
        return False

    import urllib.request

    try:
        vel = float(os.getenv("VOICESTUDIO_SPEED", "1.02"))
        client_id = os.getenv("VOICESTUDIO_CLIENT_ID", "google-antigravity").strip() or "google-antigravity"
        eh_mcp = url.endswith("/mcp") or ":3900" in url

        # 1) Endpoint MCP do VoiceStudio (http://127.0.0.1:3900/mcp/)
        if eh_mcp:
            mcp_url = url if url.endswith("/mcp/") else (url + "/" if url.endswith("/mcp") else f"{url}/mcp/")
            try:
                headers = {
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                    "X-OmniVoice-Client-Id": client_id,
                }
                init_body = json.dumps({
                    "jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "jarvis", "version": "2.0"}},
                }).encode("utf-8")
                req_i = urllib.request.Request(mcp_url, data=init_body, headers=headers, method="POST")
                with urllib.request.urlopen(req_i, timeout=2.5) as ri:
                    sid = ri.headers.get("mcp-session-id") or ri.headers.get("Mcp-Session-Id") or ""
                    ri.read()
                if sid:
                    headers["Mcp-Session-Id"] = sid
                if cancel is not None and cancel.is_set():
                    return False

                # Confirmação padrão do protocolo MCP Streamable HTTP (best-effort)
                try:
                    notif_body = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode("utf-8")
                    urllib.request.urlopen(urllib.request.Request(mcp_url, data=notif_body, headers=headers, method="POST"), timeout=1.5).read()
                except Exception:
                    pass

                profile_id = _resolver_profile_id_mcp(mcp_url, headers, voz_cfg)
                if cancel is not None and cancel.is_set():
                    return False

                call_body = json.dumps({
                    "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {
                        "name": "generate_speech",
                        "arguments": {
                            "text": texto, "language": "pt", "profile_id": profile_id,
                            "speed": vel, "steps": 14, "format": "wav", "trim_engine_silence": True,
                        },
                    },
                }).encode("utf-8")
                req_c = urllib.request.Request(mcp_url, data=call_body, headers=headers, method="POST")
                with urllib.request.urlopen(req_c, timeout=float(timeout_s)) as rc:
                    raw_txt = rc.read().decode("utf-8", errors="ignore")
                dados = _extrair_wav_b64_mcp(raw_txt)
                if dados:
                    destino_wav.write_bytes(dados)
                    _salvar_cache_studio(texto, voz_cfg, dados)
                    return True
                log_aviso("speech.voicestudio", "Resposta MCP sem wav_base64 válido; ativando backoff 30s.")
            except Exception as exc:
                log_erro("speech.voicestudio", f"Falha MCP VoiceStudio em {mcp_url}", exc)
            # Circuit-breaker: evita tentar REST inválido em porta MCP e pausa novas tentativas por 30s
            _VS_HEALTH_CACHE["ok"] = False
            _VS_HEALTH_CACHE["ts"] = time.monotonic()
            _VS_HEALTH_CACHE["backoff_ate"] = time.monotonic() + 30.0
            return False

        # 2) Endpoint OpenAI-compatible (/v1/audio/speech) para servidores REST dedicados
        payload = json.dumps(
            {
                "model": os.getenv("VOICESTUDIO_MODEL", "omnivoice"),
                "input": texto,
                "voice": voz_cfg,
                "response_format": "wav",
                "speed": vel,
            }
        ).encode("utf-8")
        try:
            req = urllib.request.Request(
                f"{url}/v1/audio/speech",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=float(timeout_s)) as resp:
                dados = resp.read()
            if validar_wav(dados):
                destino_wav.write_bytes(dados)
                _salvar_cache_studio(texto, voz_cfg, dados)
                return True
        except Exception as exc:
            log_erro("speech.voicestudio", f"Falha REST VoiceStudio em {url}/v1/audio/speech", exc)
            _VS_HEALTH_CACHE["ok"] = False
            _VS_HEALTH_CACHE["ts"] = time.monotonic()
            _VS_HEALTH_CACHE["backoff_ate"] = time.monotonic() + 30.0
        return False
    finally:
        _VS_BUSY_LOCK.release()


def resolver_modo_tts(modo, online=None) -> str:
    """Mantém a seleção automática quando online; força motor local imediato (.piper/Kokoro/VoiceStudio) quando offline."""
    m = str(modo or "rvc").strip().lower()
    if m == "mudo":
        return "mudo"
    if m == "voicestudio" and voicestudio_disponivel():
        return "voicestudio"
    is_online = esta_online() if online is None else bool(online)
    if is_online:
        return m
    if m in ("kokoro_m", "kokoro_f", "piper"):
        return m
    return "piper"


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

    def converter(self, origem, saida, cancel, timeout_s=None):
        with self.lock:
            if self.timer:
                self.timer.cancel()
            cold_start = (not self.proc) or (self.proc.poll() is not None)
            if cold_start:
                self.proc = subprocess.Popen(
                    [str(PYTHON), "-u", str(ROOT / "core/rvc_worker.py")],
                    cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, creationflags=FLAGS, text=True,
                    encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
            limite_s = float(timeout_s) if timeout_s is not None else (35.0 if cold_start else 22.0)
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
            fim = time.monotonic() + limite_s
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


class DisjuntorEdge:
    """Circuit breaker curto do Edge TTS: após `limite` falhas seguidas, pula o Edge por `pausa_s`
    (cai direto na voz local) em vez de travar até 6 s em cada frase. Depois testa de novo (meio-aberto)."""

    def __init__(self, limite=3, pausa_s=45.0, relogio=time.monotonic):
        self.limite = int(limite)
        self.pausa_s = float(pausa_s)
        self._relogio = relogio
        self._lock = threading.Lock()
        self._falhas = 0
        self._aberto_ate = 0.0

    def permitir(self) -> bool:
        with self._lock:
            return self._relogio() >= self._aberto_ate

    def sucesso(self):
        with self._lock:
            self._falhas = 0
            self._aberto_ate = 0.0

    def falha(self):
        with self._lock:
            self._falhas += 1
            if self._falhas >= self.limite:
                self._aberto_ate = self._relogio() + self.pausa_s  # falha na tentativa meio-aberta reabre na hora

    @property
    def aberto(self) -> bool:
        return not self.permitir()


DISJUNTOR_EDGE = DisjuntorEdge()


async def _edge(texto, arquivo, cancel, timeout=6, neutro=False):
    # edge-tts 7.4+ exige int para connect_timeout e receive_timeout!
    c_to = int(max(3, min(5, round(timeout))))
    r_to = int(max(5, round(timeout)))
    if neutro:
        pitch_str, rate_str = "+0Hz", "+0%"
    else:
        cal = obter_calibracao_tts()
        pitch_str = f"{cal['pitch_hz']:+d}Hz"
        rate_str = f"{cal['rate_pct']:+d}%"
    voz_id = os.getenv("JARVIS_EDGE_VOICE", "pt-BR-AntonioNeural")
    voz = edge_tts.Communicate(
        texto,
        voz_id,
        rate=rate_str,
        pitch=pitch_str,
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
        except Exception as exc:
            log_erro("speech.ffmpeg", "Falha ao tratar WAV com FFmpeg", exc)
        # Se FFmpeg falhar mas a base já for um WAV válido, toca a base direto sem nunca ficar mudo!
        if base.is_file() and base.suffix.lower() == ".wav":
            bruto = base.read_bytes()
            if validar_wav(bruto):
                return bruto
        return None

    def gerar(self, frase, modo, cancel, aviso):
        clipes_studio = {
            HELLO: "saudacao",
            "Ok, senhor.": "ok",
            "Concluído, senhor.": "concluido",
            "Desligando.": "desligando",
            "Desligando. Até logo, senhor.": "desligando",
            PREVIEW: "preview_studio",
        }
        if frase in clipes_studio and modo not in ("piper", "kokoro_m", "kokoro_f", "mudo"):
            cands = []
            if modo == "rvc":
                if frase == HELLO:
                    cands.append((VOICES / "saudacao_rvc.wav", "Jarvis RVC"))
                elif frase == PREVIEW:
                    cands.append((VOICES / "rvc.wav", "Jarvis RVC"))
            cands.append((CLIPES_STUDIO / (clipes_studio[frase] + ".wav"), "Studio Lite"))
            cands.append((
                VOICES / (("rvc" if (frase == PREVIEW and modo == "rvc") else ("rapida" if frase == PREVIEW else clipes_studio[frase])) + ".wav"),
                "Jarvis RVC" if modo == "rvc" else "Edge Neural",
            ))
            for cand, rotulo in cands:
                if cand.is_file():
                    dados = cand.read_bytes()
                    if validar_wav(dados):
                        self.ultimo_motor = rotulo
                        return dados
        texto = limpar(frase)
        if not texto or cancel.is_set():
            return None
        online_agora = esta_online()
        modo = resolver_modo_tts(modo, online=online_agora)
        if modo == "mudo":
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

            # 0) Modo VoiceStudio local (debpalash/VoiceStudio — OmniVoice / MCP local com fallback imediato)
            if modo == "voicestudio":
                if _gerar_voicestudio_wav(texto, base_wav, cancel=cancel):
                    base = base_wav
                    motor_base = "VoiceStudio"
                else:
                    log_aviso("speech", f"VoiceStudio indisponível ({voicestudio_url() or 'sem URL'}); fallback para {'rapida' if online_agora else 'piper'}")
                    modo = "rapida" if online_agora else "piper"

            # 1) Modo Kokoro direto (online cai para Edge Neural; offline cai direto para Piper/SAPI5 sem rede)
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
                modo = "rapida" if online_agora else "piper"

            # 2) Geração da base conforme modo e conectividade (offline nunca tenta rede)
            if base is not None:
                pass
            elif modo == "piper" or not online_agora:
                origem_off = _gerar_base_offline(texto, base_wav, cancel=cancel)
                if origem_off:
                    base = base_wav
                    motor_base = {"piper": "Piper local", "kokoro": "Kokoro PT-BR", "sapi": "SAPI5 local"}[origem_off]
            elif modo in ("rapida", "rvc"):
                edge_ok = False
                if online_agora and not DISJUNTOR_EDGE.permitir():
                    log_aviso("speech.edge", "Disjuntor do Edge TTS aberto: usando voz local por alguns segundos")
                elif online_agora:
                    try:
                        asyncio.run(_edge(texto, base_mp3, cancel, timeout=6.0, neutro=(modo == "rvc")))
                        edge_ok = base_mp3.is_file() and base_mp3.stat().st_size > 1024
                        if edge_ok:
                            DISJUNTOR_EDGE.sucesso()
                            reportar_sucesso_rede()
                            base = base_mp3
                            motor_base = "Edge Neural"
                        elif not cancel.is_set():
                            DISJUNTOR_EDGE.falha()
                    except TimeoutError as exc:
                        log_aviso("speech.edge", f"Timeout Edge TTS ({exc})")
                        edge_ok = False
                        if not cancel.is_set():  # cancelar a fala não é falha do serviço
                            DISJUNTOR_EDGE.falha()
                    except Exception as exc:
                        log_erro("speech.edge", "Falha Edge TTS", exc)
                        edge_ok = False
                        if not cancel.is_set():
                            DISJUNTOR_EDGE.falha()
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
            elif motor_base == "VoiceStudio":
                bruto_vs = base_wav.read_bytes() if base_wav.is_file() else b""
                if validar_wav(bruto_vs):
                    wav = bruto_vs
                    self.ultimo_motor = "VoiceStudio"
                else:
                    wav = self._tratar_com_ffmpeg(base, saida)
                    if wav:
                        self.ultimo_motor = "VoiceStudio"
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

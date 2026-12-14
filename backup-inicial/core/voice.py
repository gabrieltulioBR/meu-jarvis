import os
import io
import re
import math
import wave
import array
import asyncio
import ctypes
import tempfile
import threading
import subprocess
from collections import deque
import edge_tts
import sounddevice as sd
from openai import OpenAI

try:
    from gradio_client import Client, handle_file
except Exception:
    Client = None
    handle_file = None

WAKE_REGEX = re.compile(
    r"\b(hey\s+jarvis|ei\s+jarvis|ok\s+jarvis|jarvis|járvis|jarves|hey\s+google|ok\s+google)\b",
    re.I
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REF_AUDIO_PATH = os.path.join(BASE_DIR, "jarvis_ref.wav")
# Se souber o que é falado no jarvis_ref.wav, coloque aqui para reduzir sotaque e eco:
REF_TEXT = ""
F5_SPACE_ID = "mrfakename/E2-F5-TTS"

class VoiceEngine:
    def __init__(self, on_estado, on_transcript, on_comando):
        self.on_estado = on_estado
        self.on_transcript = on_transcript
        self.on_comando = on_comando
        self.mic_ativo = False
        self.falando = False
        self.modo_wake = False

        self._f5_client = None
        self._audio_lock = threading.Lock()
        groq_key = os.getenv("GROQ_API_KEY")
        self.groq_client = OpenAI(
            base_url="https://api.groq.com/openai/v1",
            api_key=groq_key,
            timeout=15.0
        ) if groq_key else None

    def _obter_ref_audio(self):
        if os.path.isfile(REF_AUDIO_PATH):
            return REF_AUDIO_PATH
        mp3_alt = os.path.join(BASE_DIR, "jarvis_ref.mp3")
        if os.path.isfile(mp3_alt):
            return mp3_alt
        return None

    def _aparar_silencio_wav(self, caminho_wav, limiar=180):
        try:
            with wave.open(caminho_wav, "rb") as wf:
                params = wf.getparams()
                frames = wf.readframes(wf.getnframes())
            if params.sampwidth != 2 or params.nchannels != 1 or not frames:
                return
            amostras = array.array("h", frames)
            inicio = 0
            fim = len(amostras)
            while inicio < fim and abs(amostras[inicio]) < limiar:
                inicio += 1
            while fim > inicio and abs(amostras[fim - 1]) < limiar:
                fim -= 1
            # Mantém pequena margem de 120ms nas pontas para não cortar consoantes
            margem = int(params.framerate * 0.12)
            inicio = max(0, inicio - margem)
            fim = min(len(amostras), fim + margem)
            cortado = amostras[inicio:fim].tobytes()
            if len(cortado) > 1000:
                with wave.open(caminho_wav, "wb") as wf:
                    wf.setparams(params)
                    wf.writeframes(cortado)
        except Exception:
            pass

    def _gerar_f5_tts(self, texto, destino_wav):
        ref_path = self._obter_ref_audio()
        if not ref_path or Client is None or handle_file is None:
            return False

        try:
            if self._f5_client is None:
                self._f5_client = Client(F5_SPACE_ID)

            resultado = None
            for api_name in ("/infer", "/basic_tts", None):
                try:
                    kwargs = {
                        "ref_audio_orig": handle_file(ref_path),
                        "ref_text": REF_TEXT,
                        "gen_text": texto,
                    }
                    if api_name:
                        resultado = self._f5_client.predict(**kwargs, api_name=api_name)
                    else:
                        resultado = self._f5_client.predict(**kwargs)
                    if resultado:
                        break
                except TypeError:
                    try:
                        if api_name:
                            resultado = self._f5_client.predict(handle_file(ref_path), REF_TEXT, texto, api_name=api_name)
                        else:
                            resultado = self._f5_client.predict(handle_file(ref_path), REF_TEXT, texto)
                        if resultado:
                            break
                    except Exception:
                        continue
                except Exception:
                    continue

            origem_audio = resultado[0] if isinstance(resultado, (list, tuple)) and resultado else resultado
            if isinstance(origem_audio, dict):
                origem_audio = origem_audio.get("path") or origem_audio.get("value")

            if origem_audio and os.path.isfile(str(origem_audio)):
                with open(origem_audio, "rb") as src, open(destino_wav, "wb") as dst:
                    dst.write(src.read())
                if os.path.getsize(destino_wav) > 1000:
                    self._aparar_silencio_wav(destino_wav)
                    return True
        except Exception as e:
            print("F5-TTS indisponível no momento, usando fallback:", e)
        return False

    def parar_audio(self):
        try:
            mci = ctypes.windll.winmm.mciSendStringW
            mci("stop jarvis_voz", None, 0, None)
            mci("close jarvis_voz", None, 0, None)
        except Exception:
            pass
        self.falando = False

    def falar(self, texto, on_done=None):
        def _run():
            with self._audio_lock:
                try:
                    self.parar_audio()
                    self.falando = True
                    self.on_estado("falando")

                    texto_limpo = re.sub(r"https?://\S+", "", texto)
                    texto_limpo = re.sub(r"[\*_`#~>|•\[\]\(\)]", " ", texto_limpo)
                    texto_limpo = re.sub(r"[^\w\sáàâãéêíóôõúçÁÀÂÃÉÊÍÓÔÕÚÇ.,!?;:\-]", "", texto_limpo)
                    texto_limpo = re.sub(r"\s+", " ", texto_limpo).strip()

                    clonado_wav = os.path.join(tempfile.gettempdir(), "jarvis_f5.wav")
                    base_mp3 = os.path.join(tempfile.gettempdir(), "jarvis_base.mp3")

                    if self._gerar_f5_tts(texto_limpo, clonado_wav):
                        arquivo_final = clonado_wav
                        gerou = True
                    else:
                        arquivo_final = base_mp3
                        gerou = False
                        try:
                            async def gerar_edge():
                                com = edge_tts.Communicate(texto_limpo, "pt-BR-AntonioNeural", rate="+4%")
                                await com.save(base_mp3)
                            asyncio.run(gerar_edge())
                            gerou = True
                        except Exception:
                            gerou = False

                    if gerou:
                        mci = ctypes.windll.winmm.mciSendStringW
                        mci("close jarvis_voz", None, 0, None)
                        mci(f'open "{arquivo_final}" type mpegvideo alias jarvis_voz', None, 0, None)
                        mci("play jarvis_voz wait", None, 0, None)
                        mci("close jarvis_voz", None, 0, None)
                    else:
                        limpo = texto_limpo.replace("'", " ").replace('"', " ")
                        ps = f"Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Rate=1; $s.Speak('{limpo}')"
                        subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=subprocess.CREATE_NO_WINDOW)
                finally:
                    self.falando = False
                    self.on_estado("ouvindo" if self.mic_ativo else "idle")
                    if on_done:
                        on_done()

        threading.Thread(target=_run, daemon=True).start()

    def _transcrever_whisper(self, pcm_bytes, taxa=16000):
        if not self.groq_client:
            return None
        try:
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(taxa)
                wf.writeframes(pcm_bytes)
            buf.seek(0)
            buf.name = "audio.wav"
            res = self.groq_client.audio.transcriptions.create(
                model="whisper-large-v3-turbo",
                file=buf,
                language="pt",
                prompt="J.A.R.V.I.S., Gabriel, Windows, Premiere, After Effects, Minecraft, Downloads, VS Code, Spotify, YouTube"
            )
            return res.text.strip()
        except Exception as e:
            self.on_transcript(f"Erro Whisper: {e}")
            return None

    def alternar_microfone(self, ativo):
        self.mic_ativo = bool(ativo)
        if self.mic_ativo:
            threading.Thread(target=self._loop, daemon=True).start()
        else:
            self.on_estado("idle")
            self.on_transcript("Microfone desligado.")

    def _loop(self):
        taxa = 16000
        bloco = 1600
        pre_buffer = deque(maxlen=5)
        frames = []
        gravando = False
        silencio = 0
        ruido_base = 300.0

        self.on_estado("ouvindo")
        self.on_transcript("🎙️ Calibrando microfone...")

        try:
            with sd.RawInputStream(samplerate=taxa, channels=1, dtype="int16", blocksize=bloco) as stream:
                amostras = []
                for _ in range(5):
                    data, _ = stream.read(bloco)
                    s = array.array("h", bytes(data))
                    amostras.append(math.sqrt(sum(x * x for x in s) / len(s)))
                ruido_base = max(250.0, (sum(amostras) / len(amostras)) * 2.2)

                self.on_transcript("🎙️ Pronto! Pode falar..." if not self.modo_wake else '🎙️ Diga "Jarvis" + seu comando...')

                while self.mic_ativo:
                    data, _ = stream.read(bloco)
                    raw = bytes(data)

                    if self.falando:
                        gravando = False
                        frames.clear()
                        silencio = 0
                        continue

                    s = array.array("h", raw)
                    rms = math.sqrt(sum(x * x for x in s) / len(s))

                    if not gravando:
                        pre_buffer.append(raw)
                        if rms > ruido_base:
                            gravando = True
                            frames = list(pre_buffer)
                            silencio = 0
                            self.on_transcript("🔴 Ouvindo você falar...")
                    else:
                        frames.append(raw)
                        if rms <= ruido_base * 0.75:
                            silencio += 1
                        else:
                            silencio = 0

                        if silencio >= 9 or len(frames) >= 120:
                            gravando = False
                            pcm = b"".join(frames)
                            frames.clear()
                            silencio = 0

                            if len(pcm) >= 12000:
                                self.on_transcript("⚡ Transcrevendo com Whisper...")
                                texto = self._transcrever_whisper(pcm, taxa)
                                if texto and len(texto.strip(" .?!,")) >= 2:
                                    if texto.lower().strip(" .!") in ("obrigado", "obrigada", "legendas pela comunidade amara.org", "tchau"):
                                        self.on_transcript("🎙️ Pronto! Pode falar...")
                                        continue

                                    self.on_transcript(f"✓ {texto}")
                                    if self.modo_wake:
                                        if WAKE_REGEX.search(texto):
                                            cmd = WAKE_REGEX.sub("", texto).strip(" ,.?!;:-")
                                            self.on_comando(cmd or "Oi Jarvis")
                                    else:
                                        self.on_comando(texto)
                                else:
                                    self.on_transcript("🎙️ Pronto! Pode falar...")
        except Exception as e:
            self.on_transcript(f"Erro no microfone: {e}")
            self.mic_ativo = False
            self.on_estado("idle")

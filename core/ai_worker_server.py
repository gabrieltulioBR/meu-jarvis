"""Servidor JSON-RPC persistente (Python 3.12 .piper): faster-whisper, RapidOCR, Kokoro e Silero VAD com lazy-load e auto-unload (60s)."""
import base64
import gc
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
KOKORO_DIR = ROOT / "tiny-voca-ptbr-kokoro"
ESPEAK_WIN = r"C:\Program Files\eSpeak NG"
if os.path.isdir(ESPEAK_WIN) and ESPEAK_WIN not in os.environ.get("PATH", ""):
    os.environ["PATH"] = ESPEAK_WIN + os.pathsep + os.environ.get("PATH", "")

os.environ.setdefault("OMP_NUM_THREADS", "4")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")




class _SileroVADOnnx:
    """Executor Silero VAD v6 puro em ONNX Runtime + NumPy (0 MB de PyTorch)."""

    def __init__(self, model_path):
        import numpy as np
        import onnxruntime as ort

        self._np = np
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        self._session = ort.InferenceSession(
            str(model_path), providers=["CPUExecutionProvider"], sess_options=opts
        )
        self.reset()

    def reset(self):
        self._state = self._np.zeros((2, 1, 128), dtype=self._np.float32)
        self._context = self._np.zeros((1, 64), dtype=self._np.float32)
        self._sr = 16000

    def score_pcm16(self, pcm_bytes, sr=16000, reset=False):
        np = self._np
        sr = 16000 if int(sr) != 8000 else 8000
        if reset or sr != self._sr:
            self._sr = sr
            self._state = np.zeros((2, 1, 128), dtype=np.float32)
            ctx_len = 64 if sr == 16000 else 32
            self._context = np.zeros((1, ctx_len), dtype=np.float32)
        if not pcm_bytes:
            return 0.0
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if samples.size == 0:
            return 0.0
        num_samples = 512 if sr == 16000 else 256
        ctx_len = 64 if sr == 16000 else 32
        if self._context.shape[1] != ctx_len:
            self._context = np.zeros((1, ctx_len), dtype=np.float32)
        rem = samples.size % num_samples
        if rem:
            samples = np.pad(samples, (0, num_samples - rem), mode="constant")
        max_prob = 0.0
        sr_arr = np.array(sr, dtype=np.int64)
        for i in range(0, samples.size, num_samples):
            chunk = samples[i : i + num_samples].reshape(1, num_samples)
            inp = np.concatenate([self._context, chunk], axis=1).astype(np.float32)
            out, self._state = self._session.run(
                None, {"input": inp, "state": self._state, "sr": sr_arr}
            )
            self._context = inp[:, -ctx_len:]
            prob = float(out[0][0])
            if prob > max_prob:
                max_prob = prob
        return round(max_prob, 4)


def _localizar_silero_onnx():
    candidatos = [ROOT / "vozes" / "silero_vad.onnx"]
    spec = importlib.util.find_spec("silero_vad")
    if spec and spec.origin:
        candidatos.append(Path(spec.origin).parent / "data" / "silero_vad.onnx")
    for p in candidatos:
        if p.is_file():
            return p
    return None


class AIWorkerServer:
    """Mantém modelos sob demanda e descarrega automaticamente após idle_timeout segundos ociosos."""

    def __init__(self, idle_timeout=60.0):
        self.idle_timeout = float(idle_timeout)
        self._lock = threading.Lock()
        self._modelos = {}
        self._ultimo_uso = {}
        self._stop = threading.Event()
        self._watchdog = threading.Thread(target=self._loop_watchdog, name="AIWorkerIdleGC", daemon=True)
        self._watchdog.start()

    def _tocar_uso(self, nome):
        self._ultimo_uso[nome] = time.monotonic()

    def descarregar_modelo(self, nome=None):
        """Descarrega um modelo específico ou todos, executando del model e gc.collect()."""
        descarregados = []
        with self._lock:
            alvos = [nome] if nome else list(self._modelos.keys())
            for chave in alvos:
                if chave in self._modelos:
                    modelo = self._modelos.pop(chave)
                    self._ultimo_uso.pop(chave, None)
                    del modelo
                    descarregados.append(chave)
        if descarregados:
            gc.collect()
        return descarregados

    def _loop_watchdog(self):
        while not self._stop.is_set():
            self._stop.wait(min(5.0, max(0.2, self.idle_timeout / 4.0)))
            if self._stop.is_set():
                break
            agora = time.monotonic()
            expirados = []
            with self._lock:
                for chave, ts in list(self._ultimo_uso.items()):
                    if chave in self._modelos and (agora - ts) >= self.idle_timeout:
                        modelo = self._modelos.pop(chave)
                        self._ultimo_uso.pop(chave, None)
                        del modelo
                        expirados.append(chave)
            if expirados:
                gc.collect()

    def _obter_whisper(self):
        with self._lock:
            if "whisper" not in self._modelos:
                from faster_whisper import WhisperModel

                modelo_nome = os.getenv("JARVIS_WHISPER_MODEL", "small")
                self._modelos["whisper"] = WhisperModel(
                    modelo_nome,
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=4,
                )
            self._tocar_uso("whisper")
            return self._modelos["whisper"]

    def _obter_ocr(self):
        with self._lock:
            if "ocr" not in self._modelos:
                from rapidocr_onnxruntime import RapidOCR

                self._modelos["ocr"] = RapidOCR()
            self._tocar_uso("ocr")
            return self._modelos["ocr"]

    def _obter_vad(self):
        with self._lock:
            if "vad" not in self._modelos:
                modelo_path = _localizar_silero_onnx()
                if not modelo_path:
                    raise FileNotFoundError("silero_vad.onnx não encontrado no ambiente .piper ou vozes/")
                self._modelos["vad"] = _SileroVADOnnx(modelo_path)
            self._tocar_uso("vad")
            return self._modelos["vad"]

    def _obter_kokoro(self):
        with self._lock:
            if "kokoro" not in self._modelos:
                # 1) Tenta kokoro-onnx se modelos padrão estiverem presentes
                try:
                    import kokoro_onnx

                    onnx_path = ROOT / "vozes" / "kokoro-v1.0.onnx"
                    voices_path = ROOT / "vozes" / "voices-v1.0.bin"
                    if onnx_path.is_file() and voices_path.is_file():
                        self._modelos["kokoro"] = ("kokoro_onnx", kokoro_onnx.Kokoro(str(onnx_path), str(voices_path)))
                except Exception:
                    pass

                # 2) Fallback nativo para tiny-voca-ptbr-kokoro (ONNX PT-BR local)
                if "kokoro" not in self._modelos:
                    if str(KOKORO_DIR) not in sys.path:
                        sys.path.insert(0, str(KOKORO_DIR))
                    cwd_antigo = os.getcwd()
                    try:
                        os.chdir(str(KOKORO_DIR))
                        from tiny_voca_ptbr import Voice

                        self._modelos["kokoro"] = ("tiny_voca", Voice())
                    finally:
                        os.chdir(cwd_antigo)
            self._tocar_uso("kokoro")
            return self._modelos["kokoro"]

    def _handle_transcribe(self, params):
        wav_path = str(params.get("wav_path") or "").strip()
        if not wav_path or not os.path.isfile(wav_path):
            raise FileNotFoundError(f"Arquivo de áudio ausente: {wav_path}")
        prompt = str(params.get("prompt") or "")
        language = params.get("language") or None
        model = self._obter_whisper()
        segments, info = model.transcribe(
            wav_path,
            language=language,
            initial_prompt=prompt or None,
            beam_size=1,
            vad_filter=True,
        )
        texto = " ".join(seg.text.strip() for seg in segments if seg.text).strip()
        self._tocar_uso("whisper")
        return {"texto": texto, "idioma": getattr(info, "language", "")}

    def _handle_ocr(self, params):
        img_path = str(params.get("image_path") or "").strip()
        if not img_path or not os.path.isfile(img_path):
            raise FileNotFoundError(f"Imagem ausente: {img_path}")
        offset_x = int(params.get("offset_x", 0))
        offset_y = int(params.get("offset_y", 0))
        min_conf = float(params.get("min_conf", 0.45))

        engine = self._obter_ocr()
        res, _ = engine(img_path)
        self._tocar_uso("ocr")

        elementos = []
        for item in (res or [])[:50]:
            try:
                box, txt, conf = item[0], item[1], float(item[2])
                if not txt or conf < min_conf:
                    continue
                xs = [p[0] for p in box]
                ys = [p[1] for p in box]
                x1, y1 = int(offset_x + min(xs)), int(offset_y + min(ys))
                x2, y2 = int(offset_x + max(xs)), int(offset_y + max(ys))
                elementos.append(
                    {
                        "tipo": "OCRText",
                        "nome": str(txt).strip()[:120],
                        "automation_id": "",
                        "x": (x1 + x2) // 2,
                        "y": (y1 + y2) // 2,
                        "bbox": [x1, y1, x2, y2],
                        "conf": round(conf, 3),
                    }
                )
            except Exception:
                continue
        return {"elementos": elementos, "total": len(elementos)}

    def _handle_tts_kokoro(self, params):
        import soundfile as sf

        texto = str(params.get("texto") or "").strip()
        output_wav = str(params.get("output_wav") or "").strip()
        genero = "F" if str(params.get("genero", "M")).upper().startswith("F") else "M"
        if not texto or not output_wav:
            raise ValueError("texto e output_wav são obrigatórios")

        Path(output_wav).parent.mkdir(parents=True, exist_ok=True)
        tipo, engine = self._obter_kokoro()
        if tipo == "kokoro_onnx":
            voz = "pf_dora" if genero == "F" else "pm_alex"
            audio, sr = engine.create(texto, voice=voz, speed=1.0, lang="pt-br")
            sf.write(output_wav, audio, int(sr), subtype="PCM_16")
        else:
            audio, _ = engine.speak(texto, genero)
            sf.write(output_wav, audio, 24000, subtype="PCM_16")
        self._tocar_uso("kokoro")
        tamanho = os.path.getsize(output_wav) if os.path.isfile(output_wav) else 0
        return {"ok": tamanho > 1024, "output_wav": output_wav, "bytes": tamanho}

    def _handle_vad(self, params):
        pcm_b64 = str(params.get("pcm_b64") or "")
        sr = int(params.get("sr", 16000))
        reset = bool(params.get("reset", False))
        threshold = float(params.get("threshold", 0.5))
        pcm_bytes = base64.b64decode(pcm_b64) if pcm_b64 else b""
        vad = self._obter_vad()
        prob = vad.score_pcm16(pcm_bytes, sr=sr, reset=reset)
        self._tocar_uso("vad")
        return {"prob": prob, "fala": prob >= threshold}

    def processar(self, req):
        req_id = req.get("id")
        metodo = req.get("method", "")
        params = req.get("params") or {}
        try:
            if metodo == "ping":
                with self._lock:
                    carregados = list(self._modelos.keys())
                res = {"ok": True, "modelos_carregados": carregados}
            elif metodo == "transcribe":
                res = self._handle_transcribe(params)
            elif metodo == "ocr":
                res = self._handle_ocr(params)
            elif metodo == "tts_kokoro":
                res = self._handle_tts_kokoro(params)
            elif metodo == "vad":
                res = self._handle_vad(params)
            elif metodo == "unload":
                descarregados = self.descarregar_modelo(params.get("modelo"))
                res = {"ok": True, "descarregados": descarregados}
            elif metodo == "shutdown":
                self.descarregar_modelo()
                self._stop.set()
                res = {"ok": True}
            else:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Método desconhecido: {metodo}"}}
            return {"jsonrpc": "2.0", "id": req_id, "result": res}
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": f"{type(exc).__name__}: {exc}"}}

    def parar(self):
        self._stop.set()
        self.descarregar_modelo()


def main():
    # Redireciona prints de bibliotecas para stderr para preservar o canal JSON-RPC no stdout
    pipe_out, sys.stdout = sys.stdout, sys.stderr
    idle_s = float(os.getenv("JARVIS_WORKER_IDLE_S", "60"))
    server = AIWorkerServer(idle_timeout=idle_s)
    print(json.dumps({"jsonrpc": "2.0", "method": "ready", "params": {"idle_s": idle_s}}), file=pipe_out, flush=True)
    try:
        for linha in sys.stdin:
            linha = linha.strip()
            if not linha:
                continue
            try:
                req = json.loads(linha)
            except ValueError:
                continue
            resp = server.processar(req)
            print(json.dumps(resp, ensure_ascii=False), file=pipe_out, flush=True)
            if req.get("method") == "shutdown":
                break
    finally:
        server.parar()


if __name__ == "__main__":
    main()

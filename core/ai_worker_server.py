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
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
KOKORO_DIR = ROOT / "tiny-voca-ptbr-kokoro"
PARAKEET_DIR = ROOT / "vozes" / "parakeet-tdt-0.6b-v3-int8"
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

    def _obter_speaker(self):
        with self._lock:
            if "speaker" not in self._modelos:
                import sherpa_onnx

                modelo_path = ROOT / "vozes" / "speaker_campplus.onnx"
                if not self._validar_arquivo_onnx(modelo_path, 5_000_000):
                    raise FileNotFoundError("vozes/speaker_campplus.onnx não encontrado ou incompleto")
                cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                    model=str(modelo_path),
                    num_threads=2,
                    provider="cpu",
                )
                self._modelos["speaker"] = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
            self._tocar_uso("speaker")
            return self._modelos["speaker"]

    def _handle_speaker_embed(self, params):
        import numpy as np

        pcm_b64 = str(params.get("pcm_b64") or "")
        sr = int(params.get("sr", 16000))
        if not pcm_b64:
            raise ValueError("pcm_b64 ausente")
        pcm = base64.b64decode(pcm_b64)
        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        if samples.size < int(sr * 0.25):
            return {"ok": False, "motivo": "Áudio curto demais para embedding neural."}
        ext = self._obter_speaker()
        stream = ext.create_stream()
        stream.accept_waveform(sr, samples)
        stream.input_finished()
        emb = np.asarray(ext.compute(stream), dtype=np.float32)
        norma = float(np.linalg.norm(emb)) or 1.0
        self._tocar_uso("speaker")
        return {
            "ok": True,
            "engine": "sherpa_campplus_onnx",
            "dim": int(emb.size),
            "embedding": (emb / norma).tolist(),
        }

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

    @staticmethod
    def _parakeet_disponivel() -> bool:
        return all(
            (PARAKEET_DIR / arq).is_file()
            for arq in ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
        )

    def _obter_parakeet(self):
        with self._lock:
            if "parakeet" not in self._modelos:
                import sherpa_onnx

                if not self._parakeet_disponivel():
                    raise FileNotFoundError(f"Modelo Parakeet TDT v3 ausente em {PARAKEET_DIR}")
                self._modelos["parakeet"] = sherpa_onnx.OfflineRecognizer.from_transducer(
                    encoder=str(PARAKEET_DIR / "encoder.int8.onnx"),
                    decoder=str(PARAKEET_DIR / "decoder.int8.onnx"),
                    joiner=str(PARAKEET_DIR / "joiner.int8.onnx"),
                    tokens=str(PARAKEET_DIR / "tokens.txt"),
                    num_threads=4,
                    sample_rate=16000,
                    feature_dim=80,
                    decoding_method="greedy_search",
                    model_type="nemo_transducer",
                    provider="cpu",
                )
            self._tocar_uso("parakeet")
            return self._modelos["parakeet"]

    def _transcrever_parakeet(self, wav_path: str) -> str:
        import numpy as np
        import soundfile as sf

        audio, sr = sf.read(wav_path, dtype="float32")
        if audio.ndim > 1:
            audio = np.mean(audio, axis=1)
        if int(sr) != 16000 and audio.size > 0:
            n_out = max(1, int(round(audio.size * 16000.0 / float(sr))))
            x_old = np.linspace(0.0, 1.0, audio.size, endpoint=False)
            x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
            audio = np.interp(x_new, x_old, audio).astype(np.float32)
        rec = self._obter_parakeet()
        stream = rec.create_stream()
        stream.accept_waveform(16000, audio)
        rec.decode_stream(stream)
        self._tocar_uso("parakeet")
        return str(getattr(stream.result, "text", "") or "").strip()

    def _handle_transcribe(self, params):
        wav_path = str(params.get("wav_path") or "").strip()
        if not wav_path or not os.path.isfile(wav_path):
            raise FileNotFoundError(f"Arquivo de áudio ausente: {wav_path}")
        prompt = str(params.get("prompt") or "")
        language = params.get("language") or None
        engine_pref = str(params.get("engine") or os.getenv("JARVIS_LOCAL_STT_ENGINE", "auto")).strip().lower()

        # 1) NVIDIA Parakeet TDT 0.6B v3 INT8 (sherpa-onnx): 5-10x mais rápido em CPU, PT-BR nativo e zero alucinações
        if engine_pref in ("auto", "parakeet") and self._parakeet_disponivel():
            try:
                texto_pk = self._transcrever_parakeet(wav_path)
                if texto_pk:
                    return {"texto": texto_pk, "idioma": "pt", "engine": "parakeet_tdt_v3"}
            except Exception:
                if engine_pref == "parakeet":
                    raise

        # 2) Fallback / alternativa: faster-whisper int8 com beam_size=3 e temperature=0.0
        model = self._obter_whisper()
        segments, info = model.transcribe(
            wav_path,
            language=language or "pt",
            initial_prompt=prompt or None,
            beam_size=3,
            temperature=0.0,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 550, "speech_pad_ms": 300},
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
        )
        texto = " ".join(seg.text.strip() for seg in segments if seg.text).strip()
        self._tocar_uso("whisper")
        return {"texto": texto, "idioma": getattr(info, "language", "pt"), "engine": "faster_whisper"}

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

    _URLS_YUNET = (
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2026may.onnx",
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    )
    _URLS_SFACE = (
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    )

    @staticmethod
    def _validar_arquivo_onnx(caminho: Path, tamanho_min_bytes: int) -> bool:
        if not caminho.is_file():
            return False
        tam = caminho.stat().st_size
        if tam < int(tamanho_min_bytes):
            return False
        try:
            cab = caminho.read_bytes()[:64]
            if cab.startswith((b"<", b"version https://git-lfs", b"{")):
                return False
            # Cabeçalho protobuf ONNX normalmente inicia com field 1 (ir_version, tag 0x08) ou 0x12
            return len(cab) >= 16 and cab[0] in (0x08, 0x12, 0x1A, 0x22, 0x3A)
        except OSError:
            return False

    def _baixar_modelo_onnx(self, urls, destino: Path, tamanho_min_bytes: int, timeout_s=25.0) -> bool:
        import urllib.request

        if self._validar_arquivo_onnx(destino, tamanho_min_bytes):
            return True
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_suffix(".onnx.tmp")
        for url in urls:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "meu-jarvis/2.0"})
                with urllib.request.urlopen(req, timeout=float(timeout_s)) as resp, tmp.open("wb") as out:
                    while True:
                        bloco = resp.read(65536)
                        if not bloco:
                            break
                        out.write(bloco)
                if self._validar_arquivo_onnx(tmp, tamanho_min_bytes):
                    tmp.replace(destino)
                    return True
            except Exception:
                pass
            finally:
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
        return False

    def _handle_face_ensure_models(self, params):
        yunet = ROOT / "vozes" / "face_detection_yunet.onnx"
        sface = ROOT / "vozes" / "face_recognition_sface.onnx"
        permitir_download = bool(params.get("baixar", True))
        ok_y = self._validar_arquivo_onnx(yunet, 100_000)
        ok_s = self._validar_arquivo_onnx(sface, 10_000_000)
        if permitir_download and not ok_y:
            ok_y = self._baixar_modelo_onnx(self._URLS_YUNET, yunet, 100_000, timeout_s=15.0)
        if permitir_download and not ok_s:
            ok_s = self._baixar_modelo_onnx(self._URLS_SFACE, sface, 10_000_000, timeout_s=45.0)
        return {
            "ok": bool(ok_y and ok_s),
            "yunet": bool(ok_y),
            "sface": bool(ok_s),
            "yunet_path": str(yunet),
            "sface_path": str(sface),
        }

    @staticmethod
    def _analisar_qualidade_quadros(quadros):
        """Seleciona o frame mais nítido (Laplaciano) e avalia exposição e variação sutil entre 3 frames."""
        import cv2
        import numpy as np

        if not quadros:
            return None, {"ok": False, "aviso": "Nenhum quadro capturado."}
        melhor = quadros[0]
        melhor_nitidez = -1.0
        melhor_brilho = 0.0
        grays = []
        for fr in quadros:
            g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
            grays.append(cv2.resize(g, (160, 120)).astype(np.float32))
            nit = float(cv2.Laplacian(g, cv2.CV_64F).var())
            bri = float(np.mean(g))
            if nit > melhor_nitidez:
                melhor_nitidez = nit
                melhor_brilho = bri
                melhor = fr

        variacao = 1.0
        if len(grays) >= 2:
            diffs = [float(np.mean(np.abs(grays[i] - grays[i - 1]))) for i in range(1, len(grays))]
            variacao = max(diffs) if diffs else 0.0

        aviso = ""
        if melhor_brilho < 18.0:
            aviso = "Câmera tampada ou ambiente escuro demais."
        elif melhor_nitidez < 8.0:
            aviso = "Imagem muito borrada ou sem foco na câmera."
        elif len(grays) >= 3 and variacao < 0.05:
            aviso = "Imagem totalmente estática suspeita (sem variação entre quadros)."

        return melhor, {
            "ok": not bool(aviso),
            "nitidez": round(melhor_nitidez, 2),
            "brilho": round(melhor_brilho, 1),
            "variacao": round(variacao, 3),
            "aviso": aviso,
        }

    @staticmethod
    def _capturar_quadros_webcam(camera_index=0, quantidade=3, intervalo_s=0.15):
        import cv2

        backend = getattr(cv2, "CAP_DSHOW", 0)
        cap = cv2.VideoCapture(int(camera_index), backend)
        if not cap.isOpened():
            cap.release()
            cap = cv2.VideoCapture(int(camera_index))
        try:
            if not cap.isOpened():
                return []
            # Aquece auto-exposição em 2 quadros descartáveis
            for _ in range(2):
                cap.read()
            quadros = []
            for idx in range(max(1, int(quantidade))):
                ok, f = cap.read()
                if ok and f is not None:
                    quadros.append(f)
                if idx < int(quantidade) - 1:
                    time.sleep(float(intervalo_s))
            return quadros
        finally:
            cap.release()

    @staticmethod
    def _capturar_quadro_webcam(camera_index=0):
        quadros = AIWorkerServer._capturar_quadros_webcam(camera_index=camera_index, quantidade=3, intervalo_s=0.12)
        melhor, _ = AIWorkerServer._analisar_qualidade_quadros(quadros)
        return melhor

    @staticmethod
    def _comparar_rostos_cv2(ref_bgr, cur_bgr, tolerancia=0.62):
        import cv2
        import numpy as np

        yunet = ROOT / "vozes" / "face_detection_yunet.onnx"
        sface = ROOT / "vozes" / "face_recognition_sface.onnx"
        if yunet.is_file() and sface.is_file() and hasattr(cv2, "FaceDetectorYN") and hasattr(cv2, "FaceRecognizerSF"):
            try:
                det = cv2.FaceDetectorYN.create(str(yunet), "", (320, 320))
                rec = cv2.FaceRecognizerSF.create(str(sface), "")

                def _emb(img):
                    h, w = img.shape[:2]
                    det.setInputSize((w, h))
                    _, faces = det.detect(img)
                    if faces is None or len(faces) == 0:
                        return None
                    alinhado = rec.alignCrop(img, faces[0])
                    return rec.feature(alinhado)

                e1, e2 = _emb(ref_bgr), _emb(cur_bgr)
                if e1 is not None and e2 is not None:
                    score = float(rec.match(e1, e2, cv2.FaceRecognizerSF_FR_COSINE))
                    return {"autorizado": score >= 0.363, "score": round(score, 3), "engine": "opencv_sface"}
            except Exception:
                pass

        # Comparação multi-recurso leve (recorte central do retrato + gradiente estrutural + histograma HSV)
        def _recorte_retrato(img):
            h, w = img.shape[:2]
            y1, y2 = int(h * 0.12), int(h * 0.88)
            x1, x2 = int(w * 0.20), int(w * 0.80)
            crop = img[y1:y2, x1:x2] if (y2 > y1 and x2 > x1) else img
            return cv2.resize(crop, (160, 160))

        r_crop = _recorte_retrato(ref_bgr)
        c_crop = _recorte_retrato(cur_bgr)
        r_hsv = cv2.cvtColor(r_crop, cv2.COLOR_BGR2HSV)
        c_hsv = cv2.cvtColor(c_crop, cv2.COLOR_BGR2HSV)
        h_ref = cv2.normalize(cv2.calcHist([r_hsv], [0, 1], None, [16, 16], [0, 180, 0, 256]), None)
        h_cur = cv2.normalize(cv2.calcHist([c_hsv], [0, 1], None, [16, 16], [0, 180, 0, 256]), None)
        s_hist = max(0.0, float(cv2.compareHist(h_ref, h_cur, cv2.HISTCMP_CORREL)))

        r_gray = cv2.equalizeHist(cv2.cvtColor(r_crop, cv2.COLOR_BGR2GRAY)).astype(np.float32)
        c_gray = cv2.equalizeHist(cv2.cvtColor(c_crop, cv2.COLOR_BGR2GRAY)).astype(np.float32)
        rx, ry = cv2.Sobel(r_gray, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(r_gray, cv2.CV_32F, 0, 1, ksize=3)
        cx, cy = cv2.Sobel(c_gray, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(c_gray, cv2.CV_32F, 0, 1, ksize=3)
        r_mag = cv2.magnitude(rx, ry).flatten()
        c_mag = cv2.magnitude(cx, cy).flatten()
        denom = float(np.linalg.norm(r_mag) * np.linalg.norm(c_mag)) or 1.0
        s_grad = max(0.0, float(np.dot(r_mag, c_mag) / denom))

        score = 0.40 * s_hist + 0.60 * s_grad
        return {"autorizado": score >= float(tolerancia), "score": round(score, 3), "engine": "opencv_portrait"}

    def _handle_face_capture(self, params):
        import cv2

        output_path = str(params.get("output_path") or "").strip()
        cam_idx = int(params.get("camera_index", 0))
        if not output_path:
            raise ValueError("output_path é obrigatório")
        frame = self._capturar_quadro_webcam(camera_index=cam_idx)
        if frame is None:
            return {"ok": False, "erro": "Webcam indisponível ou bloqueada."}
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(output_path, frame)
        return {"ok": os.path.isfile(output_path), "caminho": output_path}

    def _handle_face_verify(self, params):
        import cv2

        ref_path = str(params.get("ref_path") or "").strip()
        probe_path = str(params.get("probe_path") or "").strip()
        probe_paths = params.get("probe_paths") or []
        tolerancia = float(params.get("tolerancia", 0.62))
        cam_idx = int(params.get("camera_index", 0))
        if not ref_path or not os.path.isfile(ref_path):
            return {"autorizado": False, "motivo": "Rosto de referência não cadastrado."}
        ref = cv2.imread(ref_path)
        if ref is None:
            return {"autorizado": False, "motivo": "Imagem de referência ilegível."}

        qualidade = {"ok": True, "aviso": ""}
        if probe_paths:
            quadros = [cv2.imread(str(p)) for p in probe_paths if p and os.path.isfile(str(p))]
            quadros = [q for q in quadros if q is not None]
            cur, qualidade = self._analisar_qualidade_quadros(quadros)
        elif probe_path and os.path.isfile(probe_path):
            cur = cv2.imread(probe_path)
        else:
            quadros = self._capturar_quadros_webcam(camera_index=cam_idx, quantidade=3, intervalo_s=0.15)
            cur, qualidade = self._analisar_qualidade_quadros(quadros)

        if cur is None:
            return {"autorizado": False, "motivo": "Webcam indisponível ou sem captura."}
        if not qualidade.get("ok", True):
            return {
                "autorizado": False,
                "score": 0.0,
                "qualidade": qualidade,
                "motivo": qualidade.get("aviso", "Qualidade de câmera insuficiente."),
            }
        res = self._comparar_rostos_cv2(ref, cur, tolerancia=tolerancia)
        res["qualidade"] = qualidade
        res["motivo"] = "Rosto validado." if res["autorizado"] else "Rosto não reconhecido."
        return res

    def _handle_face_live_scan(self, params):
        from core.face_hud import executar_scanner_visual_webcam

        yunet = ROOT / "vozes" / "face_detection_yunet.onnx"
        sface = ROOT / "vozes" / "face_recognition_sface.onnx"
        return executar_scanner_visual_webcam(
            modo=str(params.get("modo", "verificar")),
            ref_path=str(params.get("ref_path") or ""),
            output_path=str(params.get("output_path") or ""),
            yunet_path=str(yunet) if self._validar_arquivo_onnx(yunet, 100_000) else "",
            sface_path=str(sface) if self._validar_arquivo_onnx(sface, 10_000_000) else "",
            duracao_s=float(params.get("duracao_s", 4.5)),
            camera_index=int(params.get("camera_index", 0)),
            headless=bool(params.get("headless", False)),
            comparador_fallback=self._comparar_rostos_cv2,
            multi_angulo=bool(params.get("multi_angulo", True)),
            embeddings_ref_poses=params.get("embeddings_ref_poses") or None,
        )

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
            elif metodo == "speaker_embed":
                res = self._handle_speaker_embed(params)
            elif metodo == "face_capture":
                res = self._handle_face_capture(params)
            elif metodo == "face_verify":
                res = self._handle_face_verify(params)
            elif metodo == "face_ensure_models":
                res = self._handle_face_ensure_models(params)
            elif metodo == "face_live_scan":
                res = self._handle_face_live_scan(params)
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

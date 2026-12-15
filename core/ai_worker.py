"""Cliente JSON-RPC persistente para o worker Python 3.12 (.piper): faster-whisper, RapidOCR, Kokoro e Silero VAD."""
import atexit
import base64
import json
import os
from pathlib import Path
import queue
import subprocess
import tempfile
import threading
import time
import wave

ROOT = Path(__file__).resolve().parents[1]
SERVER_SCRIPT = ROOT / "core" / "ai_worker_server.py"
FLAGS = subprocess.CREATE_NO_WINDOW


def localizar_python_worker():
    """Localiza o interpretador Python 3.12 do ambiente .piper."""
    for cand in (
        ROOT / ".piper" / "Scripts" / "python.exe",
        ROOT / ".piper" / "python.exe",
    ):
        if cand.is_file():
            return cand
    return None


def worker_disponivel() -> bool:
    return localizar_python_worker() is not None and SERVER_SCRIPT.is_file()


class AIWorkerClient:
    """Gerencia o subprocesso JSON-RPC persistente sob demanda com auto-encerramento quando ocioso."""

    def __init__(self, idle_proc_s=180.0):
        self._lock = threading.Lock()
        self._proc = None
        self._req_id = 0
        self._idle_proc_s = float(idle_proc_s)
        self._timer = None

    def _agendar_reap(self):
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(self._idle_proc_s, self.fechar)
        self._timer.daemon = True
        self._timer.start()

    def _garantir_processo(self):
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        py_exe = localizar_python_worker()
        if not py_exe or not SERVER_SCRIPT.is_file():
            raise RuntimeError("Worker Python 3.12 (.piper) não encontrado.")
        self._proc = subprocess.Popen(
            [str(py_exe), "-u", str(SERVER_SCRIPT)],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            creationflags=FLAGS,
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        # Consome handshake inicial {"method": "ready"}
        pronto = queue.Queue()

        def _ler_ready():
            try:
                pronto.put(self._proc.stdout.readline())
            except Exception:
                pronto.put("")

        threading.Thread(target=_ler_ready, daemon=True).start()
        try:
            linha = pronto.get(timeout=8.0)
            if not linha:
                raise RuntimeError("Worker encerrou durante inicialização.")
        except queue.Empty:
            self.fechar()
            raise TimeoutError("Timeout ao iniciar AIWorkerServer.")
        return self._proc

    def chamar(self, metodo, params=None, timeout=25.0):
        with self._lock:
            if self._timer:
                self._timer.cancel()
            ultimo_erro = None
            for tentativa in range(2):
                try:
                    proc = self._garantir_processo()
                    self._req_id += 1
                    rid = self._req_id
                    payload = json.dumps(
                        {"jsonrpc": "2.0", "id": rid, "method": metodo, "params": params or {}},
                        ensure_ascii=False,
                    )
                    proc.stdin.write(payload + "\n")
                    proc.stdin.flush()

                    fila = queue.Queue()

                    def _ler(p=proc, q=fila):
                        try:
                            q.put(p.stdout.readline())
                        except Exception:
                            q.put("")

                    threading.Thread(target=_ler, daemon=True).start()
                    try:
                        linha = fila.get(timeout=float(timeout))
                    except queue.Empty:
                        self._fechar_unsafe()
                        raise TimeoutError(f"Timeout no método JSON-RPC '{metodo}'.")

                    if not linha:
                        self._fechar_unsafe()
                        raise BrokenPipeError(f"Worker encerrou inesperadamente em '{metodo}'.")

                    resp = json.loads(linha)
                    self._agendar_reap()
                    if "error" in resp:
                        raise RuntimeError(resp["error"].get("message", "Erro no AIWorkerServer"))
                    return resp.get("result") or {}
                except (BrokenPipeError, OSError) as exc:
                    ultimo_erro = exc
                    self._fechar_unsafe()
                    if tentativa == 0:
                        continue
                    raise RuntimeError(f"Falha de comunicação com AIWorkerServer em '{metodo}': {exc}") from exc
            raise RuntimeError(f"Falha no AIWorkerServer: {ultimo_erro}")

    def _fechar_unsafe(self):
        if self._timer:
            self._timer.cancel()
            self._timer = None
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                if proc.poll() is None:
                    try:
                        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "shutdown"}) + "\n")
                        proc.stdin.flush()
                        proc.wait(timeout=1.5)
                    except Exception:
                        proc.kill()
                        proc.wait(timeout=3.0)
            except Exception:
                pass
            for pipe in (proc.stdin, proc.stdout):
                try:
                    if pipe:
                        pipe.close()
                except Exception:
                    pass

    def fechar(self):
        with self._lock:
            self._fechar_unsafe()


worker_client = AIWorkerClient()
atexit.register(worker_client.fechar)


def transcrever_offline_worker(pcm_bytes, prompt="", language=None, timeout=25.0) -> str:
    """Envia PCM 16 kHz mono int16 ao worker faster-whisper (small/int8) e retorna o texto."""
    if not pcm_bytes or not worker_disponivel():
        return ""
    try:
        with tempfile.TemporaryDirectory(prefix="jarvis-stt-") as tmp:
            wav_path = Path(tmp) / "audio.wav"
            with wave.open(str(wav_path), "wb") as f:
                f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                f.writeframes(pcm_bytes)
            res = worker_client.chamar(
                "transcribe",
                {"wav_path": str(wav_path), "prompt": prompt, "language": language},
                timeout=timeout,
            )
            return str(res.get("texto") or "").strip()
    except Exception:
        return ""


def extrair_ocr_worker(img, offset_x=0, offset_y=0, min_conf=0.45, timeout=12.0) -> list:
    """Envia imagem Pillow ao worker RapidOCR (ONNX) e retorna lista de elementos OCRText com (x, y)."""
    if img is None or not worker_disponivel():
        return []
    try:
        with tempfile.TemporaryDirectory(prefix="jarvis-ocr-") as tmp:
            img_path = Path(tmp) / "tela.png"
            img.convert("RGB").save(img_path, format="PNG")
            res = worker_client.chamar(
                "ocr",
                {
                    "image_path": str(img_path),
                    "offset_x": int(offset_x),
                    "offset_y": int(offset_y),
                    "min_conf": float(min_conf),
                },
                timeout=timeout,
            )
            return list(res.get("elementos") or [])
    except Exception:
        return []


def sintetizar_kokoro_worker(texto, destino_wav, genero="M", timeout=15.0) -> bool:
    """Sintetiza áudio Kokoro PT-BR via worker JSON-RPC persistente (.piper Python 3.12)."""
    if not texto or not worker_disponivel():
        return False
    try:
        res = worker_client.chamar(
            "tts_kokoro",
            {"texto": str(texto).strip(), "output_wav": str(Path(destino_wav).resolve()), "genero": genero},
            timeout=timeout,
        )
        return bool(res.get("ok")) and os.path.isfile(destino_wav) and os.path.getsize(destino_wav) > 1024
    except Exception:
        return False


def extrair_embedding_voz_worker(pcm_bytes, sr=16000, timeout=10.0):
    """Extrai embedding neural de locutor (3D-Speaker CAM++ 512-D ONNX) via worker 3.12."""
    modelo = ROOT / "vozes" / "speaker_campplus.onnx"
    if not pcm_bytes or not worker_disponivel() or not modelo.is_file() or modelo.stat().st_size < 5_000_000:
        return None
    try:
        res = worker_client.chamar(
            "speaker_embed",
            {"pcm_b64": base64.b64encode(pcm_bytes).decode("ascii"), "sr": int(sr)},
            timeout=timeout,
        )
        if res.get("ok") and isinstance(res.get("embedding"), list) and len(res["embedding"]) >= 64:
            return res
    except Exception:
        pass
    return None


def detectar_voz_vad_worker(pcm_bytes, sr=16000, threshold=0.5, reset=False, timeout=1.5):
    """Avalia probabilidade neural de voz humana (Silero VAD v6 ONNX) via worker 3.12."""
    if not pcm_bytes or not worker_disponivel():
        return None
    try:
        res = worker_client.chamar(
            "vad",
            {
                "pcm_b64": base64.b64encode(pcm_bytes).decode("ascii"),
                "sr": int(sr),
                "threshold": float(threshold),
                "reset": bool(reset),
            },
            timeout=timeout,
        )
        if "prob" in res:
            return float(res["prob"])
    except Exception:
        pass
    return None


def capturar_rosto_worker(output_path, camera_index=0, timeout=10.0) -> dict:
    """Captura 1 quadro sob demanda da webcam via OpenCV no worker 3.12 e fecha a câmera imediatamente."""
    if not worker_disponivel():
        return {"ok": False, "erro": "Worker Python 3.12 indisponível."}
    try:
        return worker_client.chamar(
            "face_capture",
            {"output_path": str(Path(output_path).resolve()), "camera_index": int(camera_index)},
            timeout=timeout,
        )
    except Exception as exc:
        return {"ok": False, "erro": str(exc)}


def garantir_modelos_faciais_worker(baixar=True, timeout=60.0) -> dict:
    """Garante YuNet + SFace ONNX em vozes/ sob demanda via worker 3.12 (com fallback offline)."""
    if not worker_disponivel():
        return {"ok": False, "yunet": False, "sface": False}
    try:
        return worker_client.chamar("face_ensure_models", {"baixar": bool(baixar)}, timeout=timeout)
    except Exception:
        return {"ok": False, "yunet": False, "sface": False}


def verificar_rosto_worker(ref_path, probe_path="", probe_paths=None, tolerancia=0.62, camera_index=0, timeout=12.0) -> dict:
    """Verifica rosto sob demanda via OpenCV no worker 3.12 (3 frames + Laplaciano + YuNet/SFace)."""
    if not worker_disponivel():
        return {"autorizado": False, "motivo": "Worker Python 3.12 indisponível."}
    try:
        return worker_client.chamar(
            "face_verify",
            {
                "ref_path": str(Path(ref_path).resolve()),
                "probe_path": str(Path(probe_path).resolve()) if probe_path else "",
                "probe_paths": [str(Path(p).resolve()) for p in (probe_paths or []) if p],
                "tolerancia": float(tolerancia),
                "camera_index": int(camera_index),
            },
            timeout=timeout,
        )
    except Exception as exc:
        return {"autorizado": False, "motivo": f"Erro no worker facial: {exc}"}


def scanner_facial_vivo_worker(
    modo="verificar",
    ref_path="",
    output_path="",
    duracao_s=4.5,
    camera_index=0,
    headless=False,
    multi_angulo=True,
    embeddings_ref_poses=None,
    timeout=None,
) -> dict:
    """Abre pop-up estilo Apple Face ID / Roblox via worker 3.12 e fecha câmera ao concluir."""
    if not worker_disponivel():
        return {"ok": False, "autorizado": False, "motivo": "Worker Python 3.12 indisponível."}
    to = float(timeout) if timeout is not None else (38.0 if str(modo) == "cadastrar" else 22.0)
    try:
        return worker_client.chamar(
            "face_live_scan",
            {
                "modo": str(modo),
                "ref_path": str(Path(ref_path).resolve()) if ref_path else "",
                "output_path": str(Path(output_path).resolve()) if output_path else "",
                "duracao_s": float(duracao_s),
                "camera_index": int(camera_index),
                "headless": bool(headless),
                "multi_angulo": bool(multi_angulo),
                "embeddings_ref_poses": embeddings_ref_poses if isinstance(embeddings_ref_poses, dict) else {},
            },
            timeout=to,
        )
    except Exception as exc:
        return {"ok": False, "autorizado": False, "motivo": f"Erro no scanner facial ao vivo: {exc}"}


def worker_status_resumo() -> str:
    """Retorna estado atual do worker 3.12 sem subir o processo (0 MB RAM)."""
    if not worker_disponivel():
        return "indisponível"
    proc = worker_client._proc
    return "ativo" if (proc is not None and proc.poll() is None) else "descarregado"


def fechar_worker():
    worker_client.fechar()

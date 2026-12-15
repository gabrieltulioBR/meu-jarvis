"""Modo Skydive Ao Vivo do J.A.R.V.I.S. (inspirado no OpenAI Skydive para macOS — adaptado para Windows 11 / 8 GB RAM).

Mantém um buffer circular ultraleve em RAM (máx. 2 frames JPEG ~60 KB, 0 arquivos em disco) enquanto ativado:
- Captura 1 frame a cada ~0.9s enxergando através do HUD (WDA_EXCLUDEFROMCAPTURE).
- Calcula diff rápido (32x18) para só reencodar quando a tela mudar de verdade (~0.2% CPU em tela parada).
- Entrega o último frame quente em 0 ms para o Cerebro + histórico recente de transições de janela.
- Ao desligar ou pressionar 2x Esc, zera instantaneamente os buffers da RAM (0 MB em repouso).
"""
import base64
from collections import deque
from datetime import datetime
import gc
import io
import threading
import time

import numpy as np
from PIL import Image


class SkydiveLiveSession:
    """Sessão sob demanda de visão ao vivo da tela com diff de pixels e zero armazenamento em disco."""

    def __init__(self, intervalo_s: float = 0.9, limiar_diff: float = 3.5, max_largura: int = 1024):
        self._intervalo_s = max(0.4, min(3.0, float(intervalo_s)))
        self._limiar_diff = max(1.0, float(limiar_diff))
        self._max_largura = max(640, min(1440, int(max_largura)))
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._ativo = False

        # Estado quente em memória (nunca salvo em disco)
        self._frame_b64 = ""
        self._frame_anterior_b64 = ""
        self._thumb_anterior = None
        self._janela = ""
        self._processo = ""
        self._retangulo = None
        self._ultimo_ts = 0.0
        self._frames_capturados = 0
        self._frames_atualizados = 0
        self._historico = deque(maxlen=6)
        self._on_status = None

    @property
    def ativo(self) -> bool:
        return bool(self._ativo)

    @staticmethod
    def _calcular_thumb(img: Image.Image) -> np.ndarray:
        return np.asarray(img.convert("L").resize((32, 18), Image.Resampling.BILINEAR), dtype=np.float32)

    @staticmethod
    def _codificar_jpeg_b64(img: Image.Image, max_largura: int = 1024, qualidade: int = 68) -> str:
        alvo = img.convert("RGB")
        if alvo.width > max_largura:
            escala = max_largura / float(alvo.width)
            alvo = alvo.resize((max_largura, max(1, int(alvo.height * escala))), Image.Resampling.BILINEAR)
        buf = io.BytesIO()
        alvo.save(buf, format="JPEG", quality=qualidade, optimize=True)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def processar_frame(self, img: Image.Image, janela: str = "", processo: str = "", retangulo=None, forcar: bool = False) -> bool:
        """Processa um frame capturado; só reencoda JPEG se houver mudança real de pixels ou troca de janela."""
        agora = time.monotonic()
        thumb = self._calcular_thumb(img)
        mudou_janela = bool(janela) and janela != self._janela

        diff_val = 999.0
        if self._thumb_anterior is not None:
            diff_val = float(np.mean(np.abs(thumb - self._thumb_anterior)))

        precisa_atualizar = (
            forcar
            or not self._frame_b64
            or mudou_janela
            or diff_val >= self._limiar_diff
            or (agora - self._ultimo_ts) >= 6.0
        )

        with self._lock:
            self._frames_capturados += 1
            if not precisa_atualizar:
                return False
            novo_b64 = self._codificar_jpeg_b64(img, max_largura=self._max_largura)
            self._frame_anterior_b64 = self._frame_b64
            self._frame_b64 = novo_b64
            self._thumb_anterior = thumb
            if janela:
                self._janela = str(janela)[:160]
            if processo:
                self._processo = str(processo)[:80]
            if retangulo is not None:
                self._retangulo = list(retangulo)
            self._ultimo_ts = agora
            self._frames_atualizados += 1
            if mudou_janela or not self._historico:
                hora = datetime.now().strftime("%H:%M:%S")
                self._historico.append(f"[{hora}] {self._janela or 'Desktop'} ({self._processo or 'Windows'})")
        return True

    def _capturar_uma_vez(self, forcar: bool = False):
        from core.tools.vision_uia import _capturar_imagem, obter_janela_real_usuario

        info = obter_janela_real_usuario() or {}
        img = _capturar_imagem()
        atualizou = self.processar_frame(
            img,
            janela=str(info.get("titulo") or "Desktop"),
            processo=str(info.get("processo") or ""),
            retangulo=info.get("retangulo"),
            forcar=forcar,
        )
        if atualizou and self._on_status:
            try:
                self._on_status(self.obter_status_leve())
            except Exception:
                pass

    def _loop(self):
        primeiro = True
        while not self._stop.is_set():
            t0 = time.perf_counter()
            try:
                self._capturar_uma_vez(forcar=primeiro)
                primeiro = False
            except Exception:
                pass
            dt = time.perf_counter() - t0
            espera = max(0.15, self._intervalo_s - dt)
            self._stop.wait(espera)

    def iniciar(self, on_status=None) -> dict:
        """Liga a captura ao vivo da tela em background leve (sem salvar nada em disco)."""
        with self._lock:
            if self._ativo:
                return {"ok": True, "ativo": True, "mensagem": "Modo Skydive Ao Vivo já está ativo."}
            self._on_status = on_status
            self._stop.clear()
            self._ativo = True
            self._thread = threading.Thread(target=self._loop, daemon=True, name="jarvis-skydive-live")
            self._thread.start()
        return {
            "ok": True,
            "ativo": True,
            "mensagem": "Modo Skydive Ao Vivo LIGADO — já estou vendo sua tela em tempo real. Fale ou digite para me guiar (2× Esc para parar).",
        }

    def parar(self) -> dict:
        """Para imediatamente a captura e zera todos os frames da RAM (0 MB em repouso)."""
        self._stop.set()
        t = self._thread
        self._thread = None
        if t is not None and t.is_alive() and t is not threading.current_thread():
            try:
                t.join(timeout=1.5)
            except Exception:
                pass
        with self._lock:
            self._ativo = False
            self._frame_b64 = ""
            self._frame_anterior_b64 = ""
            self._thumb_anterior = None
            self._historico.clear()
            self._on_status = None
        gc.collect()
        return {"ok": True, "ativo": False, "mensagem": "Modo Skydive Ao Vivo DESLIGADO (buffer de tela zerado da memória)."}

    def obter_status_leve(self) -> dict:
        with self._lock:
            return {
                "ativo": self._ativo,
                "janela": self._janela,
                "processo": self._processo,
                "frames_atualizados": self._frames_atualizados,
            }

    def obter_contexto_vivo(self) -> dict:
        """Retorna o frame quente atual em 0 ms para injeção direta no turno multimodal do Cerebro."""
        with self._lock:
            if not self._ativo:
                return {"ativo": False}
            idade = (time.monotonic() - self._ultimo_ts) if self._ultimo_ts else 999.0
            return {
                "ativo": True,
                "frame_b64": self._frame_b64,
                "janela": self._janela or "Desktop",
                "processo": self._processo or "",
                "retangulo": list(self._retangulo) if self._retangulo else None,
                "historico_tela": list(self._historico),
                "idade_s": round(idade, 2),
            }

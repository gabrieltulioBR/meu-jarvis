"""Detecao de wake por dupla palma (clap) via microfone para o meu-jarvis.

Sem modelos de IA: analisa apenas o envelope de amplitude (RMS) do microfone
com ``sounddevice`` + ``numpy``. Uma palma e um transiente curto e forte; dois
transientes entre 120 e 600 ms disparam o callback. Fala (som contido por mais
de ~250 ms) e cliques isolados de teclado sao rejeitados por heuristica de
duracao e amplitude relativa ao piso de ruido.

Port do ``DoubleClapDetector`` do OpenJarvis, adaptado para disparar captura de
voz maos-livres no meu-jarvis (sem Enter).
"""

from __future__ import annotations

import statistics
import time
from typing import Callable, Optional

import numpy as np

try:
    import sounddevice as sd
except ImportError:  # pragma: no cover - dependencia opcional de voz
    sd = None  # type: ignore[assignment, misc]

SAMPLE_RATE = 16000
CHUNK = 1024  # ~64 ms de audio por bloco
CALIBRATE_CHUNKS = 16  # ~1 s para medir o piso de ruido

CLAP_MIN_INTERVAL_MS = 120  # abaixo disso, e eco/duplo toque do mesmo evento
CLAP_MAX_INTERVAL_MS = 600  # acima disso, nao e dupla palma
CLAP_MAX_DURATION_MS = 250  # som contido por mais e fala/ruido contido, nao palma
NOISE_MULTIPLIER = 4.0  # limiar = piso * multiplicador
ABSOLUTE_MIN_RMS = 600.0  # piso absoluto em PCM 16 bits (0-32767)
END_RMS_FACTOR = 0.35  # fim do transiente quando rms cai para 35% do limiar

BEEP_FREQ_HZ = 1200  # beep de confirmacao de dupla palma
BEEP_DUR_MS = 120


def _rms(data: bytes) -> float:
    """RMS de amostras PCM 16-bit mono."""
    n = len(data) // 2
    if n == 0:
        return 0.0
    shorts = np.frombuffer(data[: n * 2], dtype="<i2").astype(np.float64)
    return float(np.sqrt(float(np.mean(shorts * shorts))))


def _beep_confirmacao() -> None:
    """Toca um beep curto confirmando a dupla palma (Windows, sem dependencia externa)."""
    try:
        import winsound

        winsound.Beep(BEEP_FREQ_HZ, BEEP_DUR_MS)
    except Exception:
        pass


class DoubleClapDetector:
    """Detecta duplas palmas em blocos de PCM 16-bit mono."""

    def __init__(
        self,
        *,
        sample_rate: int = SAMPLE_RATE,
        chunk: int = CHUNK,
        callback: Optional[Callable[[], None]] = None,
        clap_min_interval_ms: int = CLAP_MIN_INTERVAL_MS,
        clap_max_interval_ms: int = CLAP_MAX_INTERVAL_MS,
        clap_max_duration_ms: int = CLAP_MAX_DURATION_MS,
        noise_multiplier: float = NOISE_MULTIPLIER,
        absolute_min_rms: float = ABSOLUTE_MIN_RMS,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self._sample_rate = sample_rate
        self._chunk = chunk
        self._callback = callback
        self._clap_min_interval_ms = clap_min_interval_ms
        self._clap_max_interval_ms = clap_max_interval_ms
        self._clap_max_duration_ms = clap_max_duration_ms
        self._noise_multiplier = noise_multiplier
        self._absolute_min_rms = absolute_min_rms
        self._now = now

        self._calibration_rms: list[float] = []
        self._calibrated = False
        self._threshold: float = absolute_min_rms
        self._in_burst = False
        self._burst_start = 0.0
        self._burst_peak = 0.0
        self._last_clap_time: Optional[float] = None

    @property
    def threshold(self) -> float:
        return self._threshold

    @property
    def calibrated(self) -> bool:
        return self._calibrated

    def _calibrate(self, rms: float) -> None:
        self._calibration_rms.append(rms)
        if len(self._calibration_rms) >= CALIBRATE_CHUNKS:
            floor = statistics.median(self._calibration_rms)
            self._threshold = max(
                floor * self._noise_multiplier, self._absolute_min_rms
            )
            self._calibrated = True

    def process_chunk(self, data: bytes) -> Optional[str]:
        """Processa um bloco de PCM 16-bit mono.

        Retorna ``"double-clap"`` quando uma dupla palma e confirmada,
        ``"clap"`` para uma palma isolada e ``None`` caso contrario.
        """
        rms = _rms(data)
        now = self._now()

        if not self._calibrated:
            self._calibrate(rms)
            return None

        # Um transiente ja expirado sem companheiro nao inicia um novo par.
        if (
            self._last_clap_time is not None
            and (now - self._last_clap_time) * 1000 > self._clap_max_interval_ms
        ):
            self._last_clap_time = None

        end_threshold = max(
            self._threshold * END_RMS_FACTOR, self._absolute_min_rms * 0.5
        )
        event: Optional[str] = None

        if rms > self._threshold and not self._in_burst:
            self._in_burst = True
            self._burst_start = now
            self._burst_peak = rms
        elif self._in_burst:
            self._burst_peak = max(self._burst_peak, rms)
            if rms < end_threshold:
                duration_ms = (now - self._burst_start) * 1000
                self._in_burst = False
                if (
                    duration_ms <= self._clap_max_duration_ms
                    and self._burst_peak > self._threshold
                ):
                    # Candidato a palma: transiente curto e forte.
                    if self._last_clap_time is not None:
                        interval_ms = (now - self._last_clap_time) * 1000
                        if (
                            self._clap_min_interval_ms
                            <= interval_ms
                            <= self._clap_max_interval_ms
                        ):
                            event = "double-clap"
                            self._last_clap_time = None
                            if self._callback is not None:
                                self._callback()
                        else:
                            self._last_clap_time = now
                    else:
                        self._last_clap_time = now
                        event = "clap"
        return event

    def stream(
        self,
        device: Optional[int] = None,
        on_event: Optional[Callable[[str], None]] = None,
        stop_after_event: bool = False,
        deve_parar: Optional[Callable[[], bool]] = None,
    ) -> None:
        """Lê o microfone em bloco e processa até ser interrompido (Ctrl+C).

        Quando ``on_event`` é informado, é chamado com ``"clap"`` ou
        ``"double-clap"`` sempre que um evento e confirmado; se
        ``stop_after_event`` for verdadeiro, o stream encerra logo após o
        primeiro evento (útil para passar o microfone a outro componente,
        como a gravacao de voz, sem abrir dois streams ao mesmo tempo).

        ``deve_parar`` (opcional) é consultado a cada bloco (~64 ms); quando
        retorna True o stream fecha o microfone e retorna imediatamente. Sem
        ele o laço só termina por evento (stop_after_event) ou Ctrl+C.
        """
        parar = deve_parar or (lambda: False)
        if sd is None:
            raise RuntimeError("sounddevice nao instalado (pip install sounddevice)")
        print(
            f"Calibrando piso de ruido ({CALIBRATE_CHUNKS} blocos ~ "
            f"{CALIBRATE_CHUNKS * self._chunk / self._sample_rate:.0f}s)..."
        )
        with sd.InputStream(
            samplerate=self._sample_rate,
            channels=1,
            dtype="int16",
            blocksize=self._chunk,
            device=device,
        ) as stream:
            while not self._calibrated:
                if parar():
                    return
                raw, _ = stream.read(self._chunk)
                self.process_chunk(bytes(raw))
            print(
                f"Pronto. Limiar de palma: {self._threshold:.0f} RMS. "
                "Aguarde duplas palmas (Ctrl+C para sair)."
            )
            last_status = self._now()
            while not parar():
                raw, _ = stream.read(self._chunk)
                event = self.process_chunk(bytes(raw))
                if event == "double-clap":
                    print(f"\n[{self._now():.1f}s] >> DUPLA PALMA DETECTADA <<")
                    if on_event is not None:
                        on_event(event)
                        if stop_after_event:
                            return
                elif event == "clap":
                    print(f"[{self._now():.1f}s] palma")
                if self._now() - last_status >= 1.0:
                    last_status = self._now()
                    print(".", end="", flush=True)


def run_uma_vez(
    callback: Callable[[], None],
    *,
    device: Optional[int] = None,
    timeout_s: float = 30.0,
    beep: bool = True,
) -> bool:
    """Escuta o microfone ate detectar uma dupla palma e entao dispara o callback.

    Toca um beep curto de confirmacao antes de abrir o microfone maos-livres
    (via ``callback``, que no meu-jarvis liga a captura de voz direta).
    Retorna True se uma dupla palma foi detectada; False se o tempo expirou ou
    houve erro de microfone.
    """
    if sd is None:
        return False

    detectado = {"ok": False}

    def _ao_detectar() -> None:
        detectado["ok"] = True
        if beep:
            _beep_confirmacao()
        try:
            callback()
        except Exception:
            pass

    detector = DoubleClapDetector()
    limite = time.monotonic() + max(1.0, float(timeout_s))
    try:
        detector.stream(
            device=device,
            on_event=lambda ev: _ao_detectar()
            if ev == "double-clap"
            else None,
            stop_after_event=True,
            deve_parar=lambda: time.monotonic() >= limite,
        )
    except Exception:
        return detectado["ok"]
    return detectado["ok"]


def run_cli() -> None:
    """Linha de comando de teste ao vivo do detector de dupla palma."""
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        prog="python -m core.wake_double_clap",
        description="Teste ao vivo do wake por dupla palma (microfone).",
    )
    parser.add_argument(
        "--list-devices",
        action="store_true",
        help="Lista dispositivos de audio e sai.",
    )
    parser.add_argument(
        "--device",
        type=int,
        default=None,
        help="Indice do dispositivo de microfone (sounddevice).",
    )
    args = parser.parse_args(sys.argv[1:])

    if sd is None:
        print("sounddevice nao instalado. Rode: pip install sounddevice numpy")
        raise SystemExit(1)

    if args.list_devices:
        print(sd.query_devices())
        return

    detector = DoubleClapDetector()
    try:
        detector.stream(device=args.device)
    except KeyboardInterrupt:
        print("\nEncerrado pelo usuario.")


if __name__ == "__main__":
    run_cli()

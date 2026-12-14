"""Monitor leve e em cache de conectividade (Online vs Offline) usando stdlib socket."""
import socket
import threading
import time

_ALVOS_REDE = (("1.1.1.1", 443), ("8.8.8.8", 53))


def _sondar_internet(timeout=1.2) -> bool:
    for host, porta in _ALVOS_REDE:
        try:
            with socket.create_connection((host, porta), timeout=timeout):
                return True
        except OSError:
            continue
    return False


class MonitorConectividade:
    """Mantém status 'online'/'offline' em cache (~15s) com atualização imediata em falhas de rede."""

    def __init__(self, intervalo=15.0):
        self._intervalo = float(intervalo)
        self._lock = threading.Lock()
        self._online = None
        self._ultima_checagem = 0.0
        self._stop = threading.Event()
        self._thread = None
        self._callbacks = []

    def registrar_callback(self, cb):
        if callable(cb):
            with self._lock:
                self._callbacks.append(cb)

    def _notificar(self, novo_estado):
        with self._lock:
            cbs = list(self._callbacks)
        rotulo = "online" if novo_estado else "offline"
        for cb in cbs:
            try:
                cb(rotulo)
            except Exception:
                pass

    def esta_online(self, forcar=False) -> bool:
        agora = time.monotonic()
        with self._lock:
            if not forcar and self._online is not None and (agora - self._ultima_checagem) < self._intervalo:
                return self._online
        resultado = _sondar_internet()
        mudou = False
        with self._lock:
            mudou = self._online is not None and self._online != resultado
            self._online = resultado
            self._ultima_checagem = time.monotonic()
        if mudou:
            self._notificar(resultado)
        return resultado

    def status(self, forcar=False) -> str:
        return "online" if self.esta_online(forcar=forcar) else "offline"

    def reportar_falha_rede(self):
        mudou = False
        with self._lock:
            mudou = self._online is not False
            self._online = False
            self._ultima_checagem = time.monotonic()
        if mudou:
            self._notificar(False)

    def reportar_sucesso_rede(self):
        mudou = False
        with self._lock:
            mudou = self._online is not True
            self._online = True
            self._ultima_checagem = time.monotonic()
        if mudou:
            self._notificar(True)

    def iniciar(self, on_mudanca=None):
        if on_mudanca:
            self.registrar_callback(on_mudanca)
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()

        def _loop():
            while not self._stop.is_set():
                self.esta_online(forcar=True)
                self._stop.wait(self._intervalo)

        self._thread = threading.Thread(target=_loop, name="JarvisConnectivity", daemon=True)
        self._thread.start()

    def parar(self):
        self._stop.set()


monitor = MonitorConectividade()


def esta_online(forcar=False) -> bool:
    return monitor.esta_online(forcar=forcar)


def status_rede(forcar=False) -> str:
    return monitor.status(forcar=forcar)


def reportar_falha_rede():
    monitor.reportar_falha_rede()


def reportar_sucesso_rede():
    monitor.reportar_sucesso_rede()


def iniciar_monitor(on_mudanca=None):
    monitor.iniciar(on_mudanca=on_mudanca)


def parar_monitor():
    monitor.parar()

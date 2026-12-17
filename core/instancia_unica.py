"""Lock de instância única do J.A.R.V.I.S. (socket local exclusivo + IPC mínimo).

Uma porta TCP em 127.0.0.1 funciona ao mesmo tempo como mutex (bind exclusivo:
só um processo consegue) e como canal para a segunda instância pedir à primeira
que traga a barra flutuante para frente. O lock some sozinho se o processo morrer
(o SO libera a porta), então nunca sobra "lock fantasma" após crash.

Sem dependências externas; nunca escuta fora do loopback.
"""

from __future__ import annotations

import os
import socket
import threading
from typing import Callable, Optional

HOST = "127.0.0.1"
PORTA_PADRAO = int(os.environ.get("JARVIS_LOCK_PORT", "47831") or 47831)
_CMD_MOSTRAR = b"JARVIS-SHOW\n"
_CMD_PING = b"JARVIS-PING\n"
_RESP_OK = b"OK\n"


class InstanciaUnica:
    """Mantém o socket de lock aberto enquanto o app vive."""

    def __init__(self, porta: int = PORTA_PADRAO):
        self.porta = int(porta)
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._parar = threading.Event()
        self.ao_pedir_mostrar: Optional[Callable[[], None]] = None

    def adquirir(self) -> bool:
        """Tenta virar a instância principal. False = já existe outra rodando."""
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        excl = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        try:
            if excl is not None:  # Windows: impede outro processo de "dividir" a porta
                s.setsockopt(socket.SOL_SOCKET, excl, 1)
            s.bind((HOST, self.porta))
            s.listen(4)
        except OSError:
            s.close()
            return False
        self._sock = s
        return True

    def escutar(self, ao_pedir_mostrar: Callable[[], None]) -> None:
        """Atende pedidos 'mostrar' de instâncias novas em thread daemon."""
        self.ao_pedir_mostrar = ao_pedir_mostrar
        if self._sock is None or self._thread is not None:
            return
        self._sock.settimeout(1.0)
        self._thread = threading.Thread(target=self._loop, name="jarvis-instancia-unica", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._parar.is_set() and self._sock is not None:
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                try:
                    conn.settimeout(2.0)
                    dados = conn.recv(64)
                    if dados.startswith(_CMD_MOSTRAR.strip()) and self.ao_pedir_mostrar:
                        try:
                            self.ao_pedir_mostrar()
                        except Exception:
                            pass
                    if dados.startswith((_CMD_MOSTRAR.strip(), _CMD_PING.strip())):
                        conn.sendall(_RESP_OK)
                except OSError:
                    pass

    def liberar(self) -> None:
        self._parar.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None


def pedir_para_mostrar(porta: int = PORTA_PADRAO, timeout: float = 2.0) -> bool:
    """Chamado pela instância duplicada: pede à principal que mostre a barra. True se respondeu."""
    try:
        with socket.create_connection((HOST, int(porta)), timeout=timeout) as c:
            c.sendall(_CMD_MOSTRAR)
            return c.recv(8).startswith(b"OK")
    except OSError:
        return False


def instancia_ativa(porta: int = PORTA_PADRAO, timeout: float = 1.0) -> bool:
    """True se já existe um J.A.R.V.I.S. respondendo no lock."""
    try:
        with socket.create_connection((HOST, int(porta)), timeout=timeout) as c:
            c.sendall(_CMD_PING)
            return c.recv(8).startswith(b"OK")
    except OSError:
        return False

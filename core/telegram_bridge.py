"""Ponte Remota via Bot do Telegram (100% lazy, 0 dependências extras, 0 MB RAM quando TELEGRAM_BOT_TOKEN estiver vazio).

Permite comandar o J.A.R.V.I.S. pelo Telegram de qualquer lugar (/status, /print, /wifi ou texto livre),
restringindo acesso estritamente aos IDs autorizados em TELEGRAM_ALLOWED_CHAT_IDS.
"""
import json
import os
import threading
import time
import urllib.parse
import urllib.request


def telegram_configurado() -> bool:
    return bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip() and os.getenv("TELEGRAM_ALLOWED_CHAT_IDS", "").strip())


def _ids_autorizados() -> set[str]:
    bruto = os.getenv("TELEGRAM_ALLOWED_CHAT_IDS", "").strip()
    return {p.strip() for p in bruto.split(",") if p.strip()}


class TelegramBridge:
    """Cliente long-polling ultraleve usando apenas urllib da stdlib."""

    def __init__(self, executar_comando_cb, token=None, allowed_ids=None):
        self._executar = executar_comando_cb
        self._token = (token if token is not None else os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
        self._allowed = set(str(x) for x in allowed_ids) if allowed_ids is not None else _ids_autorizados()
        self._stop = threading.Event()
        self._thread = None
        self._offset = 0

    @property
    def ativo(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _api(self, metodo: str, payload: dict | None = None, timeout: int = 25) -> dict:
        url = f"https://api.telegram.org/bot{self._token}/{metodo}"
        data = json.dumps(payload or {}).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"} if data else {},
            method="POST" if data else "GET",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))

    def enviar_texto(self, chat_id: str, texto: str):
        try:
            self._api("sendMessage", {"chat_id": str(chat_id), "text": str(texto or "")[:3900]}, timeout=10)
        except Exception:
            pass

    def processar_update(self, upd: dict) -> dict:
        msg = upd.get("message") or {}
        chat_id = str((msg.get("chat") or {}).get("id") or "")
        texto = str(msg.get("text") or "").strip()
        if not chat_id or not texto:
            return {"ok": False, "ignorado": True}
        if self._allowed and chat_id not in self._allowed:
            return {"ok": False, "motivo": "chat_nao_autorizado"}

        low = texto.lower()
        if low in ("/status", "status"):
            cmd = "status do pc"
        elif low in ("/wifi", "wifi"):
            cmd = "escanear rede wifi"
        elif low in ("/print", "print"):
            cmd = "tirar print da tela"
        else:
            cmd = texto

        try:
            resp = str(self._executar(cmd) or "Feito.")
        except Exception as exc:
            resp = f"Erro ao processar comando: {type(exc).__name__}"
        self.enviar_texto(chat_id, f"J.A.R.V.I.S.: {resp}")
        return {"ok": True, "chat_id": chat_id, "resposta": resp}

    def _loop(self):
        while not self._stop.is_set():
            try:
                qs = urllib.parse.urlencode({"timeout": 20, "offset": self._offset})
                url = f"https://api.telegram.org/bot{self._token}/getUpdates?{qs}"
                with urllib.request.urlopen(url, timeout=26) as r:
                    dados = json.loads(r.read().decode("utf-8", errors="ignore"))
                for upd in dados.get("result") or []:
                    uid = int(upd.get("update_id") or 0)
                    if uid >= self._offset:
                        self._offset = uid + 1
                    self.processar_update(upd)
            except Exception:
                self._stop.wait(4.0)

    def iniciar(self) -> bool:
        if not self._token or not self._allowed or self.ativo:
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="jarvis-telegram")
        self._thread.start()
        return True

    def parar(self):
        self._stop.set()
        self._thread = None

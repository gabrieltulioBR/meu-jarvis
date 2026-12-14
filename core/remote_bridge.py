"""Ponte HTTP leve (stdlib) para acesso remoto/Tailscale e print remoto (0 MB RAM quando desativada)."""
import base64
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import threading
import urllib.parse

import psutil

from core.tools.vision_uia import (
    _capturar_imagem,
    inspecionar_janela_ativa,
    resumo_ambiente_leve,
)

ROOT = Path(__file__).resolve().parents[1]
PREFS_PATH = ROOT / "preferencias.json"


def acesso_remoto_ativo(prefs_path=None) -> bool:
    caminho = Path(prefs_path) if prefs_path else PREFS_PATH
    try:
        dados = json.loads(caminho.read_text("utf-8"))
        return bool(dados.get("acesso_remoto", False))
    except (OSError, ValueError, AttributeError):
        return False


def validar_token_bearer(auth_header, token_esperado) -> bool:
    if not token_esperado or not auth_header:
        return False
    prefixo = "Bearer "
    if not str(auth_header).startswith(prefixo):
        return False
    recebido = str(auth_header)[len(prefixo):].strip()
    return hmac.compare_digest(recebido, str(token_esperado).strip())


class RemoteBridgeServer:
    """Servidor HTTP protegido por Bearer Token (JARVIS_REMOTE_TOKEN) para LAN/Tailscale."""

    def __init__(self, executar_comando_cb=None, obter_estado_cb=None, host=None, port=None, token=None):
        self._executar_comando = executar_comando_cb
        self._obter_estado = obter_estado_cb or (lambda: "idle")
        self.host = host or os.getenv("JARVIS_REMOTE_HOST", "0.0.0.0")
        self.port = int(port if port is not None else os.getenv("JARVIS_REMOTE_PORT", "8765"))
        self._token_override = token
        self._server = None
        self._thread = None

    @property
    def token(self):
        return self._token_override if self._token_override is not None else os.getenv("JARVIS_REMOTE_TOKEN", "")

    @property
    def ativo(self):
        return self._server is not None

    def _criar_handler(self):
        bridge = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def _enviar_json(self, status, payload):
                corpo = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def _enviar_bytes(self, status, content_type, data):
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _autorizar(self):
                tok = bridge.token
                if not tok:
                    self._enviar_json(503, {"ok": False, "erro": "JARVIS_REMOTE_TOKEN não configurado no .env."})
                    return False
                if not validar_token_bearer(self.headers.get("Authorization", ""), tok):
                    self._enviar_json(401, {"ok": False, "erro": "Token Bearer inválido ou ausente."})
                    return False
                return True

            def do_GET(self):
                if not self._autorizar():
                    return
                parsed = urllib.parse.urlparse(self.path)
                qs = urllib.parse.parse_qs(parsed.query)

                if parsed.path == "/status":
                    amb = resumo_ambiente_leve()
                    self._enviar_json(
                        200,
                        {
                            "ok": True,
                            "cpu": round(psutil.cpu_percent(interval=None)),
                            "ram": round(psutil.virtual_memory().percent),
                            "janela_ativa": amb.get("janela", ""),
                            "processo": amb.get("processo", ""),
                            "estado": bridge._obter_estado(),
                        },
                    )
                    return

                if parsed.path == "/screenshot":
                    som = (qs.get("som", ["false"])[0]).lower() in ("1", "true", "sim", "yes")
                    fmt = (qs.get("format", ["jpeg"])[0]).lower()
                    if som:
                        insp = inspecionar_janela_ativa(incluir_screenshot=True, set_of_mark=True)
                        self._enviar_json(
                            200,
                            {
                                "ok": True,
                                "janela": insp.get("janela", ""),
                                "processo": insp.get("processo", ""),
                                "formato": "jpeg",
                                "screenshot_b64": insp.get("screenshot_b64", ""),
                                "elementos": insp.get("mapa_som", {}),
                                "total_elementos": insp.get("total_elementos", 0),
                            },
                        )
                        return

                    img = _capturar_imagem()
                    buf = io.BytesIO()
                    if fmt == "png":
                        img.save(buf, format="PNG")
                        self._enviar_bytes(200, "image/png", buf.getvalue())
                    else:
                        img.convert("RGB").save(buf, format="JPEG", quality=78, optimize=True)
                        self._enviar_bytes(200, "image/jpeg", buf.getvalue())
                    return

                self._enviar_json(404, {"ok": False, "erro": "Endpoint não encontrado."})

            def do_POST(self):
                if not self._autorizar():
                    return
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path != "/comando":
                    self._enviar_json(404, {"ok": False, "erro": "Endpoint não encontrado."})
                    return
                try:
                    tam = int(self.headers.get("Content-Length", "0") or 0)
                    bruto = self.rfile.read(min(tam, 32768))
                    dados = json.loads(bruto.decode("utf-8") or "{}")
                except Exception:
                    self._enviar_json(400, {"ok": False, "erro": "JSON inválido."})
                    return

                comando = str(dados.get("comando") or "").strip()
                if not comando:
                    self._enviar_json(400, {"ok": False, "erro": "Campo 'comando' é obrigatório."})
                    return
                if not bridge._executar_comando:
                    self._enviar_json(503, {"ok": False, "erro": "Executor indisponível."})
                    return

                try:
                    resposta, origem = bridge._executar_comando(comando)
                    amb = resumo_ambiente_leve()
                    self._enviar_json(
                        200,
                        {
                            "ok": True,
                            "resposta": resposta,
                            "origem": origem,
                            "janela_ativa": amb.get("janela", ""),
                        },
                    )
                except Exception as exc:
                    self._enviar_json(500, {"ok": False, "erro": f"Falha ao executar comando: {exc}"})

        return _Handler

    def iniciar(self):
        if self._server is not None:
            return self.port
        self._server = ThreadingHTTPServer((self.host, self.port), self._criar_handler())
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(
            target=self._server.serve_forever, name="JarvisRemoteBridge", daemon=True
        )
        self._thread.start()
        return self.port

    def parar(self):
        srv = self._server
        self._server = None
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass

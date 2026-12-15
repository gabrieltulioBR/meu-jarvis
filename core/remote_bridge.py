"""Ponte HTTP leve (stdlib) + Painel Web responsivo para acesso remoto via LAN/Tailscale (0 MB RAM desligada)."""
import ctypes
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import secrets
import socket
import threading
import urllib.parse

import psutil

from core.tools.desktop import controlar_mouse, digitar_texto, pressionar_atalho
from core.tools.vision_uia import (
    _capturar_imagem,
    inspecionar_janela_ativa,
    resumo_ambiente_leve,
)

ROOT = Path(__file__).resolve().parents[1]
PREFS_PATH = ROOT / "preferencias.json"
ENV_PATH = ROOT / ".env"


def descobrir_enderecos_remotos(porta=8765) -> dict:
    """Detecta IPs LAN e Tailscale (100.64.0.0/10) locais instantaneamente sem tráfego externo."""
    p = int(porta or 8765)
    lan_ip = ""
    ts_ip = ""
    try:
        for _iface, addrs in psutil.net_if_addrs().items():
            for a in addrs:
                if a.family != socket.AF_INET:
                    continue
                ip = str(a.address or "").strip()
                if not ip or ip.startswith(("127.", "169.254.")):
                    continue
                octetos = ip.split(".")
                if len(octetos) == 4 and octetos[0] == "100" and 64 <= int(octetos[1]) <= 127:
                    if not ts_ip:
                        ts_ip = ip
                elif not lan_ip:
                    lan_ip = ip
    except Exception:
        pass
    return {
        "porta": p,
        "local": f"http://127.0.0.1:{p}/painel",
        "lan": f"http://{lan_ip}:{p}/painel" if lan_ip else "",
        "tailscale": f"http://{ts_ip}:{p}/painel" if ts_ip else "",
    }


def garantir_ou_rotacionar_token_remoto(rotacionar=False, env_path=None) -> dict:
    """Garante ou rotaciona JARVIS_REMOTE_TOKEN no .env sem expor em logs."""
    arq_env = Path(env_path) if env_path else ENV_PATH
    atual = os.getenv("JARVIS_REMOTE_TOKEN", "").strip()
    if atual and not rotacionar:
        return {"ok": True, "configurado": True, "mascara": atual[:4] + "••••" + atual[-4:], "token": atual}
    novo = "jrv_" + secrets.token_urlsafe(20)
    os.environ["JARVIS_REMOTE_TOKEN"] = novo
    try:
        linhas = arq_env.read_text("utf-8", errors="ignore").splitlines() if arq_env.is_file() else []
        achou = False
        for idx, l in enumerate(linhas):
            if l.strip().startswith("JARVIS_REMOTE_TOKEN="):
                linhas[idx] = f"JARVIS_REMOTE_TOKEN={novo}"
                achou = True
                break
        if not achou:
            linhas.append(f"JARVIS_REMOTE_TOKEN={novo}")
        arq_env.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    except OSError:
        return {"ok": False, "configurado": False, "mensagem": "Não foi possível gravar token no .env."}
    return {
        "ok": True,
        "configurado": True,
        "mascara": novo[:4] + "••••" + novo[-4:],
        "token": novo,
        "mensagem": "Novo token Bearer gerado e salvo no .env.",
    }

PAINEL_HTML = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0" />
<title>J.A.R.V.I.S. • Controle Remoto</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}
  body{background:#070b14;color:#f4f8ff;padding:12px;max-width:960px;margin:0 auto;display:flex;flex-direction:column;gap:10px}
  .card{background:rgba(15,23,42,.88);border:1px solid rgba(99,140,255,.28);border-radius:14px;padding:10px 12px}
  .row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  .title{font-weight:700;letter-spacing:.12em;color:#22d3ee;font-size:13px}
  .badge{font-size:11px;padding:3px 8px;border-radius:999px;background:rgba(34,211,238,.15);color:#bae6fd}
  input,button{border-radius:10px;border:1px solid rgba(255,255,255,.16);background:#0f172a;color:#f4f8ff;padding:8px 10px;font-size:13px}
  input{flex:1;min-width:140px}
  button{cursor:pointer;background:linear-gradient(135deg,#2563eb,#7c3aed);border:none;font-weight:600}
  button.sec{background:rgba(255,255,255,.09);border:1px solid rgba(255,255,255,.15)}
  #screenWrap{position:relative;overflow:hidden;border-radius:12px;border:1px solid rgba(34,211,238,.35);background:#020617;min-height:180px;display:grid;place-items:center}
  #screen{width:100%;height:auto;display:block;cursor:crosshair;touch-action:manipulation}
  #log{max-height:170px;overflow:auto;font-size:12px;line-height:1.45;color:#cbd5e1;white-space:pre-wrap}
</style>
</head>
<body>
  <div class="card row" style="justify-content:space-between">
    <span class="title">J.A.R.V.I.S. • REMOTO</span>
    <span id="meta" class="badge">Aguardando token…</span>
  </div>
  <div class="card row">
    <input id="tok" type="password" placeholder="JARVIS_REMOTE_TOKEN (Bearer)" />
    <button onclick="salvarTok()">Conectar</button>
    <button class="sec" onclick="atualizarTela()">Atualizar tela</button>
    <label style="font-size:12px"><input id="chkSom" type="checkbox" style="min-width:auto" /> SoM [1..N]</label>
    <label style="font-size:12px"><input id="chkAuto" type="checkbox" style="min-width:auto" /> Auto (3s)</label>
  </div>
  <div id="screenWrap">
    <img id="screen" alt="Tela do PC (toque para clicar)" onclick="clicarTela(event)" />
  </div>
  <div class="card row">
    <input id="txtKey" placeholder="Digitar texto no PC (Enter envia)..." onkeydown="if(event.key==='Enter')enviarTexto(true)" />
    <button onclick="enviarTexto(false)">Colar</button>
    <button class="sec" onclick="atalho(['enter'])">Enter</button>
    <button class="sec" onclick="atalho(['alt','tab'])">Alt+Tab</button>
    <button class="sec" onclick="rolar(-320)">Rolar ↓</button>
  </div>
  <div class="card row">
    <input id="cmd" placeholder="Comando para o J.A.R.V.I.S. executar no PC..." onkeydown="if(event.key==='Enter')enviarCmd()" />
    <button onclick="enviarCmd()">Enviar</button>
  </div>
  <div class="card row">
    <button class="sec" onclick="energia('bloquear')">Bloquear PC</button>
    <button class="sec" onclick="energia('silenciar')">Silenciar</button>
    <input id="upFile" type="file" style="max-width:210px" />
    <button class="sec" onclick="enviarArquivo()">Enviar p/ PC</button>
    <button class="sec" onclick="listarArquivos()">Arquivos PC</button>
  </div>
  <div class="card"><div id="log">Pronto. Informe o token Bearer para controlar o PC.</div></div>
<script>
const $=id=>document.getElementById(id);
let timer=null;
$('tok').value=localStorage.getItem('jarvis_tok')||'';
function hdr(){return {'Authorization':'Bearer '+$('tok').value.trim(),'Content-Type':'application/json'};}
function log(m){$('log').textContent=m+'\n'+$('log').textContent.slice(0,1800);}
function salvarTok(){localStorage.setItem('jarvis_tok',$('tok').value.trim());atualizarStatus();atualizarTela();}
async function atualizarStatus(){
  try{
    const r=await fetch('/status',{headers:hdr()});
    const d=await r.json();
    if(!r.ok){$('meta').textContent=d.erro||'Não autorizado';return;}
    $('meta').textContent=`CPU ${d.cpu}% | RAM ${d.ram}% • ${d.janela_ativa||'Desktop'}`;
  }catch(e){$('meta').textContent='Sem conexão';}
}
async function atualizarTela(){
  try{
    const som=$('chkSom').checked;
    const r=await fetch(som?'/screenshot?som=true':'/screenshot',{headers:hdr()});
    if(!r.ok){log('Erro screenshot: '+r.status);return;}
    if(som){
      const d=await r.json();
      $('screen').src='data:image/jpeg;base64,'+d.screenshot_b64;
      log(`SoM: ${d.total_elementos} controles em ${d.janela}`);
    }else{
      const blob=await r.blob();
      $('screen').src=URL.createObjectURL(blob);
    }
  }catch(e){log('Falha tela: '+e);}
}
async function clicarTela(ev){
  const img=$('screen'); const b=img.getBoundingClientRect();
  const rx=(ev.clientX-b.left)/Math.max(1,b.width);
  const ry=(ev.clientY-b.top)/Math.max(1,b.height);
  const r=await fetch('/mouse',{method:'POST',headers:hdr(),body:JSON.stringify({acao:'clicar',rx,ry})});
  const d=await r.json(); log(d.resumo||d.erro||'Clique enviado');
  setTimeout(atualizarTela,450);
}
async function rolar(s){
  await fetch('/mouse',{method:'POST',headers:hdr(),body:JSON.stringify({acao:'rolar',scroll:s})});
  setTimeout(atualizarTela,350);
}
async function enviarTexto(enter){
  const t=$('txtKey').value; if(!t)return; $('txtKey').value='';
  const r=await fetch('/teclado',{method:'POST',headers:hdr(),body:JSON.stringify({texto:t,pressionar_enter:enter})});
  const d=await r.json(); log(d.resumo||d.erro||'OK'); setTimeout(atualizarTela,400);
}
async function atalho(teclas){
  const r=await fetch('/teclado',{method:'POST',headers:hdr(),body:JSON.stringify({atalho:teclas})});
  const d=await r.json(); log(d.resumo||d.erro||'OK'); setTimeout(atualizarTela,400);
}
async function enviarCmd(){
  const c=$('cmd').value.trim(); if(!c)return; $('cmd').value='';
  log('> '+c);
  const r=await fetch('/comando',{method:'POST',headers:hdr(),body:JSON.stringify({comando:c})});
  const d=await r.json(); log('J.A.R.V.I.S.: '+(d.resposta||d.erro));
  atualizarStatus(); setTimeout(atualizarTela,500);
}
async function energia(acao){
  const r=await fetch('/energia',{method:'POST',headers:hdr(),body:JSON.stringify({acao})});
  const d=await r.json(); log(d.resumo||d.erro||'OK');
}
async function enviarArquivo(){
  const f=$('upFile').files&&$('upFile').files[0]; if(!f){log('Selecione um arquivo primeiro.');return;}
  const rd=new FileReader();
  rd.onload=async()=>{
    const b64=String(rd.result||'').split(',')[1]||'';
    const r=await fetch('/upload',{method:'POST',headers:hdr(),body:JSON.stringify({nome:f.name,conteudo_b64:b64})});
    const d=await r.json(); log(d.resumo||d.erro||'Enviado');
  };
  rd.readAsDataURL(f);
}
async function listarArquivos(){
  const r=await fetch('/arquivos',{headers:hdr()});
  const d=await r.json();
  log('Arquivos em Downloads/Desktop: '+((d.arquivos||[]).slice(0,12).join(', ')||'nenhum'));
}
$('chkAuto').onchange=()=>{clearInterval(timer);if($('chkAuto').checked)timer=setInterval(()=>{atualizarStatus();atualizarTela();},3000);};
if($('tok').value){atualizarStatus();atualizarTela();}
</script>
</body>
</html>"""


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


def _dimensoes_tela():
    try:
        u32 = ctypes.windll.user32
        return int(u32.GetSystemMetrics(0)) or 1920, int(u32.GetSystemMetrics(1)) or 1080
    except Exception:
        return 1920, 1080


class RemoteBridgeServer:
    """Servidor HTTP protegido por Bearer Token (JARVIS_REMOTE_TOKEN) com Painel Web responsivo."""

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

            def _ler_json(self, max_bytes=32768):
                tam = int(self.headers.get("Content-Length", "0") or 0)
                bruto = self.rfile.read(min(tam, max_bytes))
                return json.loads(bruto.decode("utf-8") or "{}")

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
                parsed = urllib.parse.urlparse(self.path)
                qs = urllib.parse.parse_qs(parsed.query)

                # Interface HTML do painel pede o Bearer Token no cliente (não expõe dados do PC sem token)
                if parsed.path in ("/", "/painel"):
                    self._enviar_bytes(200, "text/html; charset=utf-8", PAINEL_HTML.encode("utf-8"))
                    return

                if not self._autorizar():
                    return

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
                        img.convert("RGB").save(buf, format="JPEG", quality=76, optimize=True)
                        self._enviar_bytes(200, "image/jpeg", buf.getvalue())
                    return

                if parsed.path == "/arquivos":
                    pasta_dl = Path.home() / "Downloads"
                    itens = sorted(
                        [p.name for p in pasta_dl.iterdir() if p.is_file()],
                        key=lambda n: (pasta_dl / n).stat().st_mtime,
                        reverse=True,
                    )[:25] if pasta_dl.is_dir() else []
                    self._enviar_json(200, {"ok": True, "pasta": str(pasta_dl), "arquivos": itens})
                    return

                if parsed.path == "/download":
                    nome_arq = Path(str((qs.get("nome", [""])[0]) or "")).name
                    alvo = (Path.home() / "Downloads" / nome_arq) if nome_arq else None
                    if not alvo or not alvo.is_file():
                        self._enviar_json(404, {"ok": False, "erro": "Arquivo não encontrado em Downloads."})
                        return
                    self._enviar_bytes(200, "application/octet-stream", alvo.read_bytes())
                    return

                if parsed.path == "/qrcode":
                    try:
                        import qrcode

                        ends = descobrir_enderecos_remotos(porta=bridge.port)
                        url_qr = ends.get("tailscale") or ends.get("lan") or ends.get("local")
                        buf_qr = io.BytesIO()
                        qrcode.make(url_qr).save(buf_qr, format="PNG")
                        self._enviar_bytes(200, "image/png", buf_qr.getvalue())
                    except Exception as exc:
                        self._enviar_json(500, {"ok": False, "erro": f"Erro ao gerar QR Code: {type(exc).__name__}"})
                    return

                self._enviar_json(404, {"ok": False, "erro": "Endpoint não encontrado."})

            def do_POST(self):
                if not self._autorizar():
                    return
                parsed = urllib.parse.urlparse(self.path)
                try:
                    limite = 12 * 1024 * 1024 if parsed.path == "/upload" else 32768
                    dados = self._ler_json(max_bytes=limite)
                except Exception:
                    self._enviar_json(400, {"ok": False, "erro": "JSON inválido."})
                    return

                if parsed.path == "/mouse":
                    acao = str(dados.get("acao") or "clicar")
                    x = dados.get("x")
                    y = dados.get("y")
                    if x is None and y is None and "rx" in dados and "ry" in dados:
                        sw, sh = _dimensoes_tela()
                        x = int(max(0, min(sw - 1, float(dados["rx"]) * sw)))
                        y = int(max(0, min(sh - 1, float(dados["ry"]) * sh)))
                    res = controlar_mouse(
                        acao,
                        x=x,
                        y=y,
                        cliques=int(dados.get("cliques", 1)),
                        scroll=int(dados.get("scroll", 0)),
                    )
                    self._enviar_json(200, {"ok": True, "resumo": res, "x": x, "y": y})
                    return

                if parsed.path == "/teclado":
                    if dados.get("atalho"):
                        res = pressionar_atalho(dados.get("atalho"))
                    else:
                        res = digitar_texto(dados.get("texto", ""), bool(dados.get("pressionar_enter", False)))
                    self._enviar_json(200, {"ok": True, "resumo": res})
                    return

                if parsed.path == "/comando":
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
                    return

                if parsed.path == "/energia":
                    acao_e = str(dados.get("acao") or "").strip().lower()
                    if acao_e == "bloquear":
                        try:
                            ctypes.windll.user32.LockWorkStation()
                            self._enviar_json(200, {"ok": True, "resumo": "Tela do PC bloqueada com segurança."})
                        except Exception as exc:
                            self._enviar_json(500, {"ok": False, "erro": str(exc)})
                        return
                    if acao_e == "silenciar":
                        from core.tools.desktop import controlar_midia

                        res_m = controlar_midia("mute")
                        self._enviar_json(200, {"ok": True, "resumo": res_m})
                        return
                    self._enviar_json(400, {"ok": False, "erro": "Ação de energia inválida (use bloquear ou silenciar)."})
                    return

                if parsed.path == "/upload":
                    import base64

                    nome_raw = Path(str(dados.get("nome") or "arquivo_remoto.bin")).name
                    nome_limpo = "".join(c for c in nome_raw if c.isalnum() or c in "._- ()")[:120] or "arquivo_remoto.bin"
                    b64 = str(dados.get("conteudo_b64") or "").strip()
                    if not b64:
                        self._enviar_json(400, {"ok": False, "erro": "conteudo_b64 ausente."})
                        return
                    try:
                        raw = base64.b64decode(b64)
                        destino = Path.home() / "Downloads" / nome_limpo
                        destino.parent.mkdir(parents=True, exist_ok=True)
                        destino.write_bytes(raw)
                        self._enviar_json(200, {"ok": True, "caminho": str(destino), "resumo": f"Arquivo salvo em Downloads/{nome_limpo} ({len(raw)} bytes)."})
                    except Exception as exc:
                        self._enviar_json(400, {"ok": False, "erro": f"Falha no upload: {type(exc).__name__}"})
                    return

                self._enviar_json(404, {"ok": False, "erro": "Endpoint não encontrado."})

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

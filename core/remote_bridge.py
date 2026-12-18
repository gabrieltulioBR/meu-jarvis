"""Ponte HTTP leve (stdlib) + Painel Web mobile-first para controlar o PC pelo celular (LAN/Tailscale).

- Sem frameworks: http.server + HTML/JS inline (~0 MB extra; desligada = 0 MB).
- Autenticação Bearer (JARVIS_REMOTE_TOKEN) comparada em tempo constante + limite de tentativas por IP.
- QR Code leva o token no FRAGMENTO da URL (#t=...): o navegador nunca o envia ao servidor nem a logs;
  o painel guarda em localStorage e limpa a barra de endereço.
- /qr só responde para 127.0.0.1 (mostra o QR na tela do próprio PC).
"""
import ctypes
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import threading
import time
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
_INICIO_PROCESSO = time.time()

MAX_FALHAS_AUTH = 8          # tentativas erradas por IP…
JANELA_FALHAS_S = 300        # …em 5 min → bloqueio temporário
LARGURA_MAX_PRINT = 1600     # print reduzido para o celular (rápido no Wi-Fi)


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
                elif not lan_ip or (ip.startswith("192.168.") and not lan_ip.startswith("192.168.")):
                    # Prefere a faixa típica de Wi-Fi doméstico a adaptadores virtuais (WSL/Hyper-V 172.x).
                    lan_ip = ip
    except Exception:
        pass
    return {
        "porta": p,
        "local": f"http://127.0.0.1:{p}/painel",
        "lan": f"http://{lan_ip}:{p}/painel" if lan_ip else "",
        "tailscale": f"http://{ts_ip}:{p}/painel" if ts_ip else "",
    }


def url_painel_com_token(token: str, porta=8765, preferir="lan") -> str:
    """URL para o QR: endereço LAN (ou Tailscale) + token no fragmento (#t=), que não trafega no HTTP."""
    ends = descobrir_enderecos_remotos(porta=porta)
    ordem = ("tailscale", "lan", "local") if preferir == "tailscale" else ("lan", "tailscale", "local")
    base = next((ends[k] for k in ordem if ends.get(k)), ends["local"])
    return f"{base}#t={urllib.parse.quote(str(token or ''), safe='')}" if token else base


def gerar_qr_png(texto: str) -> bytes:
    import qrcode

    buf = io.BytesIO()
    qrcode.make(texto).save(buf, format="PNG")
    return buf.getvalue()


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


PAINEL_HTML = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="theme-color" content="#070b14" />
<meta name="referrer" content="no-referrer" />
<title>J.A.R.V.I.S. • Controle Remoto</title>
<style>
  :root{--bg:#070b14;--card:#0f172a;--line:rgba(148,163,184,.18);--txt:#e8eefc;--dim:#94a3b8;--ac:#22d3ee;--ok:#34d399;--err:#f87171;--warn:#fbbf24}
  *{box-sizing:border-box;margin:0;padding:0}
  html,body{background:var(--bg);color:var(--txt);font:15px/1.45 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}
  body{max-width:760px;margin:0 auto;padding:max(10px,env(safe-area-inset-top)) 12px calc(76px + env(safe-area-inset-bottom))}
  header{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 2px 10px}
  h1{font-size:14px;letter-spacing:.16em;color:var(--ac)}
  .pill{font-size:12px;padding:4px 10px;border-radius:999px;background:rgba(34,211,238,.12);color:#bae6fd;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:62vw}
  .pill.err{background:rgba(248,113,113,.14);color:#fecaca}
  .card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px;margin-bottom:10px}
  .row{display:flex;gap:8px;align-items:center}
  input,textarea,button{font:inherit;color:var(--txt);border-radius:12px;border:1px solid var(--line);background:#0b1222;padding:11px 12px}
  textarea{width:100%;resize:vertical;min-height:52px;max-height:40vh}
  input{flex:1;min-width:0}
  button{cursor:pointer;background:#1d4ed8;border-color:#1d4ed8;font-weight:600;min-height:44px;touch-action:manipulation}
  button.sec{background:transparent}
  button.danger{background:transparent;border-color:rgba(248,113,113,.5);color:#fecaca}
  button:disabled{opacity:.5}
  .tab{display:none}.tab.on{display:block}
  nav{position:fixed;left:0;right:0;bottom:0;display:flex;background:rgba(7,11,20,.96);border-top:1px solid var(--line);padding:6px 8px calc(6px + env(safe-area-inset-bottom));backdrop-filter:blur(8px)}
  nav button{flex:1;background:transparent;border:none;color:var(--dim);font-size:13px;min-height:48px}
  nav button.on{color:var(--ac)}
  #chat{display:flex;flex-direction:column;gap:8px;max-height:58vh;overflow:auto;padding-right:2px}
  .msg{padding:9px 11px;border-radius:12px;white-space:pre-wrap;word-break:break-word;font-size:14px}
  .msg.eu{align-self:flex-end;background:#1e3a8a;max-width:88%}
  .msg.jv{align-self:flex-start;background:#111c33;border:1px solid var(--line);max-width:96%}
  .msg.err{border-color:rgba(248,113,113,.6);color:#fecaca}
  .msg code{background:#020617;padding:1px 5px;border-radius:6px;font-family:ui-monospace,Consolas,monospace;font-size:13px}
  .msg pre{background:#020617;padding:8px;border-radius:8px;overflow:auto;margin:6px 0;font-size:12px}
  .meta{font-size:11px;color:var(--dim);margin-top:4px}
  .chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
  .chips button{background:transparent;font-weight:500;font-size:13px;min-height:36px;padding:6px 10px}
  #shot{width:100%;border-radius:10px;border:1px solid var(--line);display:block;background:#020617;min-height:120px}
  .grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
  .kv{background:#0b1222;border:1px solid var(--line);border-radius:12px;padding:10px}
  .kv b{display:block;font-size:20px}.kv span{font-size:12px;color:var(--dim)}
  .bar{height:6px;background:#1e293b;border-radius:99px;margin-top:6px;overflow:hidden}.bar i{display:block;height:100%;background:var(--ac)}
  ul.svc{list-style:none;font-size:14px}ul.svc li{display:flex;justify-content:space-between;padding:7px 0;border-bottom:1px solid var(--line)}
  .dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;background:var(--dim)}.dot.on{background:var(--ok)}
  #login .row{flex-direction:column;align-items:stretch}
  @media (prefers-reduced-motion:no-preference){button{transition:filter .15s}button:active{filter:brightness(1.25)}}
</style>
</head>
<body>
<header><h1>J.A.R.V.I.S.</h1><span id="meta" class="pill">Desconectado</span></header>

<section id="login" class="card" hidden>
  <div class="row">
    <p style="color:var(--dim);font-size:14px">Escaneie o QR Code do PC (botão 📱 na barra do Jarvis) ou cole o token.</p>
    <input id="tok" type="password" autocomplete="off" placeholder="Token (JARVIS_REMOTE_TOKEN)" />
    <button onclick="salvarTok()">Conectar</button>
  </div>
</section>

<section id="t-cmd" class="tab on">
  <div class="card"><div id="chat"><div class="msg jv">Pronto. Peça qualquer coisa: pesquisar na web, criar/editar arquivos, rodar comandos, abrir apps.</div></div></div>
  <div class="card">
    <textarea id="cmd" placeholder="Comando para o J.A.R.V.I.S.…" enterkeyhint="send"></textarea>
    <div class="row" style="margin-top:8px"><button id="btnEnviar" style="flex:1" onclick="enviarCmd()">Enviar</button></div>
    <div class="chips">
      <button onclick="rapido('Pesquise na web as principais notícias de hoje e resuma em 5 tópicos')">Notícias</button>
      <button onclick="rapido('Abra o navegador')">Abrir navegador</button>
      <button onclick="rapido('Qual o uso de CPU, RAM e disco agora?')">Diagnóstico</button>
      <button onclick="rapido('Liste os arquivos da minha pasta Downloads')">Downloads</button>
    </div>
  </div>
</section>

<section id="t-tela" class="tab">
  <div class="card">
    <div class="row" style="margin-bottom:8px">
      <button style="flex:1" onclick="atualizarTela()">📸 Print agora</button>
      <button class="sec" id="btnAuto" onclick="alternarAuto()">Auto: off</button>
    </div>
    <img id="shot" alt="Toque em Print agora para ver a tela do PC" onclick="clicarTela(event)" />
    <p class="meta" id="shotMeta">Toque na imagem para clicar naquele ponto do PC.</p>
  </div>
  <div class="card row">
    <input id="txtKey" placeholder="Digitar no PC…" enterkeyhint="send" onkeydown="if(event.key==='Enter')enviarTexto(true)" />
    <button class="sec" onclick="enviarTexto(false)">Colar</button>
  </div>
  <div class="card chips" style="margin:0 0 10px">
    <button onclick="atalho(['enter'])">Enter</button><button onclick="atalho(['alt','tab'])">Alt+Tab</button>
    <button onclick="atalho(['win','d'])">Área de trabalho</button><button onclick="rolar(-400)">Rolar ↓</button><button onclick="rolar(400)">Rolar ↑</button>
  </div>
</section>

<section id="t-pc" class="tab">
  <div class="card grid">
    <div class="kv"><span>CPU</span><b id="kCpu">–</b><div class="bar"><i id="bCpu" style="width:0"></i></div></div>
    <div class="kv"><span>RAM do PC</span><b id="kRam">–</b><div class="bar"><i id="bRam" style="width:0"></i></div></div>
    <div class="kv"><span>Jarvis (RAM)</span><b id="kJv">–</b></div>
    <div class="kv"><span>Ligado há</span><b id="kUp">–</b></div>
  </div>
  <div class="card"><ul class="svc" id="svc"><li>Carregando…</li></ul></div>
  <div class="card chips" style="margin:0 0 10px">
    <button onclick="atualizarStatus()">Atualizar</button>
    <button onclick="energia('bloquear')">Bloquear PC</button>
    <button onclick="energia('silenciar')">Silenciar</button>
    <button class="danger" onclick="jarvis('reiniciar')">Reiniciar Jarvis</button>
    <button class="danger" onclick="jarvis('encerrar')">Encerrar Jarvis</button>
  </div>
</section>

<nav>
  <button class="on" data-t="t-cmd" onclick="aba(this)">💬 Comando</button>
  <button data-t="t-tela" onclick="aba(this)">🖥️ Tela</button>
  <button data-t="t-pc" onclick="aba(this)">📊 PC</button>
</nav>
<script>
const $=id=>document.getElementById(id);
let timer=null, ocupado=false;
// Token vindo do QR (#t=...): o fragmento nunca é enviado ao servidor. Guarda e limpa a URL.
(function(){const m=location.hash.match(/[#&]t=([^&]+)/);if(m){localStorage.setItem('jarvis_tok',decodeURIComponent(m[1]));history.replaceState(null,'',location.pathname);}})();
function tok(){return localStorage.getItem('jarvis_tok')||'';}
function hdr(){return {'Authorization':'Bearer '+tok(),'Content-Type':'application/json'};}
function meta(t,err){$('meta').textContent=t;$('meta').classList.toggle('err',!!err);}
function precisaLogin(v){$('login').hidden=!v;}
async function api(path,opt={}){
  const r=await fetch(path,{...opt,headers:{...hdr(),...(opt.headers||{})},cache:'no-store'});
  if(r.status===401||r.status===503){precisaLogin(true);meta('Token inválido',true);throw new Error('não autorizado');}
  if(r.status===429){meta('Muitas tentativas — aguarde',true);throw new Error('bloqueado');}
  return r;
}
function salvarTok(){localStorage.setItem('jarvis_tok',$('tok').value.trim());$('tok').value='';precisaLogin(false);atualizarStatus();}
function aba(b){document.querySelectorAll('nav button').forEach(x=>x.classList.toggle('on',x===b));document.querySelectorAll('.tab').forEach(s=>s.classList.toggle('on',s.id===b.dataset.t));if(b.dataset.t==='t-pc')atualizarStatus();if(b.dataset.t==='t-tela'&&!$('shot').src)atualizarTela();}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function md(s){ // markdown mínimo e seguro (escapa antes de formatar)
  let h=esc(s);
  h=h.replace(/```[a-z]*\n?([\s\S]*?)```/g,(_,c)=>'<pre>'+c+'</pre>');
  h=h.replace(/`([^`\n]+)`/g,'<code>$1</code>').replace(/\*\*([^*\n]+)\*\*/g,'<b>$1</b>');
  h=h.replace(/^#{1,4} (.+)$/gm,'<b>$1</b>').replace(/^[-*] /gm,'• ');
  h=h.replace(/(https?:\/\/[^\s<)]+)/g,'<a href="$1" target="_blank" rel="noopener noreferrer" style="color:#7dd3fc">$1</a>');
  return h;
}
function bolha(txt,cls,extra){const d=document.createElement('div');d.className='msg '+cls;d.innerHTML=cls.includes('eu')?esc(txt):md(txt);if(extra){const m=document.createElement('div');m.className='meta';m.textContent=extra;d.appendChild(m);}$('chat').appendChild(d);$('chat').scrollTop=1e9;return d;}
function rapido(t){$('cmd').value=t;enviarCmd();}
$('cmd').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();enviarCmd();}});
async function enviarCmd(){
  const c=$('cmd').value.trim(); if(!c||ocupado)return; $('cmd').value=''; ocupado=true; $('btnEnviar').disabled=true;
  bolha(c,'eu'); const pend=bolha('Executando…','jv'); const t0=performance.now();
  try{
    const r=await api('/comando',{method:'POST',body:JSON.stringify({comando:c})});
    const d=await r.json(); pend.remove();
    const seg=((performance.now()-t0)/1000).toFixed(1)+' s';
    if(d.ok)bolha(d.resposta||'(sem resposta)','jv',(d.origem?d.origem+' • ':'')+seg);
    else bolha(d.erro||d.resposta||'Falhou.','jv err',seg);
  }catch(e){pend.remove();bolha('Falha de conexão: '+e.message,'jv err');}
  ocupado=false;$('btnEnviar').disabled=false;
}
async function atualizarStatus(){
  try{
    const d=await (await api('/status')).json();
    precisaLogin(false);
    meta(`${d.estado||'pronto'} • ${d.janela_ativa||'Desktop'}`);
    $('kCpu').textContent=d.cpu+'%';$('bCpu').style.width=d.cpu+'%';
    $('kRam').textContent=d.ram+'%';$('bRam').style.width=d.ram+'%';
    $('kJv').textContent=(d.jarvis_ram_mb!=null?d.jarvis_ram_mb+' MB':'–');
    const up=Math.round((d.uptime_s||0)/60);$('kUp').textContent=up>=60?Math.floor(up/60)+'h'+String(up%60).padStart(2,'0'):up+' min';
    const sv=d.servicos||{};
    $('svc').innerHTML=Object.keys(sv).map(k=>`<li><span><i class="dot ${sv[k].ativo?'on':''}"></i>${esc(k)}</span><span style="color:var(--dim)">${esc(sv[k].detalhe||'')}</span></li>`).join('')||'<li>Sem dados</li>';
  }catch(e){if(String(e.message).indexOf('autoriz')<0)meta('Sem conexão com o PC',true);}
}
async function atualizarTela(){
  try{
    $('shotMeta').textContent='Capturando…';
    const r=await api('/screenshot?w=1600');
    if(!r.ok){$('shotMeta').textContent='Erro no print: '+r.status;return;}
    const blob=await r.blob(); const old=$('shot').src; $('shot').src=URL.createObjectURL(blob); if(old.startsWith('blob:'))URL.revokeObjectURL(old);
    $('shotMeta').textContent='Print de '+new Date().toLocaleTimeString()+' • toque para clicar';
  }catch(e){$('shotMeta').textContent='Falha: '+e.message;}
}
function alternarAuto(){clearInterval(timer);timer=null;const on=$('btnAuto').textContent.endsWith('off');if(on)timer=setInterval(atualizarTela,3000);$('btnAuto').textContent='Auto: '+(on?'on':'off');}
async function clicarTela(ev){
  const b=$('shot').getBoundingClientRect(); if(!b.width)return;
  const rx=(ev.clientX-b.left)/b.width, ry=(ev.clientY-b.top)/b.height;
  try{const d=await (await api('/mouse',{method:'POST',body:JSON.stringify({acao:'clicar',rx,ry})})).json();$('shotMeta').textContent=d.resumo||d.erro||'Clique enviado';}catch(e){}
  setTimeout(atualizarTela,500);
}
async function rolar(s){try{await api('/mouse',{method:'POST',body:JSON.stringify({acao:'rolar',scroll:s})});}catch(e){}setTimeout(atualizarTela,350);}
async function enviarTexto(enter){const t=$('txtKey').value;if(!t)return;$('txtKey').value='';try{const d=await (await api('/teclado',{method:'POST',body:JSON.stringify({texto:t,pressionar_enter:enter})})).json();$('shotMeta').textContent=d.resumo||d.erro;}catch(e){}setTimeout(atualizarTela,400);}
async function atalho(teclas){try{const d=await (await api('/teclado',{method:'POST',body:JSON.stringify({atalho:teclas})})).json();$('shotMeta').textContent=d.resumo||d.erro;}catch(e){}setTimeout(atualizarTela,400);}
async function energia(acao){try{const d=await (await api('/energia',{method:'POST',body:JSON.stringify({acao})})).json();meta(d.resumo||d.erro,!d.ok);}catch(e){}}
async function jarvis(acao){
  if(!confirm(acao==='encerrar'?'Encerrar o J.A.R.V.I.S. no PC? Você perde o controle remoto até abrir de novo.':'Reiniciar o J.A.R.V.I.S. no PC? Volta em ~15 s.'))return;
  try{const d=await (await api('/jarvis',{method:'POST',body:JSON.stringify({acao})})).json();meta(d.resumo||d.erro,!d.ok);
    if(d.ok&&acao==='reiniciar'){let n=0;const iv=setInterval(async()=>{n++;try{const r=await fetch('/status',{headers:hdr()});if(r.ok){clearInterval(iv);meta('Jarvis reiniciado');atualizarStatus();}}catch(e){}if(n>30){clearInterval(iv);meta('Não voltou — verifique o PC',true);}},2000);}
  }catch(e){}
}
if(tok()){atualizarStatus();}else{precisaLogin(true);}
setInterval(()=>{if(!document.hidden&&tok()&&$('t-pc').classList.contains('on'))atualizarStatus();},5000);
</script>
</body>
</html>"""


QR_LOCAL_HTML = """<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="referrer" content="no-referrer">
<title>J.A.R.V.I.S. • QR do Controle Remoto</title>
<style>body{background:#070b14;color:#e8eefc;font:15px system-ui,'Segoe UI',sans-serif;display:grid;place-items:center;min-height:100vh;margin:0}
main{text-align:center;max-width:460px;padding:24px}img{width:300px;height:300px;background:#fff;padding:12px;border-radius:14px}
code{background:#0f172a;padding:3px 7px;border-radius:6px;word-break:break-all}p{color:#94a3b8}</style></head>
<body><main><h2 style="color:#22d3ee;letter-spacing:.12em">J.A.R.V.I.S. REMOTO</h2>
<img src="/qr.png" alt="QR Code do painel remoto"><p>Aponte a câmera do celular (mesmo Wi-Fi). O token já vai embutido — não compartilhe este QR.</p>
<p>Endereço: <code>__URL__</code></p>__TS__</main></body></html>"""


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
    return hmac.compare_digest(recebido.encode("utf-8"), str(token_esperado).strip().encode("utf-8"))


def _dimensoes_tela():
    """Resolução FÍSICA real da tela (DESKTOPHORZRES/VERTRES), não a virtualizada por DPI de GetSystemMetrics.

    O processo do Jarvis não é DPI-aware, então GetSystemMetrics(0/1) devolve pixels lógicos
    (ex.: 1536x960 numa tela 1920x1200 com escala 125%), enquanto o clique real do pyautogui/SetCursorPos
    e o print capturado via mss operam em pixels físicos. Usar o valor errado faz o toque no print do
    celular (rx/ry proporcional) cair em um ponto deslocado da tela real.
    """
    try:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        hdc = user32.GetDC(0)
        try:
            DESKTOPHORZRES, DESKTOPVERTRES = 118, 117
            w = int(gdi32.GetDeviceCaps(hdc, DESKTOPHORZRES))
            h = int(gdi32.GetDeviceCaps(hdc, DESKTOPVERTRES))
        finally:
            user32.ReleaseDC(0, hdc)
        return w or 1920, h or 1080
    except Exception:
        return 1920, 1080


def ram_processo_jarvis_mb(pid=None) -> int:
    """RAM (working set) do processo do Jarvis em MB, sem os filhos WebView2."""
    try:
        return int(psutil.Process(pid or os.getpid()).memory_info().rss / (1024 * 1024))
    except Exception:
        return -1


def ram_total_com_filhos_mb(pid=None) -> int:
    """RAM do Jarvis + processos filhos (msedgewebview2 da interface)."""
    try:
        p = psutil.Process(pid or os.getpid())
        total = p.memory_info().rss
        for c in p.children(recursive=True):
            try:
                total += c.memory_info().rss
            except psutil.Error:
                pass
        return int(total / (1024 * 1024))
    except Exception:
        return -1


class _ServidorSilencioso(ThreadingHTTPServer):
    """Engole ConnectionResetError/BrokenPipeError (celular que fecha a conexão) sem spammar traceback no terminal."""

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


class RemoteBridgeServer:
    """Servidor HTTP protegido por Bearer Token (JARVIS_REMOTE_TOKEN) com Painel Web mobile-first.

    Callbacks opcionais:
      executar_comando_cb(cmd) -> (resposta, origem)
      obter_estado_cb() -> str
      obter_servicos_cb() -> {nome: {"ativo": bool, "detalhe": str}}
      controle_jarvis_cb(acao) -> {"ok": bool, "resumo": str}   (acao: encerrar|reiniciar)
    """

    def __init__(self, executar_comando_cb=None, obter_estado_cb=None, host=None, port=None, token=None,
                 obter_servicos_cb=None, controle_jarvis_cb=None):
        self._executar_comando = executar_comando_cb
        self._obter_estado = obter_estado_cb or (lambda: "idle")
        self._obter_servicos = obter_servicos_cb
        self._controle_jarvis = controle_jarvis_cb
        self.host = host or os.getenv("JARVIS_REMOTE_HOST", "0.0.0.0")
        self.port = int(port if port is not None else os.getenv("JARVIS_REMOTE_PORT", "8765"))
        self._token_override = token
        self._server = None
        self._thread = None
        self._lock_cmd = threading.Lock()
        self._falhas: dict[str, list[float]] = {}
        self._nonces_qr: dict[str, float] = {}
        self._lock_falhas = threading.Lock()

    @property
    def token(self):
        return self._token_override if self._token_override is not None else os.getenv("JARVIS_REMOTE_TOKEN", "")

    @property
    def ativo(self):
        return self._server is not None

    # --- nonce de uso único para a página /qr (anti DNS rebinding) ---
    def criar_nonce_qr(self, validade_s: float = 120.0) -> str:
        n = secrets.token_urlsafe(18)
        with self._lock_falhas:
            agora = time.monotonic()
            self._nonces_qr = {k: v for k, v in getattr(self, "_nonces_qr", {}).items() if v > agora}
            self._nonces_qr[n] = agora + float(validade_s)
        return n

    def consumir_nonce_qr(self, nonce: str) -> bool:
        if not nonce:
            return False
        with self._lock_falhas:
            expira = getattr(self, "_nonces_qr", {}).pop(nonce, None)
        return expira is not None and expira > time.monotonic()

    # --- limite de tentativas (anti força-bruta) ---
    def _bloqueado(self, ip: str) -> bool:
        agora = time.monotonic()
        with self._lock_falhas:
            lst = [t for t in self._falhas.get(ip, []) if agora - t < JANELA_FALHAS_S]
            self._falhas[ip] = lst
            return len(lst) >= MAX_FALHAS_AUTH

    def _registrar_falha(self, ip: str) -> None:
        with self._lock_falhas:
            self._falhas.setdefault(ip, []).append(time.monotonic())

    def _limpar_falhas(self, ip: str) -> None:
        with self._lock_falhas:
            self._falhas.pop(ip, None)

    def _criar_handler(self):
        bridge = self

        class _Handler(BaseHTTPRequestHandler):
            server_version = "Jarvis"
            sys_version = ""

            def log_message(self, fmt, *args):
                return

            def _cabecalhos_seguranca(self):
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")

            def _enviar_json(self, status, payload):
                corpo = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(corpo)))
                    self._cabecalhos_seguranca()
                    self.end_headers()
                    self.wfile.write(corpo)
                except (ConnectionResetError, BrokenPipeError):
                    pass  # cliente (celular) fechou a conexão antes da resposta: não é erro do Jarvis

            def _enviar_bytes(self, status, content_type, data):
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(data)))
                    self._cabecalhos_seguranca()
                    self.end_headers()
                    self.wfile.write(data)
                except (ConnectionResetError, BrokenPipeError):
                    pass

            def _ler_json(self, max_bytes=32768):
                tam = int(self.headers.get("Content-Length", "0") or 0)
                bruto = self.rfile.read(min(tam, max_bytes))
                return json.loads(bruto.decode("utf-8") or "{}")

            def _ip(self):
                return str(self.client_address[0] if self.client_address else "?")

            def _eh_loopback(self):
                return self._ip() in ("127.0.0.1", "::1")

            def _autorizar(self):
                ip = self._ip()
                if bridge._bloqueado(ip):
                    self._enviar_json(429, {"ok": False, "erro": "Muitas tentativas inválidas. Aguarde 5 minutos."})
                    return False
                tok = bridge.token
                if not tok:
                    self._enviar_json(503, {"ok": False, "erro": "JARVIS_REMOTE_TOKEN não configurado no .env."})
                    return False
                if not validar_token_bearer(self.headers.get("Authorization", ""), tok):
                    bridge._registrar_falha(ip)
                    self._enviar_json(401, {"ok": False, "erro": "Token Bearer inválido ou ausente."})
                    return False
                bridge._limpar_falhas(ip)
                return True

            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                qs = urllib.parse.parse_qs(parsed.query)

                # Interface HTML do painel pede o Bearer Token no cliente (não expõe dados do PC sem token)
                if parsed.path in ("/", "/painel"):
                    self._enviar_bytes(200, "text/html; charset=utf-8", PAINEL_HTML.encode("utf-8"))
                    return

                # QR com token: só no próprio PC E só com nonce de uso único gerado pelo app (botão 📱).
                # Loopback sozinho não basta: DNS rebinding faria um site malicioso chegar como 127.0.0.1.
                if parsed.path == "/qr":
                    host = str(self.headers.get("Host", "")).strip().lower()
                    host_ok = host in (f"127.0.0.1:{bridge.port}", f"localhost:{bridge.port}")
                    nonce = (qs.get("n", [""])[0] or "").strip()
                    if not self._eh_loopback() or not host_ok or not bridge.consumir_nonce_qr(nonce):
                        self._enviar_json(403, {"ok": False, "erro": "QR disponível só no próprio PC, pelo botão 📱 do Jarvis."})
                        return
                    if not bridge.token:
                        self._enviar_json(503, {"ok": False, "erro": "JARVIS_REMOTE_TOKEN não configurado."})
                        return
                    url_qr = url_painel_com_token(bridge.token, porta=bridge.port)
                    try:
                        import base64

                        png_b64 = base64.b64encode(gerar_qr_png(url_qr)).decode("ascii")
                    except Exception as exc:
                        self._enviar_json(500, {"ok": False, "erro": f"Erro ao gerar QR: {type(exc).__name__}"})
                        return
                    ends = descobrir_enderecos_remotos(porta=bridge.port)
                    base = url_qr.split("#", 1)[0]
                    ts = f"<p>Fora de casa (Tailscale): <code>{ends['tailscale']}</code></p>" if ends.get("tailscale") else ""
                    html = (
                        QR_LOCAL_HTML.replace("/qr.png", f"data:image/png;base64,{png_b64}")
                        .replace("__URL__", base)
                        .replace("__TS__", ts)
                    )
                    self._enviar_bytes(200, "text/html; charset=utf-8", html.encode("utf-8"))
                    return

                if not self._autorizar():
                    return

                if parsed.path == "/status":
                    amb = resumo_ambiente_leve()
                    servicos = {}
                    if bridge._obter_servicos:
                        try:
                            servicos = bridge._obter_servicos() or {}
                        except Exception:
                            servicos = {}
                    self._enviar_json(
                        200,
                        {
                            "ok": True,
                            "cpu": round(psutil.cpu_percent(interval=None)),
                            "ram": round(psutil.virtual_memory().percent),
                            "ram_livre_mb": int(psutil.virtual_memory().available / (1024 * 1024)),
                            "jarvis_ram_mb": ram_processo_jarvis_mb(),
                            "jarvis_ram_total_mb": ram_total_com_filhos_mb(),
                            "uptime_s": int(time.time() - _INICIO_PROCESSO),
                            "janela_ativa": amb.get("janela", ""),
                            "processo": amb.get("processo", ""),
                            "estado": bridge._obter_estado(),
                            "servicos": servicos,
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

                    try:
                        img = _capturar_imagem()
                    except Exception as exc:
                        self._enviar_json(500, {"ok": False, "erro": f"Falha ao capturar a tela: {type(exc).__name__}"})
                        return
                    try:
                        largura_max = max(320, min(3840, int((qs.get("w", [LARGURA_MAX_PRINT])[0]))))
                    except ValueError:
                        largura_max = LARGURA_MAX_PRINT
                    if img.width > largura_max:
                        alt = int(img.height * largura_max / img.width)
                        img = img.resize((largura_max, alt))
                    buf = io.BytesIO()
                    if fmt == "png":
                        img.save(buf, format="PNG")
                        self._enviar_bytes(200, "image/png", buf.getvalue())
                    else:
                        img.convert("RGB").save(buf, format="JPEG", quality=72, optimize=True)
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
                        self._enviar_bytes(200, "image/png", gerar_qr_png(url_painel_com_token("", porta=bridge.port)))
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
                    if not bridge._lock_cmd.acquire(blocking=False):
                        self._enviar_json(409, {"ok": False, "erro": "Já existe um comando em execução. Aguarde terminar."})
                        return
                    try:
                        resposta, origem = bridge._executar_comando(comando)
                        amb = resumo_ambiente_leve()
                        falhou = str(origem or "") in ("Sem conexão", "Cancelado", "Offline", "Erro")
                        self._enviar_json(
                            200,
                            {
                                "ok": not falhou,
                                "resposta": resposta,
                                "origem": origem,
                                "janela_ativa": amb.get("janela", ""),
                            },
                        )
                    except Exception as exc:
                        self._enviar_json(500, {"ok": False, "erro": f"Falha ao executar comando: {exc}"})
                    finally:
                        bridge._lock_cmd.release()
                    return

                if parsed.path == "/jarvis":
                    acao_j = str(dados.get("acao") or "").strip().lower()
                    if acao_j not in ("encerrar", "reiniciar"):
                        self._enviar_json(400, {"ok": False, "erro": "Use acao=encerrar ou acao=reiniciar."})
                        return
                    if not bridge._controle_jarvis:
                        self._enviar_json(503, {"ok": False, "erro": "Controle do Jarvis indisponível neste modo."})
                        return
                    try:
                        res_j = bridge._controle_jarvis(acao_j) or {}
                    except Exception as exc:
                        res_j = {"ok": False, "resumo": f"Falha: {type(exc).__name__}"}
                    self._enviar_json(200 if res_j.get("ok") else 500, {"ok": bool(res_j.get("ok")), "resumo": res_j.get("resumo", "")})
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
                        self._enviar_json(200, {"ok": bool(res_m["ok"]), "resumo": res_m["resumo"]})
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
        self._server = _ServidorSilencioso((self.host, self.port), self._criar_handler())
        self._server.daemon_threads = True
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

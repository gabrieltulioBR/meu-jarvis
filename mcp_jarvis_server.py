"""Servidor MCP (stdio, JSON-RPC 2.0) do J.A.R.V.I.S. para o Kilo Desktop.

Sem dependências extras: só stdlib no boot. Cada tool importa o que precisa
no momento da chamada (0 MB extra enquanto ninguém chama).
"""
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
PROTOCOLO = "2024-11-05"
VERSAO = "1.0.0"
VOZ_PADRAO = "pt-BR-AntonioNeural"

# stdout é só do protocolo; qualquer print das tools vai para stderr.
_SAIDA = sys.stdout
sys.stdout = sys.stderr
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))
os.chdir(RAIZ)


def _str(props, obrigatorios):
    return {
        "type": "object",
        "properties": {k: {"type": "string", "description": d} for k, d in props.items()},
        "required": list(obrigatorios),
    }


TOOLS = [
    {
        "name": "jarvis_falar",
        "description": "Fala o texto em voz alta com a voz masculina padrão do J.A.R.V.I.S. (pt-BR-AntonioNeural).",
        "inputSchema": _str({"texto": "Texto a ser falado."}, ["texto"]),
    },
    {
        "name": "jarvis_abrir_app",
        "description": "Abre um aplicativo no Windows (aceita 'meu WhatsApp', 'o Spotify', 'bloco de notas'...).",
        "inputSchema": _str({"alvo": "Nome do aplicativo."}, ["alvo"]),
    },
    {
        "name": "jarvis_fechar_app",
        "description": "Fecha um aplicativo como o botão X (inclusive apps da Store) e confirma no Windows que fechou.",
        "inputSchema": _str({"alvo": "Nome do aplicativo."}, ["alvo"]),
    },
    {
        "name": "jarvis_enviar_whatsapp",
        "description": (
            "Envia mensagem no WhatsApp Desktop só se o nome exato do contato for confirmado no cabeçalho "
            "da conversa. Ação sensível: mostre contato e mensagem ao usuário e só chame com confirmar='SIM' "
            "depois que ele aprovar."
        ),
        "inputSchema": _str(
            {
                "contato": "Nome exato do contato.",
                "mensagem": "Texto da mensagem.",
                "confirmar": "'SIM' somente depois que o usuário aprovou contato e mensagem.",
            },
            ["contato", "mensagem", "confirmar"],
        ),
    },
    {
        "name": "jarvis_print_tela",
        "description": "Captura a tela e salva em J:\\IA\\meu-jarvis\\temp\\prints\\. Retorna o caminho do PNG.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "jarvis_memoria",
        "description": "Memória local do Jarvis. acao='buscar' consulta por palavras-chave; acao='salvar' grava o texto.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "acao": {"type": "string", "enum": ["buscar", "salvar"], "description": "buscar ou salvar."},
                "texto": {"type": "string", "description": "Consulta (buscar) ou conteúdo (salvar)."},
            },
            "required": ["acao", "texto"],
        },
    },
]


def _tocar_mp3(caminho):
    import ctypes

    mci = ctypes.windll.winmm.mciSendStringW
    alias = "jarvis_mcp"
    mci(f'open "{caminho}" type mpegvideo alias {alias}', None, 0, None)
    try:
        mci(f"play {alias} wait", None, 0, None)
    finally:
        mci(f"close {alias}", None, 0, None)


def jarvis_falar(texto):
    texto = str(texto or "").strip()
    if not texto:
        return False, "Texto vazio; nada para falar."
    import asyncio

    import edge_tts

    try:
        from core.speech import obter_calibracao_tts

        cal = obter_calibracao_tts()
        pitch, rate = f"{cal['pitch_hz']:+d}Hz", f"{cal['rate_pct']:+d}%"
    except Exception:
        pitch, rate = "+0Hz", "+0%"
    voz = os.getenv("JARVIS_EDGE_VOICE", VOZ_PADRAO)
    pasta = RAIZ / "temp"
    pasta.mkdir(exist_ok=True)
    fd, arq = tempfile.mkstemp(suffix=".mp3", prefix="mcp_fala_", dir=str(pasta))
    os.close(fd)
    try:
        asyncio.run(
            edge_tts.Communicate(
                texto, voz, rate=rate, pitch=pitch, connect_timeout=5, receive_timeout=15
            ).save(arq)
        )
        if os.path.getsize(arq) < 200:
            return False, "A síntese de voz não gerou áudio."
        _tocar_mp3(arq)
    finally:
        try:
            os.remove(arq)
        except OSError:
            pass
    return True, f"Falei com a voz {voz}."


def _pelo_dispatcher(nome_interno, args):
    """Mesmo caminho do agente: hooks Pre/PostToolUse + ok verificado de cada ferramenta."""
    from core.tools import executar_ferramenta_estruturada

    res = executar_ferramenta_estruturada(nome_interno, args)
    return bool(res.get("ok")), str(res.get("resumo") or "")


def jarvis_abrir_app(alvo):
    return _pelo_dispatcher("abrir_app", {"alvo": alvo})


def jarvis_fechar_app(alvo):
    return _pelo_dispatcher("fechar_app", {"alvo": alvo})


def jarvis_enviar_whatsapp(contato, mensagem, confirmar=""):
    if str(confirmar or "").strip().upper() != "SIM":
        return False, (
            "Envio não feito: WhatsApp é ação sensível. Mostre contato e mensagem ao usuário e repita "
            "com confirmar='SIM' só depois que ele aprovar."
        )
    return _pelo_dispatcher("enviar_whatsapp", {"contato": contato, "mensagem": mensagem})


def jarvis_print_tela():
    from core.tools.vision_uia import obter_print_tela

    res = obter_print_tela(salvar_arquivo=True)
    caminho = res.get("caminho", "")
    return bool(caminho), caminho or "Não consegui salvar o print."


def jarvis_memoria(acao, texto):
    from core.memory import buscar_memorias_fts, salvar_memoria

    acao = str(acao or "").strip().lower()
    if acao == "buscar":
        return True, str(buscar_memorias_fts(texto))
    if acao == "salvar":
        return True, str(salvar_memoria(texto, "mcp_kilo"))
    return False, "Ação inválida: use 'buscar' ou 'salvar'."


_FUNCOES = {
    "jarvis_falar": lambda a: jarvis_falar(a.get("texto")),
    "jarvis_abrir_app": lambda a: jarvis_abrir_app(a.get("alvo")),
    "jarvis_fechar_app": lambda a: jarvis_fechar_app(a.get("alvo")),
    "jarvis_enviar_whatsapp": lambda a: jarvis_enviar_whatsapp(a.get("contato"), a.get("mensagem"), a.get("confirmar")),
    "jarvis_print_tela": lambda a: jarvis_print_tela(),
    "jarvis_memoria": lambda a: jarvis_memoria(a.get("acao"), a.get("texto")),
}


_NOME_INTERNO = {
    "jarvis_abrir_app": "abrir_app",
    "jarvis_fechar_app": "fechar_app",
    "jarvis_enviar_whatsapp": "enviar_whatsapp",
}


def chamar_tool(nome, args):
    from core.hooks import post_tool_use, pre_tool_use

    fn = _FUNCOES.get(nome)
    if fn is None:
        return {"content": [{"type": "text", "text": f"Tool desconhecida: {nome}"}], "isError": True}
    args = args if isinstance(args, dict) else {}
    interno = _NOME_INTERNO.get(nome, nome)
    if interno == "enviar_whatsapp" and not (
        str(args.get("contato") or "").strip() and str(args.get("mensagem") or "").strip()
    ):
        return {"content": [{"type": "text", "text": "Informe contato e mensagem."}], "isError": True}
    # abrir/fechar/WhatsApp passam pelos hooks dentro do dispatcher; as demais, aqui.
    veredito = pre_tool_use(interno, args) if nome not in _NOME_INTERNO else {"permitir": True}
    if not veredito.get("permitir", True):
        return {"content": [{"type": "text", "text": str(veredito.get("motivo") or "Bloqueado.")}], "isError": True}
    try:
        ok, texto = fn(args)
    except Exception as exc:
        ok, texto = False, f"Erro em {nome}: {exc}"
    saida = post_tool_use(nome, args, {"resumo": str(texto)})
    return {"content": [{"type": "text", "text": saida["resumo"]}], "isError": not ok}


def tratar(msg):
    """Retorna a resposta JSON-RPC (dict) ou None para notificações."""
    metodo = msg.get("method")
    mid = msg.get("id")
    if mid is None:
        return None
    if metodo == "initialize":
        resultado = {
            "protocolVersion": msg.get("params", {}).get("protocolVersion", PROTOCOLO),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "meu-jarvis", "version": VERSAO},
        }
    elif metodo == "ping":
        resultado = {}
    elif metodo == "tools/list":
        resultado = {"tools": TOOLS}
    elif metodo == "tools/call":
        p = msg.get("params") or {}
        resultado = chamar_tool(p.get("name"), p.get("arguments"))
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Método não suportado: {metodo}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": resultado}


def _escrever(obj):
    _SAIDA.write(json.dumps(obj, ensure_ascii=False) + "\n")
    _SAIDA.flush()


def principal():
    try:
        sys.stdin.reconfigure(encoding="utf-8")
        _SAIDA.reconfigure(encoding="utf-8")
    except Exception:
        pass
    trava = threading.Lock()
    for linha in sys.stdin:
        linha = linha.strip()
        if not linha:
            continue
        try:
            msg = json.loads(linha)
        except json.JSONDecodeError:
            _escrever({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON inválido"}})
            continue
        resp = tratar(msg)
        if resp is not None:
            with trava:
                _escrever(resp)


if __name__ == "__main__":
    principal()

"""Manifesto dinâmico enxuto: resume para o system prompt o que o agente REALMENTE
consegue executar agora (tools nativas, MCP conectado, skills ativas), para nunca
responder como chat genérico sem saber o que tem disponível no PC."""
from __future__ import annotations

_CACHE: dict = {"assinatura": None, "texto": ""}


def _contagem_categorias() -> str:
    from core.tools import TOOLS_SCHEMA, _CATEGORIAS

    partes = [f"{nome}({len(ferramentas)})" for nome, ferramentas in _CATEGORIAS.items()]
    return f"{len(TOOLS_SCHEMA)} tools nativas [{', '.join(partes)}]"


def _mcp_ativos() -> str:
    try:
        from core.mcp_client import listar_servidores_mcp

        ativos = [s["name"] for s in listar_servidores_mcp() if s.get("enabled")]
    except Exception:
        ativos = []
    return ", ".join(ativos) if ativos else "nenhum"


def _skills_ativas() -> str:
    try:
        from core.skills import listar_skills

        nomes = [s.get("name", "") for s in listar_skills() if s.get("name")]
    except Exception:
        nomes = []
    return ", ".join(nomes) if nomes else "nenhuma"


def gerar_manifesto(max_chars: int = 420) -> str:
    """Monta o bloco compacto (~80-100 tokens). Cacheado por assinatura simples
    (contagens não mudam a cada turno; só recalcula quando algo muda de fato)."""
    try:
        assinatura = (_contagem_categorias(), _mcp_ativos(), _skills_ativas())
    except Exception:
        return ""
    if assinatura == _CACHE["assinatura"]:
        texto = _CACHE["texto"]
    else:
        tools_txt, mcp_txt, skills_txt = assinatura
        texto = (
            "\n[AUTOCONHECIMENTO OPERACIONAL — você PODE executar isto agora, nunca diga que não consegue]\n"
            f"Ferramentas nativas: {tools_txt}\n"
            f"Servidores MCP conectados: {mcp_txt}\n"
            f"Skills ativas (skills_jarvis/): {skills_txt}\n"
        )
        _CACHE["assinatura"] = assinatura
        _CACHE["texto"] = texto

    if len(texto) > max_chars:
        texto = texto[: max_chars - 4].rstrip() + "...\n"
    return texto

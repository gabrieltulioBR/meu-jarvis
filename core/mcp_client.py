"""Cliente MCP (Model Context Protocol) 100% lazy: 0 MB de RAM enquanto 'mcp_servers' estiver vazio."""
import asyncio
import importlib.util
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PREFS_PATH = ROOT / "preferencias.json"


def carregar_config_mcp(prefs_path=None) -> list[dict]:
    """Lê a lista de servidores MCP em preferencias.json sem carregar o SDK MCP."""
    caminho = Path(prefs_path) if prefs_path else PREFS_PATH
    try:
        dados = json.loads(caminho.read_text("utf-8"))
        servidores = dados.get("mcp_servers")
        if isinstance(servidores, list):
            return [s for s in servidores if isinstance(s, dict) and s.get("name")]
    except (OSError, ValueError, TypeError):
        pass
    return []


def mcp_habilitado(prefs_path=None) -> bool:
    """Retorna True somente se houver pelo menos um servidor MCP configurado e habilitado."""
    return any(s.get("enabled", True) for s in carregar_config_mcp(prefs_path))


def sdk_mcp_disponivel() -> bool:
    """Verifica se o SDK oficial 'mcp' está instalado sem importá-lo na memória."""
    return importlib.util.find_spec("mcp") is not None


def listar_servidores_mcp(prefs_path=None) -> list[dict]:
    """Lista metadados resumidos dos servidores MCP configurados sem abrir conexões."""
    resultado = []
    for cfg in carregar_config_mcp(prefs_path):
        resultado.append(
            {
                "name": str(cfg.get("name", "")),
                "transport": str(cfg.get("transport", "stdio")).lower(),
                "enabled": bool(cfg.get("enabled", True)),
                "target": cfg.get("url") or cfg.get("command") or "",
            }
        )
    return resultado


class MCPClientManager:
    """Gerenciador MCP sob demanda suportando transporte stdio e Streamable HTTP."""

    def __init__(self, prefs_path=None):
        self.prefs_path = Path(prefs_path) if prefs_path else PREFS_PATH

    def _obter_servidor(self, nome: str) -> dict:
        alvo = str(nome or "").strip().lower()
        for cfg in carregar_config_mcp(self.prefs_path):
            if str(cfg.get("name", "")).strip().lower() == alvo and cfg.get("enabled", True):
                return cfg
        raise KeyError(f"Servidor MCP '{nome}' não encontrado ou desabilitado em preferencias.json.")

    async def _executar_em_sessao(self, cfg: dict, operacao):
        # Import estritamente lazy: 0 MB de RAM quando nenhum servidor MCP é acionado
        from mcp import ClientSession

        transporte = str(cfg.get("transport", "stdio")).strip().lower()
        if transporte == "stdio":
            from mcp.client.stdio import StdioServerParameters, stdio_client

            cmd = str(cfg.get("command") or "").strip()
            if not cmd:
                raise ValueError("Servidor MCP stdio requer o campo 'command'.")
            params = StdioServerParameters(
                command=cmd,
                args=[str(a) for a in (cfg.get("args") or [])],
                env=cfg.get("env") if isinstance(cfg.get("env"), dict) else None,
            )
            async with stdio_client(params) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    return await operacao(session)

        if transporte in ("http", "streamable_http", "streamable-http"):
            from mcp.client import streamable_http as sh

            url = str(cfg.get("url") or "").strip()
            if not url:
                raise ValueError("Servidor MCP Streamable HTTP requer o campo 'url'.")
            client_fn = getattr(sh, "streamable_http_client", None) or getattr(sh, "streamablehttp_client", None)
            if client_fn is None:
                raise RuntimeError("Transporte Streamable HTTP indisponível nesta versão do SDK mcp.")
            async with client_fn(url) as streams:
                read_stream, write_stream = streams[0], streams[1]
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    return await operacao(session)

        raise ValueError(f"Transporte MCP não suportado: '{transporte}'. Use 'stdio' ou 'http'.")

    async def descobrir_ferramentas_async(self, servidor: str | None = None) -> dict[str, list[dict]]:
        if not mcp_habilitado(self.prefs_path):
            return {}
        if not sdk_mcp_disponivel():
            raise RuntimeError("SDK 'mcp' não instalado. Instale com: uv pip install mcp")
        alvos = [self._obter_servidor(servidor)] if servidor else [
            c for c in carregar_config_mcp(self.prefs_path) if c.get("enabled", True)
        ]
        mapa = {}
        for cfg in alvos:
            async def _listar(session):
                resp = await session.list_tools()
                tools = getattr(resp, "tools", resp) or []
                return [
                    {
                        "name": getattr(t, "name", ""),
                        "description": getattr(t, "description", "") or "",
                        "inputSchema": getattr(t, "inputSchema", None) or {},
                    }
                    for t in tools
                ]

            mapa[cfg["name"]] = await self._executar_em_sessao(cfg, _listar)
        return mapa

    async def chamar_ferramenta_async(self, servidor: str, ferramenta: str, argumentos: dict[str, Any] | None = None):
        if not mcp_habilitado(self.prefs_path):
            raise RuntimeError("Nenhum servidor MCP habilitado em preferencias.json.")
        if not sdk_mcp_disponivel():
            raise RuntimeError("SDK 'mcp' não instalado. Instale com: uv pip install mcp")
        cfg = self._obter_servidor(servidor)

        async def _chamar(session):
            res = await session.call_tool(str(ferramenta), arguments=argumentos or {})
            itens = getattr(res, "content", None) or []
            partes = []
            for item in itens:
                txt = getattr(item, "text", None)
                partes.append(str(txt) if txt is not None else str(item))
            return {
                "ok": not bool(getattr(res, "isError", False)),
                "texto": "\n".join(partes).strip(),
                "raw": str(res)[:1000],
            }

        return await self._executar_em_sessao(cfg, _chamar)

    def descobrir_ferramentas(self, servidor: str | None = None) -> dict[str, list[dict]]:
        if not mcp_habilitado(self.prefs_path):
            return {}
        return asyncio.run(self.descobrir_ferramentas_async(servidor=servidor))

    def chamar_ferramenta(self, servidor: str, ferramenta: str, argumentos: dict[str, Any] | None = None):
        return asyncio.run(self.chamar_ferramenta_async(servidor, ferramenta, argumentos))

"""Diagnóstico rápido do Cérebro J.A.R.V.I.S. — SEM expor segredos do .env.

Chama o fluxo real de `Cerebro` / `core/brain_pool.py` / `main.py` e reporta o ERRO EXATO
na Onda 1 (NVIDIA NIM nemotron-3.5-super-vl-120b-a12b, com tools/function calling)
e na Onda 2 (Groq / OpenRouter): status HTTP, exceção, erro de schema de `tools`,
timeout e tamanho estimado do payload.

Uso: .\\.venv\\Scripts\\python.exe tools/diagnosticar_cerebro.py
"""
from __future__ import annotations

import json
import os
import sys
import time

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(TOOLS_DIR)
for _p in (PROJECT_ROOT, TOOLS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def mascarar(valor):
    """Retorna apenas o tipo/tamanho do segredo; nunca imprime substring do valor real."""
    if not valor:
        return "<não configurado>"
    v = str(valor).strip()
    return f"*** ({len(v)} chars)"


FERRAMENTA_TESTE = {
    "type": "function",
    "function": {
        "name": "diagnosticar_eco",
        "description": "Repete de volta o texto recebido (apenas para diagnóstico).",
        "parameters": {
            "type": "object",
            "properties": {"texto": {"type": "string"}},
            "required": ["texto"],
        },
    },
}

MSG_TESTE = "Diga apenas: olá, diagnóstico de conexão."
PERGUNTA_FILA = "qual é a capital do Brasil?"


def tentar_importar():
    try:
        from main import Cerebro  # noqa: F401
        from core.brain_pool import (  # noqa: F401
            PROVEDORES_POOL,
            extrair_chaves_provedor,
            ordenar_candidatos_por_saude,
        )
        return True, None
    except Exception as exc:  # dependências GUI/faltando no ambiente
        return False, exc


def payload_bytes(args):
    return len(json.dumps(args, ensure_ascii=False).encode("utf-8"))


def chamar_provedor(cliente, nome, modelo):
    """Chamada real ao provedor (OpenAI-compatible) com tools; captura erro exato."""
    args = {
        "model": modelo,
        "messages": [{"role": "user", "content": MSG_TESTE}],
        "tools": [FERRAMENTA_TESTE],
        "tool_choice": "auto",
        "max_tokens": 60,
    }
    try:
        args["timeout"] = 25
    except Exception:
        pass
    pb = payload_bytes(args)
    t0 = time.perf_counter()
    try:
        resp = cliente.chat.completions.create(**args)
        dt = (time.perf_counter() - t0) * 1000.0
        conteudo = ""
        tool_calls = []
        if resp and getattr(resp, "choices", None):
            msg = resp.choices[0].message
            conteudo = (msg.content or "")[:200]
            tool_calls = [tc.function.name for tc in (msg.tool_calls or [])]
        usage = getattr(resp, "usage", None)
        return {
            "ok": True,
            "ms": round(dt, 1),
            "payload_bytes": pb,
            "preview": conteudo,
            "tool_calls": tool_calls,
            "usage": str(usage) if usage else None,
        }
    except Exception as exc:
        dt = (time.perf_counter() - t0) * 1000.0
        info = {
            "ok": False,
            "ms": round(dt, 1),
            "payload_bytes": pb,
            "excecao": type(exc).__name__,
            "detalhe": str(exc)[:600],
        }
        for attr in ("status_code", "code", "request_id", "body"):
            if hasattr(exc, attr):
                info[attr] = str(getattr(exc, attr))[:400]
        resp = getattr(exc, "response", None)
        if resp is not None:
            info["resposta_http_status"] = getattr(resp, "status_code", None)
            info["resposta_http_texto"] = str(getattr(resp, "text", ""))[:300]
        return info


def main():
    ok_import, exc = tentar_importar()
    print("=" * 70)
    print("DIAGNÓSTICO DO CÉREBRO J.A.R.V.I.S.")
    print("=" * 70)
    if not ok_import:
        print(f"\n[FALHA] Não foi possível importar Cerebro/brain_pool: {type(exc).__name__}: {exc}")
        print("Verifique as dependências (webview, keyboard, openai, pywin32) e o .venv.")
        return 1

    from main import Cerebro
    from core.brain_pool import (
        PROVEDORES_POOL,
        extrair_chaves_provedor,
        ordenar_candidatos_por_saude,
    )

    print("\n[1] Provedores no catálogo (brain_pool.PROVEDORES_POOL):")
    for p in sorted(PROVEDORES_POOL):
        print(f"  - {p}")

    try:
        cerebro = Cerebro(provedor_preferido="NVIDIA")
    except Exception as exc:
        print(f"\n[FALHA] Instanciar Cerebro(): {type(exc).__name__}: {exc}")
        return 1

    print("\n[2] Chaves configuradas (máscara; valores completos nunca são impressos):")
    for provedor in ("NVIDIA", "Groq", "OpenRouter", "Ollama", "Gemini", "Mistral"):
        try:
            chaves = extrair_chaves_provedor(provedor)
        except Exception as exc:
            chaves = f"<erro ao extrair: {type(exc).__name__}>"
        if isinstance(chaves, dict):
            chaves = {k: mascarar(v) for k, v in chaves.items()}
        else:
            chaves = [mascarar(c) for c in chaves]
        print(f"  - {provedor}: {chaves}")

    print(f"\n[3] Fila escolhida por _escolher_fila() para '{PERGUNTA_FILA}':")
    try:
        fila = cerebro._escolher_fila(PERGUNTA_FILA)
        for i, item in enumerate(fila, 1):
            print(f"  {i}. {item}")
    except Exception as exc:
        print(f"  [ERRO] _escolher_fila(): {type(exc).__name__}: {exc}")

    def _chamar(nome):
        modelo_env = {"NVIDIA": "NVIDIA_MODEL", "Groq": "GROQ_MODEL", "OpenRouter": "OPENROUTER_MODEL"}
        modelo_default = {
            "NVIDIA": "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "Groq": "qwen/qwen3-8b-32768",
            "OpenRouter": "openrouter/auto",
        }
        modelo = os.getenv(modelo_env[nome], modelo_default[nome])
        cliente = cerebro.cliente(nome)
        if cliente is None:
            return {"ok": False, "skipped": True, "motivo": f"cliente {nome} não criado (chave ausente ou provedor indisponível)"}
        return chamar_provedor(cliente, nome, modelo)

    print("\n[4] ONDA 1 — NVIDIA NIM (nemotron-3.5-super-vl-120b-a12b) com tools/function calling:")
    r1 = _chamar("NVIDIA")
    print(json.dumps(r1, ensure_ascii=False, indent=2)[:2200])

    print("\n[5] ONDA 2 — Groq:")
    rg = _chamar("Groq")
    print(json.dumps(rg, ensure_ascii=False, indent=2)[:2200])

    print("\n[6] ONDA 2 — OpenRouter:")
    ro = _chamar("OpenRouter")
    print(json.dumps(ro, ensure_ascii=False, indent=2)[:2200])

    print("\n[7] Fluxo completo Cerebro.responder() (executor falso, sem executar ferramentas reais):")
    def executar_fake(nome, args):
        return f"[diagnóstico] {nome} não executada (modo apenas-leitura)."

    try:
        t0 = time.perf_counter()
        resposta, origem = cerebro.responder(PERGUNTA_FILA, executar_fake)
        dt = (time.perf_counter() - t0) * 1000.0
        print(f"  origem={origem} ms={round(dt, 1)} resposta={repr(str(resposta)[:300])}")
    except Exception as exc:
        print(f"  [ERRO] responder(): {type(exc).__name__}: {exc}")

    print("\n[8] Ordem por saúde da fila obtida (ordenar_candidatos_por_saude):")
    try:
        fila = cerebro._escolher_fila(PERGUNTA_FILA)
        ordenada = ordenar_candidatos_por_saude(list(fila))
        for i, item in enumerate(ordenada, 1):
            print(f"  {i}. {item}")
    except Exception as exc:
        print(f"  [ERRO] {type(exc).__name__}: {exc}")

    print("\n" + "=" * 70)
    print("FIM DO DIAGNÓSTICO (nenhum segredo do .env foi impresso acima).")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())

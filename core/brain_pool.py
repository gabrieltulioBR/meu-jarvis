"""Pool agnóstico multi-provedor e multi-modelo (0 dependências extras): nunca deixa o J.A.R.V.I.S. sem cérebro."""
import json
import os
from pathlib import Path
import re
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / ".env"

# Catálogo oficial de provedores OpenAI-compatible (incluindo tiers gratuitos do GitHub Models, Groq, NVIDIA, Cerebras, SambaNova, OpenRouter, Gemini, Mistral e Ollama offline)
PROVEDORES_POOL = {
    "Groq": {
        "env_key": "GROQ_API_KEY",
        "env_keys": "GROQ_API_KEYS",
        "pref_key": "groq",
        "env_url": "GROQ_BASE_URL",
        "url": "https://api.groq.com/openai/v1",
        "timeout": 14,
        "modelos_chat": ("qwen/qwen3.8-27b", "openai/gpt-oss-120b", "openai/gpt-oss-20b"),
        "modelos_visao": (),
        "env_model": "GROQ_MODEL",
        "env_vision": "GROQ_VISION_MODEL",
    },
    "GitHubModels": {
        "env_key": "GITHUB_TOKEN",
        "env_keys": "GITHUB_TOKENS",
        "pref_key": "github_models",
        "env_url": "GITHUB_MODELS_BASE_URL",
        "url": "https://models.github.ai/inference",
        "timeout": 20,
        "modelos_chat": ("xai/grok-3-mini", "openai/gpt-4.1-mini", "xai/grok-3", "deepseek/DeepSeek-R1"),
        "modelos_visao": ("openai/gpt-4.1-mini", "openai/gpt-4.1"),
        "env_model": "GITHUB_MODELS_MODEL",
        "env_vision": "GITHUB_MODELS_VISION_MODEL",
    },
    "NVIDIA": {
        "env_key": "NVIDIA_API_KEY",
        "env_key_alt": "NIM_API_KEY",
        "env_keys": "NVIDIA_API_KEYS",
        "pref_key": "nvidia",
        "env_url": "NVIDIA_BASE_URL",
        "url": "https://integrate.api.nvidia.com/v1",
        "timeout": 15,
        "modelos_chat": (
            "nvidia/nemotron-3-ultra-550b-a55b",
            "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "nvidia/nemotron-3.5-lightning-30b-a3b",
        ),
        "modelos_visao": ("nvidia/nemotron-3.5-super-vl-120b-a12b",),
        "env_model": "NVIDIA_MODEL",
        "env_vision": "NVIDIA_VISION_MODEL",
    },
    "Cerebras": {
        "env_key": "CEREBRAS_API_KEY",
        "env_keys": "CEREBRAS_API_KEYS",
        "pref_key": "cerebras",
        "env_url": "CEREBRAS_BASE_URL",
        "url": "https://api.cerebras.ai/v1",
        "timeout": 14,
        "modelos_chat": ("qwen-3-32b", "llama-3.3-70b", "llama3.1-8b"),
        "modelos_visao": (),
        "env_model": "CEREBRAS_MODEL",
        "env_vision": "CEREBRAS_VISION_MODEL",
    },
    "SambaNova": {
        "env_key": "SAMBANOVA_API_KEY",
        "env_keys": "SAMBANOVA_API_KEYS",
        "pref_key": "sambanova",
        "env_url": "SAMBANOVA_BASE_URL",
        "url": "https://api.sambanova.ai/v1",
        "timeout": 16,
        "modelos_chat": ("Meta-Llama-3.3-70B-Instruct", "DeepSeek-V3-0324"),
        "modelos_visao": ("Llama-4-Maverick-17B-128E-Instruct",),
        "env_model": "SAMBANOVA_MODEL",
        "env_vision": "SAMBANOVA_VISION_MODEL",
    },
    "Gemini": {
        "env_key": "GEMINI_API_KEY",
        "env_keys": "GEMINI_API_KEYS",
        "pref_key": "gemini",
        "env_url": "GEMINI_BASE_URL",
        "url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "timeout": 20,
        "modelos_chat": ("gemini-2.5-flash", "gemini-2.5-flash-lite"),
        "modelos_visao": ("gemini-2.5-flash",),
        "env_model": "GEMINI_MODEL",
        "env_vision": "GEMINI_VISION_MODEL",
    },
    "Grok": {
        "env_key": "XAI_API_KEY",
        "env_keys": "XAI_API_KEYS",
        "pref_key": "grok",
        "env_url": "XAI_BASE_URL",
        "url": "https://api.x.ai/v1",
        "timeout": 18,
        "modelos_chat": ("grok-3-mini", "grok-3"),
        "modelos_visao": ("grok-2-vision-1212",),
        "env_model": "XAI_MODEL",
        "env_vision": "XAI_VISION_MODEL",
    },
    "OpenRouter": {
        "env_key": "OPENROUTER_API_KEY",
        "env_keys": "OPENROUTER_API_KEYS",
        "pref_key": "openrouter",
        "env_url": "OPENROUTER_BASE_URL",
        "url": "https://openrouter.ai/api/v1",
        "timeout": 22,
        "modelos_chat": ("nvidia/nemotron-3-ultra-550b-a55b:free", "openrouter/free", "qwen/qwen3-coder:free", "meta-llama/llama-3.3-70b-instruct:free"),
        "modelos_visao": ("openrouter/free",),
        "env_model": "OPENROUTER_MODEL",
        "env_vision": "OPENROUTER_VISION_MODEL",
    },
    "Mistral": {
        "env_key": "MISTRAL_API_KEY",
        "env_keys": "MISTRAL_API_KEYS",
        "pref_key": "mistral",
        "env_url": "MISTRAL_BASE_URL",
        "url": "https://api.mistral.ai/v1",
        "timeout": 18,
        "modelos_chat": ("mistral-small-latest", "codestral-latest"),
        "modelos_visao": ("pixtral-12b-2409",),
        "env_model": "MISTRAL_MODEL",
        "env_vision": "MISTRAL_VISION_MODEL",
    },
    "OpenAI": {
        "env_key": "OPENAI_API_KEY",
        "env_keys": "OPENAI_API_KEYS",
        "pref_key": "openai",
        "env_url": "OPENAI_BASE_URL",
        "url": "https://api.openai.com/v1",
        "timeout": 20,
        "modelos_chat": ("gpt-4o-mini", "gpt-4.1-mini"),
        "modelos_visao": ("gpt-4o-mini",),
        "env_model": "OPENAI_MODEL",
        "env_vision": "OPENAI_VISION_MODEL",
    },
    "Ollama": {
        "env_key": "",
        "env_keys": "",
        "pref_key": "ollama",
        "env_url": "OLLAMA_BASE_URL",
        "url": "http://127.0.0.1:11434/v1",
        "timeout": 28,
        "modelos_chat": ("qwen3:1.7b", "llama3.2:1b", "qwen2.5:3b"),
        "modelos_visao": (),
        "env_model": "OLLAMA_MODEL",
        "env_vision": "",
    },
}

_THINK_RE = re.compile(r"<think>[\s\S]*?</think>", re.I)
_OLLAMA_CACHE = {"ts": 0.0, "modelos": []}


def limpar_pensamento_interno(texto) -> str:
    """Remove blocos <think>...</think> de modelos raciocinadores (Qwen3/DeepSeek/Nemotron) preservando só a resposta."""
    s = str(texto or "")
    s = _THINK_RE.sub("", s)
    # Remove caso o modelo corte antes de fechar </think>
    if "<think>" in s.lower() and "</think>" not in s.lower():
        s = re.sub(r"<think>[\s\S]*$", "", s, flags=re.I)
    return s.strip()


def extrair_chaves_provedor(nome: str, prefs: dict | None = None) -> list[str]:
    """Coleta 1 ou várias chaves (separadas por vírgula em *_API_KEYS ou *_API_KEY) com fallback em preferencias.json."""
    meta = PROVEDORES_POOL.get(nome)
    if not meta:
        return []
    if nome == "Ollama":
        return ["ollama"]

    brutos = []
    if meta.get("env_keys"):
        v_multi = os.getenv(meta["env_keys"], "").strip()
        if v_multi:
            brutos.extend(p.strip() for p in v_multi.split(",") if p.strip())
    if meta.get("env_key"):
        v_one = os.getenv(meta["env_key"], "").strip()
        if v_one:
            brutos.extend(p.strip() for p in v_one.split(",") if p.strip())
    if meta.get("env_key_alt"):
        v_alt = os.getenv(meta["env_key_alt"], "").strip()
        if v_alt:
            brutos.extend(p.strip() for p in v_alt.split(",") if p.strip())
    if nome == "GitHubModels":
        v_alt = os.getenv("GITHUB_MODELS_TOKEN", "").strip()
        if v_alt:
            brutos.append(v_alt)

    if isinstance(prefs, dict):
        api_keys = prefs.get("api_keys") if isinstance(prefs.get("api_keys"), dict) else {}
        provs = prefs.get("provedores") if isinstance(prefs.get("provedores"), dict) else {}
        cfg_p = provs.get(nome) or provs.get(meta["pref_key"]) or {}
        if isinstance(cfg_p, dict) and cfg_p.get("api_key"):
            brutos.append(str(cfg_p["api_key"]).strip())
        for k in (meta["env_key"], meta["pref_key"], nome):
            if k and api_keys.get(k):
                brutos.append(str(api_keys[k]).strip())

    unicas = []
    for k in brutos:
        if k and k not in unicas:
            unicas.append(k)
    return unicas


def _raiz_ollama(base_url="http://127.0.0.1:11434/v1") -> str:
    return re.sub(r"/v1/?$", "", str(base_url or "http://127.0.0.1:11434").strip()).rstrip("/")


def modelos_quentes_ollama(base_url="http://127.0.0.1:11434/v1") -> list[str]:
    """Retorna os modelos já carregados na RAM do Ollama (/api/ps) para evitar cold-load e swap."""
    raiz = _raiz_ollama(base_url)
    try:
        req = urllib.request.Request(f"{raiz}/api/ps", method="GET")
        with urllib.request.urlopen(req, timeout=0.35) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        return [str(m.get("name") or "").strip() for m in (data.get("models") or []) if m.get("name")]
    except Exception:
        return []


def descarregar_ollama_ram(base_url="http://127.0.0.1:11434/v1") -> list[str]:
    """Descarrega modelos ociosos do Ollama da RAM (keep_alive=0) para preservar o orçamento de 8 GB."""
    raiz = _raiz_ollama(base_url)
    liberados = []
    for mod in modelos_quentes_ollama(raiz):
        try:
            body = json.dumps({"model": mod, "messages": [], "keep_alive": 0}).encode("utf-8")
            req = urllib.request.Request(
                f"{raiz}/api/chat", data=body, headers={"Content-Type": "application/json"}, method="POST"
            )
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                resp.read()
            liberados.append(mod)
        except Exception:
            pass
    return liberados


_OLLAMA_START = {"ts": 0.0}


def garantir_ollama_servidor(base_url="http://127.0.0.1:11434/v1", espera_s: float = 8.0) -> bool:
    """Sobe `ollama serve` SOB DEMANDA (só no fallback offline), com modelos em J:\\IA\\ollama_models.

    Nunca é chamado com internet: a fila online não tem Ollama. Cooldown de 60 s entre
    tentativas para não martelar o disco se o Ollama não estiver instalado.
    """
    import shutil
    import subprocess

    raiz = _raiz_ollama(base_url)
    try:
        with urllib.request.urlopen(f"{raiz}/api/version", timeout=0.35) as resp:
            resp.read()
        return True
    except Exception:
        pass
    agora = time.monotonic()
    if _OLLAMA_START["ts"] and agora - _OLLAMA_START["ts"] < 60.0:
        return False
    _OLLAMA_START["ts"] = agora
    exe = shutil.which("ollama") or os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
    if not os.path.exists(exe):
        return False
    env = dict(os.environ)
    env.setdefault("OLLAMA_MODELS", r"J:\IA\ollama_models")
    env.setdefault("OLLAMA_KEEP_ALIVE", "90s")
    try:
        subprocess.Popen(
            [exe, "serve"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError:
        return False
    limite = time.monotonic() + float(espera_s)
    while time.monotonic() < limite:
        try:
            with urllib.request.urlopen(f"{raiz}/api/version", timeout=0.5) as resp:
                resp.read()
            return True
        except Exception:
            time.sleep(0.4)
    return False


def _ram_total_gb() -> float:
    try:
        import psutil

        return psutil.virtual_memory().total / (1024 ** 3)
    except Exception:
        return 8.0


def _ram_livre_mb_pool() -> float:
    try:
        import psutil

        return psutil.virtual_memory().available / (1024 ** 2)
    except Exception:
        return 2048.0


def descobrir_modelos_ollama(base_url="http://127.0.0.1:11434/v1", ttl_s=30.0) -> list[str]:
    """Consulta /api/tags e /api/ps do Ollama local priorizando modelo já quente na RAM e modelos leves em PCs <= 8 GB."""
    agora = time.monotonic()
    if _OLLAMA_CACHE["ts"] > 0.0 and (agora - _OLLAMA_CACHE["ts"]) < float(ttl_s):
        return list(_OLLAMA_CACHE["modelos"])
    raiz = _raiz_ollama(base_url)
    try:
        req = urllib.request.Request(f"{raiz}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=0.35) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        itens = [m for m in (data.get("models") or []) if m.get("name")]
        nomes = [str(m.get("name") or "").strip() for m in itens]
        tamanhos_gb = {
            str(m.get("name") or "").strip(): (float(m.get("size") or 0) / (1024 ** 3))
            for m in itens
        }
        quentes = set(modelos_quentes_ollama(raiz))
        pouca_ram = _ram_total_gb() <= 9.5

        def _prioridade_local(n: str) -> tuple[int, int, str]:
            low = n.lower()
            eh_quente = 0 if n in quentes else 1
            if pouca_ram:
                # Em máquinas de 8 GB RAM: qwen3:1.7b (~1.35GB, 15 tok/s) > 1b-2b > 3b (~2.5GB) > maiores
                if "qwen3:1.7b" in low or "qwen3:1.5b" in low:
                    rank = 0
                elif any(t in low for t in (":1.7b", ":1.5b", ":2b", "qwen2.5:1.5b")):
                    rank = 1
                elif ":1b" in low:
                    rank = 2
                elif ":3b" in low or tamanhos_gb.get(n, 0.0) <= 2.3:
                    rank = 3
                else:
                    rank = 4
            else:
                if "qwen3" in low or "qwen2.5:3b" in low:
                    rank = 0
                elif any(t in low for t in (":3b", ":4b", ":7b", ":8b")):
                    rank = 1
                else:
                    rank = 2
            return (eh_quente, rank, low)

        nomes.sort(key=_prioridade_local)
        _OLLAMA_CACHE["ts"] = agora
        _OLLAMA_CACHE["modelos"] = nomes
        return list(nomes)
    except Exception:
        _OLLAMA_CACHE["ts"] = agora
        _OLLAMA_CACHE["modelos"] = []
    return []


def montar_mensagens_ollama_compactas(mensagens: list[dict], tools_nomes: list[str] | None = None, usar_tools_nativas: bool = True) -> list[dict]:
    """Reduz prompt e histórico para modelos locais 1B-3B em CPU (< 2s de prefill) mantendo identidade J.A.R.V.I.S."""
    sys_bruto = str((mensagens[0] if mensagens else {}).get("content") or "")
    # Extrai somente fatos/memória úteis sem despejar 5.500 chars de instruções cloud no modelo local
    blocos_mem = []
    for marcador in ("[FATOS DO USUÁRIO]", "[MEMÓRIAS RELEVANTES]", "[AMBIENTE ATUAL]"):
        idx = sys_bruto.find(marcador)
        if idx >= 0:
            trecho = sys_bruto[idx : idx + 380].split("\n\n")[0].strip()
            if trecho:
                blocos_mem.append(trecho)
    mem_txt = ("\n" + "\n".join(blocos_mem)) if blocos_mem else ""
    dica_tools = ""
    if not usar_tools_nativas and tools_nomes:
        dica_tools = (
            "\nSe precisar executar uma ferramenta local ("
            + ", ".join(tools_nomes)
            + '), responda APENAS um bloco ```json\n{"tool": "nome", "args": {}}\n```.'
        )
    sys_compacto = (
        "Você é J.A.R.V.I.S., assistente pessoal direto, perspicaz e natural de Gabriel (modo local offline). "
        "Responda sempre em português do Brasil claro, conciso e sem clichês robóticos. "
        "Use ferramentas locais quando precisar agir no PC; nunca invente ações que não executou."
        + mem_txt
        + dica_tools
    )
    resto = []
    total_chars = 0
    for m in reversed(mensagens[1:]):
        role = m.get("role")
        if role not in ("user", "assistant", "tool"):
            continue
        conteudo = m.get("content")
        if isinstance(conteudo, list):
            conteudo = " ".join(
                str(p.get("text") or "") for p in conteudo if isinstance(p, dict) and p.get("type") == "text"
            )
        txt = str(conteudo or "").strip()
        if not txt and not m.get("tool_calls"):
            continue
        txt_cut = txt[:900]
        if total_chars + len(txt_cut) > 2600 and resto:
            break
        item = {"role": role, "content": txt_cut}
        if m.get("tool_calls"):
            item["tool_calls"] = m["tool_calls"]
        resto.append(item)
        total_chars += len(txt_cut)
        if len(resto) >= 6:
            break
    resto.reverse()
    return [{"role": "system", "content": sys_compacto}, *resto]


def chamar_ollama_nativo(
    modelo: str,
    mensagens: list[dict],
    base_url: str = "http://127.0.0.1:11434/v1",
    tools: list[dict] | None = None,
    max_tokens: int = 512,
    temperature: float = 0.35,
    timeout: float = 28.0,
    keep_alive: str = "90s",
    num_ctx: int = 4096,
):
    """Chama /api/chat nativo do Ollama com think=False (essencial para Qwen3!), keep_alive curto e tool-calling nativo."""
    from types import SimpleNamespace as _NS

    raiz = _raiz_ollama(base_url)
    # Guarda de RAM: evita travar o Windows tentando cold-load de modelo 3B+ com < 450 MB livres
    quentes = set(modelos_quentes_ollama(raiz))
    if modelo not in quentes and _ram_livre_mb_pool() < 450.0 and any(t in modelo.lower() for t in (":3b", ":4b", ":7b", ":8b")):
        raise RuntimeError(f"RAM livre insuficiente para carregar {modelo} localmente")

    # Converte mensagens (Ollama /api/chat espera arguments como dict em tool_calls do assistant)
    msgs_api = []
    for m in mensagens:
        item = {"role": m.get("role", "user"), "content": str(m.get("content") or "")}
        if m.get("tool_calls"):
            tcs_fmt = []
            for tc in m["tool_calls"]:
                fn = tc.get("function") or {}
                raw_a = fn.get("arguments", {})
                if isinstance(raw_a, str):
                    try:
                        raw_a = json.loads(raw_a)
                    except ValueError:
                        raw_a = {}
                tcs_fmt.append({"function": {"name": fn.get("name", ""), "arguments": raw_a if isinstance(raw_a, dict) else {}}})
            item["tool_calls"] = tcs_fmt
        msgs_api.append(item)

    payload = {
        "model": modelo,
        "messages": msgs_api,
        "stream": False,
        "think": False,
        "keep_alive": os.getenv("OLLAMA_KEEP_ALIVE", keep_alive),
        "options": {
            "num_ctx": int(os.getenv("OLLAMA_NUM_CTX", str(num_ctx))),
            "num_predict": int(min(max(128, max_tokens), 900)),
            "temperature": float(temperature),
            "num_thread": max(2, min(6, (os.cpu_count() or 4) - 2)),
        },
    }
    if tools:
        payload["tools"] = tools

    req = urllib.request.Request(
        f"{raiz}/api/chat",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=float(timeout)) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="ignore"))

    msg_d = data.get("message") or {}
    tcs_out = []
    for idx, tc in enumerate(msg_d.get("tool_calls") or []):
        fn = tc.get("function") or {}
        nome_fn = str(fn.get("name") or "").strip()
        args_fn = fn.get("arguments")
        if isinstance(args_fn, dict):
            args_str = json.dumps(args_fn, ensure_ascii=False)
        else:
            args_str = str(args_fn or "{}")
        if nome_fn:
            tcs_out.append(
                _NS(
                    id=str(tc.get("id") or f"ollama_call_{idx}"),
                    type="function",
                    function=_NS(name=nome_fn, arguments=args_str),
                )
            )
    return _NS(
        content=str(msg_d.get("content") or ""),
        tool_calls=tcs_out or None,
    )


def extrair_tool_call_texto(conteudo: str, nomes_permitidos: set[str]) -> list[tuple[str, dict]]:
    """Permite que modelos sem function-calling nativo (ex.: Ollama local) também executem ferramentas via bloco JSON."""
    txt = str(conteudo or "").strip()
    if not txt or "{" not in txt:
        return []
    achados = []
    for bloco in re.findall(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", txt, flags=re.I):
        try:
            obj = json.loads(bloco)
        except ValueError:
            continue
        if isinstance(obj, dict):
            fn = str(obj.get("tool") or obj.get("ferramenta") or obj.get("name") or "").strip()
            args = obj.get("args") or obj.get("arguments") or obj.get("parametros") or {}
            if fn in nomes_permitidos and isinstance(args, dict):
                achados.append((fn, args))
    return achados


def salvar_chave_provedor_env(provedor: str, chave: str, env_path=None) -> dict:
    """Salva/atualiza com segurança a chave de um provedor no .env e em os.environ (nunca exibe a chave completa)."""
    nome = str(provedor or "").strip()
    meta = PROVEDORES_POOL.get(nome)
    if not meta or not meta.get("env_key"):
        return {"ok": False, "mensagem": f"Provedor desconhecido: {nome}"}
    val = str(chave or "").strip()
    if len(val) < 8:
        return {"ok": False, "mensagem": "Chave muito curta ou vazia."}
    var = meta["env_key"]
    caminho = Path(env_path) if env_path else ENV_PATH
    linhas = caminho.read_text("utf-8").splitlines() if caminho.is_file() else []
    nova_linha = f"{var}={val}"
    atualizou = False
    novas = []
    for ln in linhas:
        if ln.strip().startswith(f"{var}="):
            novas.append(nova_linha)
            atualizou = True
        else:
            novas.append(ln)
    if not atualizou:
        novas.append(nova_linha)
    caminho.write_text("\n".join(novas).rstrip() + "\n", encoding="utf-8")
    os.environ[var] = val
    return {"ok": True, "provedor": nome, "mensagem": f"Acesso configurado no pool cognitivo ({nome})."}


_OPENROUTER_FREE_CACHE_PATH = ROOT / "logs" / "openrouter_free_cache.json"
_OPENROUTER_FREE_MEM: dict = {"ts": 0.0, "chat": [], "visao": []}
_MODEL_HEALTH: dict[tuple[str, str], dict] = {}


def _preco_eh_zero(val) -> bool:
    s = str(val if val is not None else "").strip()
    if not s:
        return False
    try:
        return float(s) == 0.0
    except ValueError:
        return False


def _eh_modelo_openrouter_gratuito(item: dict) -> bool:
    """Confirma explicitamente custo zero (prompt == '0' e completion == '0') em metadados da API OpenRouter."""
    if not isinstance(item, dict) or not item.get("id"):
        return False
    pricing = item.get("pricing")
    if not isinstance(pricing, dict):
        return False
    return _preco_eh_zero(pricing.get("prompt")) and _preco_eh_zero(pricing.get("completion"))


def _modelo_openrouter_suporta_visao(item: dict) -> bool:
    arch = item.get("architecture") if isinstance(item.get("architecture"), dict) else {}
    in_mods = arch.get("input_modalities") or []
    if isinstance(in_mods, list) and any(str(m).lower() == "image" for m in in_mods):
        return True
    mod_txt = str(arch.get("modality") or "").lower()
    return "image" in mod_txt


def _ler_cache_openrouter_disco(cache_path: Path, ttl_s: float) -> dict | None:
    try:
        if not cache_path.is_file():
            return None
        dados = json.loads(cache_path.read_text("utf-8"))
        ts_wall = float(dados.get("saved_at") or 0.0)
        if (time.time() - ts_wall) < float(ttl_s) and isinstance(dados.get("chat"), list):
            return dados
    except Exception:
        pass
    return None


def _salvar_cache_openrouter_disco(cache_path: Path, chat: list[str], visao: list[str]):
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(
            json.dumps({"saved_at": time.time(), "chat": chat, "visao": visao}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass


def descobrir_modelos_openrouter_free(
    usar_visao: bool = False,
    ttl_s: float = 900.0,
    cache_path: Path | None = None,
    limite: int = 6,
) -> list[str]:
    """Descobre modelos gratuitos reais (prompt=='0' e completion=='0') no OpenRouter com cache leve de 15 min."""
    agora = time.monotonic()
    chave_tipo = "visao" if usar_visao else "chat"
    if _OPENROUTER_FREE_MEM["ts"] > 0.0 and (agora - _OPENROUTER_FREE_MEM["ts"]) < float(ttl_s):
        return list(_OPENROUTER_FREE_MEM[chave_tipo])[: int(limite)]

    arq_cache = Path(cache_path) if cache_path else _OPENROUTER_FREE_CACHE_PATH
    disco = _ler_cache_openrouter_disco(arq_cache, ttl_s)
    if disco is not None:
        _OPENROUTER_FREE_MEM["ts"] = agora
        _OPENROUTER_FREE_MEM["chat"] = list(disco.get("chat") or [])
        _OPENROUTER_FREE_MEM["visao"] = list(disco.get("visao") or [])
        return list(_OPENROUTER_FREE_MEM[chave_tipo])[: int(limite)]

    padrao_chat = list(PROVEDORES_POOL["OpenRouter"]["modelos_chat"])
    padrao_vis = list(PROVEDORES_POOL["OpenRouter"]["modelos_visao"])
    try:
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/models",
            headers={"User-Agent": "meu-jarvis/3.1", "Accept": "application/json"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
        itens = payload.get("data") if isinstance(payload, dict) else []
        gratuitos = [m for m in (itens or []) if _eh_modelo_openrouter_gratuito(m)]

        def _score_or(m: dict) -> tuple[int, int, str]:
            params = m.get("supported_parameters") or []
            tem_tools = 1 if (isinstance(params, list) and "tools" in params) else 0
            ctx = int(m.get("context_length") or 0)
            mid = str(m.get("id") or "")
            return (-tem_tools, -min(ctx, 262144), mid)

        gratuitos.sort(key=_score_or)
        chat_ids = [str(m["id"]).strip() for m in gratuitos if m.get("id")][: max(6, int(limite))]
        vis_ids = [str(m["id"]).strip() for m in gratuitos if m.get("id") and _modelo_openrouter_suporta_visao(m)][: max(4, int(limite))]
        if not chat_ids:
            chat_ids = padrao_chat
        if not vis_ids:
            vis_ids = padrao_vis
        _OPENROUTER_FREE_MEM.update({"ts": agora, "chat": chat_ids, "visao": vis_ids})
        _salvar_cache_openrouter_disco(arq_cache, chat_ids, vis_ids)
        return list(_OPENROUTER_FREE_MEM[chave_tipo])[: int(limite)]
    except Exception:
        _OPENROUTER_FREE_MEM.update({"ts": agora, "chat": padrao_chat, "visao": padrao_vis})
        return list(_OPENROUTER_FREE_MEM[chave_tipo])[: int(limite)]


def registrar_saude_modelo(provedor: str, modelo: str, ok: bool, latencia_ms: float | None = None, cooldown_s: float = 0.0):
    """Atualiza placar de saúde por (provedor, modelo): taxa de sucesso, latência EMA e cooldown."""
    chave = (str(provedor), str(modelo))
    st = _MODEL_HEALTH.setdefault(
        chave,
        {"ok": 0, "falhas": 0, "lat_ema": None, "cooldown_ate": 0.0},
    )
    if ok:
        st["ok"] += 1
        st["cooldown_ate"] = 0.0
        if latencia_ms is not None and latencia_ms > 0:
            ant = st["lat_ema"]
            st["lat_ema"] = float(latencia_ms) if ant is None else (ant * 0.65 + float(latencia_ms) * 0.35)
    else:
        st["falhas"] += 1
        if cooldown_s > 0:
            st["cooldown_ate"] = max(st["cooldown_ate"], time.monotonic() + float(cooldown_s))


def pontuacao_saude_modelo(provedor: str, modelo: str) -> float:
    """Retorna score [0..100] combinando confiabilidade e velocidade real do par (provedor, modelo)."""
    st = _MODEL_HEALTH.get((str(provedor), str(modelo)))
    if not st:
        return 75.0
    if time.monotonic() < float(st.get("cooldown_ate") or 0.0):
        return 0.0
    total = st["ok"] + st["falhas"]
    taxa = (st["ok"] + 1.0) / (total + 2.0)  # suavização de Laplace
    lat = st.get("lat_ema")
    penalidade_lat = 0.0 if lat is None else min(25.0, float(lat) / 400.0)
    return round(max(1.0, taxa * 100.0 - penalidade_lat), 2)


def ordenar_candidatos_por_saude(candidatos: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Ordenação estável que promove modelos saudáveis/rápidos e rebaixa modelos com falhas recentes."""
    ranqueados = sorted(
        enumerate(candidatos),
        key=lambda par: (-pontuacao_saude_modelo(par[1][0], par[1][1]), par[0]),
    )
    return [par[1] for par in ranqueados]


def resumir_saude_pool(prefs: dict | None = None) -> dict:
    """Resumo compacto e sem segredos da redundância do pool (online + offline Llama)."""
    ativos_online = []
    total_slots = 0
    for nome, meta in PROVEDORES_POOL.items():
        if nome == "Ollama":
            continue
        chaves = extrair_chaves_provedor(nome, prefs=prefs)
        if chaves:
            ativos_online.append(nome)
            total_slots += len(chaves) * max(1, len(meta.get("modelos_chat") or ()))
    ollama_modelos = descobrir_modelos_ollama()
    return {
        "provedores_online_ativos": len(ativos_online),
        "modelos_em_rotacao": total_slots,
        "offline_disponivel": bool(ollama_modelos),
        "offline_modelos_qtd": len(ollama_modelos),
        "chaves_configuradas": {
            nome: bool(extrair_chaves_provedor(nome, prefs=prefs))
            for nome in PROVEDORES_POOL
            if nome != "Ollama"
        },
    }

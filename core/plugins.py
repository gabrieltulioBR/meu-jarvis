"""Gerenciador de Plugins & Skills sob demanda do J.A.R.V.I.S. (instalação local, catálogo curado e download seguro via GitHub/HTTPS)."""
from pathlib import Path
import re
import shutil
import urllib.parse
import urllib.request

from core.connectivity import esta_online
from core.hooks import sanitizar_pii_e_segredos
from core.skills import SKILLS_DIR, SKILLS_PADRAO, criar_skill, garantir_skills_padrao, listar_skills

CATALOGO_PLUGINS = {
    "acesso-remoto-tailscale": {
        "titulo": "Acesso Remoto & Tailscale",
        "categoria": "Remoto",
        "descricao": "Controle remoto do PC pelo celular via LAN/Tailscale, prints ao vivo e segurança Bearer.",
        "gatilhos": "remoto, tailscale, celular, painel remoto, acessar pc de fora, print remoto",
        "instrucoes": (
            "# Plugin Acesso Remoto & Tailscale\n"
            "1. Oriente ou ative a ponte remota na aba Hub -> Remoto (protegida por JARVIS_REMOTE_TOKEN).\n"
            "2. Prefira o endereço Tailscale (100.x.y.z:8765/painel) para acessar fora de casa sem abrir portas no roteador.\n"
            "3. Use `obter_print_tela(anotar_elementos=True)` quando o usuário pedir para ver a tela remotamente.\n"
        ),
    },
    "excalidraw-diagramas": {
        "titulo": "Excalidraw Diagramas (MCP)",
        "categoria": "MCP",
        "descricao": "Cria diagramas de arquitetura, fluxogramas e mapas mentais via servidor Excalidraw MCP.",
        "gatilhos": "excalidraw, diagrama, fluxograma, arquitetura visual, desenhar fluxo",
        "instrucoes": (
            "# Plugin Excalidraw Diagramas\n"
            "1. Verifique se o servidor MCP `excalidraw` está ativo na aba Hub -> MCP.\n"
            "2. Estruture os blocos principais antes de desenhar para manter o diagrama limpo e legível.\n"
        ),
    },
    "google-workspace-cli": {
        "titulo": "Google Workspace (gws)",
        "categoria": "Produtividade",
        "descricao": "Integração com Gmail, Google Agenda, Drive e Planilhas via Google Workspace CLI.",
        "gatilhos": "gmail, agenda, google calendar, planilha, sheets, gws, compromissos",
        "instrucoes": (
            "# Plugin Google Workspace CLI\n"
            "1. Use `executar_google_workspace_cli(comando)` para consultar Agenda, Gmail, Drive ou Sheets.\n"
            "2. Nunca exponha tokens OAuth nem e-mails sensíveis completos sem necessidade.\n"
        ),
    },
    "monitor-remoto-pc": {
        "titulo": "Monitor Remoto do PC",
        "categoria": "Remoto",
        "descricao": "Diagnóstico contínuo sob demanda de CPU, RAM, disco, processos pesados e saúde do worker.",
        "gatilhos": "monitorar pc, travando, lento, memoria cheia, processos pesados, saude do pc",
        "instrucoes": (
            "# Plugin Monitor Remoto do PC\n"
            "1. Execute `diagnosticar_sistema()` para obter uso real de CPU, RAM, disco e top processos.\n"
            "2. Sugira ações seguras e objetivas para aliviar os 8 GB de RAM sem encerrar processos críticos do Windows.\n"
        ),
    },
    "automacao-git-deploy": {
        "titulo": "Git & GitHub Pro",
        "categoria": "Dev",
        "descricao": "Workflows seguros com Git e GitHub CLI (status, commits limpos, PRs e auditoria pré-push).",
        "gatilhos": "git, github, commit, pull request, pr, branch, deploy, push",
        "instrucoes": (
            "# Plugin Git & GitHub Pro\n"
            "1. Rode `auditar_codigo_seguranca` antes de qualquer push para impedir vazamento de chaves.\n"
            "2. Use `executar_git_gh` com subcomandos seguros e objetivos.\n"
        ),
    },
    "atas-reuniao-pro": {
        "titulo": "Atas & Reuniões Offline",
        "categoria": "Áudio",
        "descricao": "Transcreve gravações de reuniões offline (faster-whisper) e gera ata com ações e responsáveis.",
        "gatilhos": "ata de reuniao, ata, transcrever reuniao, gravacao reuniao, resumo reuniao",
        "instrucoes": (
            "# Plugin Atas & Reuniões Offline\n"
            "1. Use `transcrever_arquivo_audio(caminho, salvar_em_notas=True)` para transcrever 100% offline.\n"
            "2. Organize o resultado em: Decisões, Pendências e Próximos Passos, oferecendo gerar PDF ou salvar nas notas.\n"
        ),
    },
}


def _slug_seguro(nome: str) -> str:
    return re.sub(r"[^a-z0-9\-]+", "-", str(nome or "").strip().lower()).strip("-")


def listar_plugins_status(base_dir=None) -> dict:
    """Lista plugins do catálogo curado + skills já instaladas localmente (0 MB extra)."""
    pasta = garantir_skills_padrao(base_dir)
    instaladas = {s["name"]: s for s in listar_skills(pasta)}
    catalogo = []
    for pid, meta in CATALOGO_PLUGINS.items():
        catalogo.append(
            {
                "id": pid,
                "titulo": meta["titulo"],
                "categoria": meta["categoria"],
                "descricao": meta["descricao"],
                "instalado": pid in instaladas,
                "nativo": False,
            }
        )
    extras = []
    for nome, s in instaladas.items():
        if nome not in CATALOGO_PLUGINS:
            extras.append(
                {
                    "id": nome,
                    "titulo": nome.replace("-", " ").title(),
                    "categoria": "Nativo" if nome in SKILLS_PADRAO else "Custom",
                    "descricao": s.get("description") or "Skill instalada localmente.",
                    "instalado": True,
                    "nativo": nome in SKILLS_PADRAO,
                }
            )
    return {"catalogo": catalogo, "instalados_extras": extras, "total_instalados": len(instaladas)}


def instalar_plugin_catalogo(plugin_id: str, base_dir=None) -> dict:
    """Instala um plugin do catálogo curado em skills_jarvis/<id>/SKILL.md (100% offline)."""
    pid = _slug_seguro(plugin_id)
    meta = CATALOGO_PLUGINS.get(pid)
    if not meta:
        return {"ok": False, "mensagem": f"Plugin '{plugin_id}' não encontrado no catálogo."}
    res = criar_skill(
        pid,
        meta["descricao"],
        meta["instrucoes"],
        gatilhos=meta["gatilhos"],
        base_dir=base_dir,
    )
    if res.get("ok"):
        res["mensagem"] = f"Plugin '{meta['titulo']}' instalado e ativo no J.A.R.V.I.S."
    return res


def _normalizar_url_github_raw(url: str) -> str:
    u = str(url or "").strip()
    m = re.match(r"^https://github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)$", u)
    if m:
        return f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{m.group(3)}/{m.group(4)}"
    return u


def baixar_plugin_url(url: str, nome: str = "", base_dir=None) -> dict:
    """Baixa e instala uma skill/plugin Markdown (SKILL.md) de URL HTTPS segura com sanitização."""
    u = _normalizar_url_github_raw(url)
    parsed = urllib.parse.urlparse(u)
    if parsed.scheme != "https" or not parsed.netloc:
        return {"ok": False, "mensagem": "Informe uma URL HTTPS válida (ex.: GitHub raw SKILL.md)."}
    if not esta_online():
        return {"ok": False, "mensagem": "Sem acesso à internet para baixar o plugin agora."}

    try:
        req = urllib.request.Request(u, headers={"User-Agent": "JARVIS-PluginManager/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            bruto = resp.read(85_000).decode("utf-8", errors="ignore").strip()
    except Exception as exc:
        return {"ok": False, "mensagem": f"Falha ao baixar plugin da URL ({type(exc).__name__})."}

    if len(bruto) < 20:
        return {"ok": False, "mensagem": "O arquivo baixado está vazio ou inválido."}
    limpo = sanitizar_pii_e_segredos(bruto)

    # Deriva slug do nome informado ou do caminho da URL
    slug = _slug_seguro(nome)
    if len(slug) < 2:
        partes = [p for p in parsed.path.split("/") if p and p.lower() != "skill.md"]
        slug = _slug_seguro(partes[-1] if partes else "plugin-custom")
    if len(slug) < 2:
        slug = "plugin-custom"

    pasta = garantir_skills_padrao(base_dir) / slug
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / "SKILL.md"
    if not limpo.startswith("---"):
        cab = f"---\nname: {slug}\ndescription: Plugin importado de {parsed.netloc}\ntriggers: {slug.replace('-', ', ')}\n---\n"
        limpo = cab + limpo
    arq.write_text(limpo + ("\n" if not limpo.endswith("\n") else ""), encoding="utf-8")
    return {"ok": True, "id": slug, "caminho": str(arq), "mensagem": f"Plugin '{slug}' baixado e instalado com sucesso."}


def remover_plugin(plugin_id: str, base_dir=None) -> dict:
    """Remove um plugin/skill não-nativo de skills_jarvis/."""
    pid = _slug_seguro(plugin_id)
    if not pid or pid in SKILLS_PADRAO:
        return {"ok": False, "mensagem": "Não é possível remover skills nativas essenciais do J.A.R.V.I.S."}
    raiz = (Path(base_dir) if base_dir else SKILLS_DIR).resolve()
    alvo = (raiz / pid).resolve()
    if raiz not in alvo.parents or not alvo.is_dir():
        return {"ok": False, "mensagem": f"Plugin '{pid}' não está instalado."}
    shutil.rmtree(alvo)
    return {"ok": True, "mensagem": f"Plugin '{pid}' removido."}

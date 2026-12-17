"""Sistema de Skills sob demanda (Progressive Disclosure — padrão Claude Code / OpenAI Codex).

No boot lê apenas nome, descrição e gatilhos (~80 tokens). O playbook completo do SKILL.md
só entra no contexto do Cerebro quando a intenção do usuário combina com a skill.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = ROOT / "skills_jarvis"

SKILLS_PADRAO = {
    "abnt-pdf": (
        "---\n"
        "name: abnt-pdf\n"
        "description: Gera trabalhos acadêmicos, redações e relatórios em PDF nas normas ABNT NBR 14724.\n"
        "triggers: pdf, abnt, trabalho, redacao, monografia, tcc, relatorio, paginas\n"
        "---\n"
        "# Playbook ABNT / PDF\n"
        "1. Gere TODO o conteúdo completo de todas as seções pedidas antes de chamar `criar_pdf`.\n"
        "2. Use `#` para títulos principais e `##` para subtítulos; desenvolva parágrafos completos sem abreviar.\n"
        "3. Passe `abnt=True` por padrão e um nome de arquivo limpo terminando em `.pdf`.\n"
    ),
    "whatsapp-inteligente": (
        "---\n"
        "name: whatsapp-inteligente\n"
        "description: Envia mensagens e reage a conversas no WhatsApp Desktop com verificação de contato e foco.\n"
        "triggers: whatsapp, whats, zap, mensagem, manda oi, responder conversa, reagir, provocar\n"
        "---\n"
        "# Playbook WhatsApp Inteligente\n"
        "1. Para enviar mensagem direta, chame `enviar_whatsapp(contato, mensagem)` diretamente.\n"
        "2. Para reagir ou rebater uma mensagem recebida, chame `ler_conversa_whatsapp()` primeiro, elabore uma resposta criativa e só então envie.\n"
        "3. Se houver ambiguidade entre dois contatos parecidos, pare e peça confirmação ao usuário.\n"
    ),
    "controle-pc-skydive": (
        "---\n"
        "name: controle-pc-skydive\n"
        "description: Automação visual precisa no Windows com Set-of-Mark, apontamento na tela e Duplo Esc.\n"
        "triggers: clica, clicar, tela, janela, apontar, mostrar onde, navegador, firefox, preencher, botao\n"
        "---\n"
        "# Playbook Controle Visual (Skydive)\n"
        "1. Use `inspecionar_janela_ativa(set_of_mark=True)` quando precisar ver controles numerados [1]..[N].\n"
        "2. Prefira `clicar_elemento_id(id)` em vez de coordenadas chutadas; use `apontar_na_tela(x, y, rotulo)` para guiar visualmente sem clicar.\n"
        "3. Agrupe até 4 micro-ações previsíveis no mesmo turno; o usuário pode abortar a qualquer momento com Duplo Esc.\n"
    ),
    "pesquisa-e-colecoes": (
        "---\n"
        "name: pesquisa-e-colecoes\n"
        "description: Organiza e consulta coleções locais de documentos (FTS5 offline) e notas rápidas.\n"
        "triggers: colecao, colecoes, indexar, meus arquivos, documentos, apostila, estudar, nota rapida\n"
        "---\n"
        "# Playbook Coleções & Conhecimento Local\n"
        "1. Para indexar arquivos ou PDFs para consulta offline, use `consultar_colecao(acao='indexar', colecao=..., caminho=...)`.\n"
        "2. Para pesquisar nesses arquivos mesmo sem internet, use `consultar_colecao(acao='buscar', consulta=...)`.\n"
        "3. Salve lembretes curtos e anotações com `nota_rapida`.\n"
    ),
    "no-ai-slop": (
        "---\n"
        "name: no-ai-slop\n"
        "description: Escrita natural e humana sem clichês robóticos de IA (inspirado em petergyang/no-ai-slop).\n"
        "triggers: escreva, redigir, texto, email, e-mail, legenda, post, mensagem, reescreva, humano, natural\n"
        "---\n"
        "# Playbook No AI Slop\n"
        "1. Proibido usar clichês de IA ('com certeza!', 'mergulhar fundo', 'no cenário atual', 'em resumo', 'vale ressaltar').\n"
        "2. Use frases curtas, diretas, vocabulário cotidiano do português do Brasil e ritmo natural.\n"
        "3. Vá direto ao ponto sem introdução bajuladora nem conclusão repetitiva.\n"
    ),
    "auditoria-seguranca": (
        "---\n"
        "name: auditoria-seguranca\n"
        "description: Auditoria de segurança de código local (inspirado em cloudflare/security-audit-skill).\n"
        "triggers: auditar, auditoria, seguranca codigo, vulnerabilidade, vazamento, senha no codigo, revisar seguranca\n"
        "---\n"
        "# Playbook Auditoria de Segurança\n"
        "1. Execute `auditar_codigo_seguranca(caminho)` no arquivo ou pasta solicitada.\n"
        "2. Priorize achados CRÍTICOS (chaves de API expostas) e ALTOS (`shell=True`, `eval`/`exec`).\n"
        "3. Apresente cada risco com arquivo, linha e correção objetiva.\n"
    ),
    "edicao-video-ffmpeg": (
        "---\n"
        "name: edicao-video-ffmpeg\n"
        "description: Edita vídeos localmente via FFmpeg (cortar, extrair áudio, comprimir WhatsApp, Reels/Shorts 9:16).\n"
        "triggers: editar video, cortar video, extrair audio, comprimir video, reels, shorts, ffmpeg\n"
        "---\n"
        "# Playbook Edição de Vídeo (FFmpeg)\n"
        "1. Use `editar_video_ffmpeg(caminho_video, acao, inicio, fim)` escolhendo entre `cortar`, `extrair_audio`, `comprimir_whatsapp` ou `reels_shorts`.\n"
        "2. Confirme o caminho do arquivo antes de rodar e informe o arquivo final gerado.\n"
    ),
}


def garantir_skills_padrao(base_dir=None) -> Path:
    pasta = Path(base_dir) if base_dir else SKILLS_DIR
    pasta.mkdir(parents=True, exist_ok=True)
    for slug, conteudo in SKILLS_PADRAO.items():
        d = pasta / slug
        d.mkdir(parents=True, exist_ok=True)
        arq = d / "SKILL.md"
        if not arq.is_file():
            arq.write_text(conteudo, encoding="utf-8")
    return pasta


def _parse_skill(arq: Path) -> dict | None:
    try:
        bruto = arq.read_text("utf-8", errors="ignore").strip()
    except OSError:
        return None
    if not bruto:
        return None
    meta = {"name": arq.parent.name, "description": "", "triggers": [], "body": bruto, "path": str(arq)}
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", bruto, flags=re.S)
    if m:
        header, body = m.group(1), m.group(2).strip()
        meta["body"] = body
        for linha in header.splitlines():
            if ":" not in linha:
                continue
            k, v = linha.split(":", 1)
            k = k.strip().lower()
            v = v.strip()
            if k == "name" and v:
                meta["name"] = v
            elif k == "description":
                meta["description"] = v
            elif k == "triggers":
                meta["triggers"] = [t.strip().lower() for t in v.split(",") if t.strip()]
    return meta


_CACHE_SKILLS: dict = {}


def listar_skills(base_dir=None) -> list[dict]:
    """Lista skills com cache por mtime: o disco só é relido quando algum SKILL.md muda."""
    pasta = garantir_skills_padrao(base_dir)
    arquivos = sorted(pasta.glob("*/SKILL.md"))
    try:
        assinatura = tuple((str(a), a.stat().st_mtime_ns) for a in arquivos)
    except OSError:
        assinatura = None
    chave = str(pasta)
    if assinatura is not None and _CACHE_SKILLS.get(chave, (None,))[0] == assinatura:
        return list(_CACHE_SKILLS[chave][1])
    itens = []
    for arq in arquivos:
        s = _parse_skill(arq)
        if s:
            itens.append(s)
    if assinatura is not None:
        _CACHE_SKILLS[chave] = (assinatura, itens)
    return list(itens)


def criar_skill(nome: str, descricao: str, instrucoes: str, gatilhos="", base_dir=None) -> dict:
    slug = re.sub(r"[^a-z0-9\-]+", "-", str(nome or "").strip().lower()).strip("-")
    if len(slug) < 2:
        return {"ok": False, "mensagem": "Nome de skill inválido."}
    pasta = garantir_skills_padrao(base_dir) / slug
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / "SKILL.md"
    conteudo = (
        f"---\n"
        f"name: {slug}\n"
        f"description: {str(descricao or '').strip()}\n"
        f"triggers: {str(gatilhos or slug).strip()}\n"
        f"---\n"
        f"{str(instrucoes or '').strip()}\n"
    )
    arq.write_text(conteudo, encoding="utf-8")
    return {"ok": True, "caminho": str(arq), "mensagem": f"Skill '{slug}' salva em skills_jarvis/{slug}/SKILL.md."}


def selecionar_skill_para_prompt(consulta: str, max_chars=650, base_dir=None) -> str:
    """Progressive Disclosure: injeta apenas o índice curto (~80 tokens) e o corpo da skill que casar com o pedido."""
    skills = listar_skills(base_dir)
    if not skills:
        return ""
    q = str(consulta or "").lower()
    indice = ", ".join(s["name"] for s in skills)
    melhor = None
    melhor_hits = 0
    for s in skills:
        hits = sum(1 for g in s["triggers"] if g and g in q)
        if s["name"].replace("-", " ") in q:
            hits += 2
        if hits > melhor_hits:
            melhor_hits = hits
            melhor = s
    if melhor and melhor_hits > 0:
        corpo = melhor["body"][:max_chars]
        return f"\n[SKILL ATIVA: {melhor['name']}]\n{corpo}\n"
    return f"\n[SKILLS DISPONÍVEIS SOB DEMANDA: {indice}]\n"

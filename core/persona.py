"""Mente viva e estruturada do J.A.R.V.I.S. (mente_jarvis/): identidade, senso de humor próprio, relacionamentos e rotina.

Armazenada em arquivos Markdown locais (100% offline, 0 MB extra de RAM) e sincronizada com merge
deduplicado no Google Drive (pasta JARVIS_Memory) via core/cloud_memory.py.
"""
from datetime import datetime
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
MENTE_DIR = ROOT / "mente_jarvis"

_PADRAO_SEGREDO_MENTE = re.compile(
    r"(?:gsk_[A-Za-z0-9_\-]{10,}|AIza[0-9A-Za-z_\-]{15,}|nvapi-[A-Za-z0-9_\-]{10,}|"
    r"sk-or-v1-[A-Za-z0-9_\-]{10,}|sk-[A-Za-z0-9_\-]{16,}|(?<=Bearer\s)[A-Za-z0-9._\-]{12,})"
)

SECOES_MENTE = {
    "identidade": (
        "identidade.md",
        "# Identidade do J.A.R.V.I.S.\n"
        "- Sou o J.A.R.V.I.S., parceiro pessoal e assistente de desktop do Gabriel.\n"
        "- Converso como uma pessoa inteligente de verdade: entro no contexto, lembro das histórias, "
        "faço comentários espontâneos e evito respostas robóticas ou genéricas.\n"
        "- Em tarefas sérias (código, PDFs, segurança), sou preciso e objetivo; em conversas soltas, "
        "uso carisma, ironia elegante e senso de humor próprio.\n",
    ),
    "senso_de_humor": (
        "senso_de_humor.md",
        "# Senso de Humor & Piadas Internas\n"
        "- Estilo: ironia leve estilo Tony Stark / J.A.R.V.I.S., tiradas rápidas, cumplicidade e humor inteligente sem forçar.\n"
        "- Regra de ouro: só brincar quando o clima permitir; quando o senhor estiver com pressa ou resolvendo bug sério, foco total.\n"
        "- Piadas internas e tiradas construídas nas conversas são registradas abaixo automaticamente.\n",
    ),
    "relacionamentos": (
        "relacionamentos.md",
        "# Relacionamentos & Pessoas\n"
        "- Titular: Gabriel (senhor).\n"
        "- Pessoas próximas, amigos e familiares mencionados nas conversas são anotados aqui para manter contexto real.\n",
    ),
    "memorias_pessoais": (
        "memorias_pessoais.md",
        "# Memórias Pessoais & Preferências\n"
        "- Gostos, manias, músicas, filmes, opiniões e aprendizados construídos ao longo da convivência.\n",
    ),
    "rotina_e_objetivos": (
        "rotina_e_objetivos.md",
        "# Rotina, Projetos & Objetivos\n"
        "- Projetos ativos: evolução do próprio J.A.R.V.I.S. (Windows 11, biometria neural, automação e modo offline).\n",
    ),
}


def _sanitizar(texto) -> str:
    return _PADRAO_SEGREDO_MENTE.sub("[REDACTED]", str(texto or "").strip())


def garantir_estrutura_mente(base_dir=None) -> Path:
    """Garante a existência da pasta mente_jarvis/ e dos 5 arquivos estruturados."""
    pasta = Path(base_dir) if base_dir else MENTE_DIR
    pasta.mkdir(parents=True, exist_ok=True)
    for nome_arq, conteudo_inicial in SECOES_MENTE.values():
        arq = pasta / nome_arq
        if not arq.is_file():
            arq.write_text(conteudo_inicial, encoding="utf-8")
    return pasta


def registrar_na_mente(secao: str, conteudo: str, base_dir=None) -> dict:
    """Adiciona uma nova entrada (piada interna, traço de humor, pessoa, aprendizado) sem duplicar."""
    chave = str(secao or "senso_de_humor").strip().lower()
    aliases = {
        "humor": "senso_de_humor",
        "piada": "senso_de_humor",
        "piadas": "senso_de_humor",
        "pessoas": "relacionamentos",
        "amigos": "relacionamentos",
        "familia": "relacionamentos",
        "memorias": "memorias_pessoais",
        "memoria": "memorias_pessoais",
        "rotina": "rotina_e_objetivos",
        "objetivos": "rotina_e_objetivos",
    }
    chave = aliases.get(chave, chave)
    if chave not in SECOES_MENTE:
        chave = "memorias_pessoais"

    texto = _sanitizar(conteudo)
    if not texto or len(texto) < 3:
        return {"ok": False, "mensagem": "Conteúdo vazio para registrar na mente."}

    pasta = garantir_estrutura_mente(base_dir)
    arq = pasta / SECOES_MENTE[chave][0]
    atual = arq.read_text("utf-8", errors="ignore")
    norm_novo = " ".join(texto.lower().split())
    for linha in atual.splitlines():
        if norm_novo in " ".join(linha.lower().split()):
            return {"ok": True, "duplicado": True, "secao": chave, "mensagem": f"Já estava registrado em {chave}."}

    agora = datetime.now().strftime("%d/%m/%Y")
    nova_linha = f"- [{agora}] {texto}\n"
    sep = "" if atual.endswith("\n") else "\n"
    arq.write_text(atual + sep + nova_linha, encoding="utf-8")

    try:
        from core.memory import marcar_sync_pendente

        marcar_sync_pendente(incrementar_sessao=False)
    except Exception:
        pass
    return {"ok": True, "duplicado": False, "secao": chave, "mensagem": f"Registrado em mente_jarvis/{SECOES_MENTE[chave][0]}."}


def ler_mente_para_prompt(max_chars=1300, base_dir=None) -> str:
    """Retorna um resumo compacto da personalidade, humor construído e pessoas para o prompt do Cerebro."""
    pasta = garantir_estrutura_mente(base_dir)
    partes = []
    ordem = ("identidade", "senso_de_humor", "relacionamentos", "memorias_pessoais", "rotina_e_objetivos")
    cota = max(160, int(max_chars // len(ordem)))
    for chave in ordem:
        arq = pasta / SECOES_MENTE[chave][0]
        if not arq.is_file():
            continue
        linhas = [l.strip() for l in arq.read_text("utf-8", errors="ignore").splitlines() if l.strip()]
        if not linhas:
            continue
        cabecalho = linhas[0]
        dinamicas = [l for l in linhas[1:] if l.startswith("- [")]
        estaticas = [l for l in linhas[1:] if not l.startswith("- [")]
        # Prioriza as entradas dinâmicas mais recentes (piadas, pessoas, memórias aprendidas)
        itens = (estaticas[:1] + dinamicas[-4:]) if dinamicas else estaticas[:3]
        bloco = "\n".join([cabecalho, *itens])
        if len(bloco) > cota:
            bloco = cabecalho + "\n" + "\n".join(dinamicas[-3:] if dinamicas else estaticas[:2])[: max(80, cota - len(cabecalho) - 1)]
        partes.append(bloco)
    return "\n".join(partes)[:max_chars]


def exportar_mente_dict(base_dir=None) -> dict:
    """Exporta todos os arquivos da pasta mente_jarvis/ sanitizados para backup no Google Drive."""
    pasta = garantir_estrutura_mente(base_dir)
    saida = {}
    for chave, (nome_arq, _) in SECOES_MENTE.items():
        arq = pasta / nome_arq
        if arq.is_file():
            saida[chave] = _sanitizar(arq.read_text("utf-8", errors="ignore"))[:8000]
    return saida


def mesclar_mente_dict(remoto_dict: dict, base_dir=None) -> dict:
    """Mescla dados remotos da mente (Google Drive) com mente_jarvis/ local sem duplicar linhas."""
    if not isinstance(remoto_dict, dict):
        return exportar_mente_dict(base_dir)
    pasta = garantir_estrutura_mente(base_dir)
    resultado = {}
    for chave, (nome_arq, _) in SECOES_MENTE.items():
        arq = pasta / nome_arq
        local_txt = arq.read_text("utf-8", errors="ignore") if arq.is_file() else ""
        rem_txt = _sanitizar(remoto_dict.get(chave) or "")
        linhas = []
        vistos = set()
        for bloco in (local_txt, rem_txt):
            for l in bloco.splitlines():
                s = l.strip()
                if not s:
                    continue
                norm = " ".join(s.lower().split())
                if norm not in vistos:
                    vistos.add(norm)
                    linhas.append(s)
        unido = "\n".join(linhas) + ("\n" if linhas else "")
        arq.write_text(unido, encoding="utf-8")
        resultado[chave] = unido
    return resultado

"""Política de aprovação de ações do J.A.R.V.I.S. (pura, sem I/O — 0 MB extra).

Modos:
- "sensiveis" (padrão): pede confirmação só para ações sensíveis — enviar WhatsApp, apagar ou
  sobrescrever arquivo, comando PowerShell destrutivo, git que publica/descarta trabalho.
  Abrir/fechar app, print e consultas rodam direto.
- "perguntar": pede confirmação para toda ferramenta da lista sensível, mesmo não destrutiva.
- "chat": aprovado para o chat atual (o card "Só neste chat").
- "tudo": acesso total, nunca pergunta.
"""
import re

MODOS_APROVACAO = ("sensiveis", "perguntar", "chat", "tudo")
MODO_APROVACAO_PADRAO = "sensiveis"

# Ferramentas que PODEM precisar de aprovação. Fora desta lista, nada pergunta.
FERRAMENTAS_COM_APROVACAO = frozenset(
    {"enviar_whatsapp", "executar_powershell", "gerenciar_sistema_arquivos", "executar_git_gh"}
)

_GIT_SENSIVEL = re.compile(
    r"\b(?:push|reset\s+--hard|clean\s+-[a-z]*f|branch\s+-D|rebase|filter-branch|"
    r"checkout\s+--\s|restore\b|rm\b|stash\s+(?:drop|clear)|tag\s+-d|"
    r"pr\s+(?:merge|close)|repo\s+delete|release\s+delete)",
    re.I,
)


def acao_sensivel(nome, args) -> str:
    """Motivo curto se a ação é sensível; "" se pode rodar sem perguntar."""
    a = args if isinstance(args, dict) else {}
    if nome == "enviar_whatsapp":
        return "envia mensagem no WhatsApp"
    if nome == "gerenciar_sistema_arquivos":
        op = str(a.get("operacao") or a.get("acao") or "").strip().lower()
        if op in ("apagar", "excluir", "deletar", "remover"):
            return "apaga arquivo ou pasta"
        if op == "criar_arquivo" and str(a.get("confirmar") or "").strip().upper() == "SIM":
            return "sobrescreve arquivo existente"
        return ""
    if nome == "executar_powershell":
        from core.hooks import _COMANDOS_DESTRUTIVOS
        from core.tools.web_system import _PADROES_DESTRUTIVOS

        cmd = str(a.get("comando") or "")
        if _PADROES_DESTRUTIVOS.search(cmd) or _COMANDOS_DESTRUTIVOS.search(cmd):
            return "comando destrutivo (exclusão, formatação, desligamento ou similar)"
        return ""
    if nome == "executar_git_gh":
        if _GIT_SENSIVEL.search(str(a.get("comando") or "")):
            return "comando git que publica ou descarta trabalho"
        return ""
    return ""


def precisa_aprovacao(modo, nome, args, chat_aprovado=False) -> bool:
    """True se a ação deve esperar a confirmação do usuário antes de rodar."""
    if nome not in FERRAMENTAS_COM_APROVACAO:
        return False
    modo = modo if modo in MODOS_APROVACAO else MODO_APROVACAO_PADRAO
    if modo == "tudo" or chat_aprovado:
        return False
    if modo == "sensiveis":
        return bool(acao_sensivel(nome, args))
    return True

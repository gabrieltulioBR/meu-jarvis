"""Política de aprovação de ações do J.A.R.V.I.S. (pura, sem I/O — 0 MB extra).

Modos:
- "sensiveis" (padrão): pede confirmação só para ações sensíveis — enviar WhatsApp, apagar ou
  sobrescrever arquivo, e PowerShell/git que não seja comprovadamente consulta (allowlist de
  leitura: Get-*, Select-Object, git status/log/diff, gh pr list...). Abrir/fechar app, print e
  consultas rodam direto.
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

# ALLOWLIST (não denylist): só roda sem perguntar o que é comprovadamente leitura. Qualquer
# comando fora destas listas — ou com encadeamento, subexpressão, redirecionamento ou código
# codificado — pede confirmação no modo "sensiveis".
_PS_LEITURA = re.compile(
    r"^(?:get-[a-z]+|select-object|where-object|sort-object|measure-object|group-object|"
    r"format-(?:table|list|wide)|out-string|convertto-(?:json|csv)|test-path|test-connection|"
    r"resolve-path|select-string|split-path|join-path|hostname|whoami|ipconfig|systeminfo|"
    r"tasklist|ping|nslookup|ls|dir|gci|gps|gsv|cat|type|pwd)$",
    re.I,
)
# Get-* que NÃO são leitura pura (baixam/executam/abrem sessão ou credencial).
_PS_GET_PERIGOSO = re.compile(r"^get-(?:credential|clipboard)$", re.I)
_PS_PERIGO_SINTAXE = re.compile(r"[;&`>]|\$\(|@\(|\{|\|\||-enc|-encodedcommand|\binvoke-|\biex\b|\bstart-", re.I)

_GIT_LEITURA = re.compile(
    r"^git\s+(?:status|log|diff|show|blame|shortlog|describe|rev-parse|ls-files|ls-tree|"
    r"remote(?:\s+-v|\s+show\b.*)?|branch(?:\s+(?:-a|-r|-v|-vv|--list|--show-current|--contains\s+\S+))*|"
    r"tag(?:\s+(?:-l|--list)\b.*)?|stash\s+list|reflog(?:\s+show)?|config\s+--(?:get|list)\b.*)(?:\s|$)"
    r"|^gh\s+(?:(?:pr|issue|run|release|repo|workflow)\s+(?:list|view|status|diff|checks)|auth\s+status)(?:\s|$)",
    re.I,
)
_GIT_PERIGO_SINTAXE = re.compile(r"[;&|`>]|\$\(", re.I)
# Alterações de config/branch disfarçadas dentro de um comando de "leitura".
_GIT_ESCRITA_EMBUTIDA = re.compile(r"\s(?:-d|-D|-m|-M|--delete|--move|--set-upstream-to|--unset|--add)\b")


# Só caracteres de comando simples com argumentos literais. Fica de fora: quebra de linha
# (2º comando escondido), $ (variáveis/subexpressão), ( [ { (expressões e chamadas .NET),
# = ; & > ` @ e "::". Sem isso, "Get-Item (Remove-Item x)" passaria como leitura.
_CHARSET_LITERAL = re.compile(r"^[A-Za-z0-9 _\-.:\\/,*'\"|%+~^]+$")
# Arquivos que nunca podem ir para a IA sem o usuário ver (regras do projeto).
_ARQUIVOS_SECRETOS = re.compile(r"\.env\b|jarvis_memory|preferencias\.json|biometric|voiceprint", re.I)


def _literal_seguro(cmd: str) -> bool:
    return bool(_CHARSET_LITERAL.match(cmd)) and "::" not in cmd and not _ARQUIVOS_SECRETOS.search(cmd)


def _powershell_so_leitura(cmd: str) -> bool:
    c = cmd.strip()
    if not c or not _literal_seguro(c) or _PS_PERIGO_SINTAXE.search(c):
        return False
    for etapa in c.split("|"):
        partes = etapa.strip().split()
        if not partes:
            return False
        nome = partes[0]
        if not _PS_LEITURA.match(nome) or _PS_GET_PERIGOSO.match(nome):
            return False
    return True


# Opções que transformam um subcomando de leitura em escrita de arquivo ou execução de programa.
_GIT_OPCAO_PERIGOSA = re.compile(
    r"^(?:-o|--output(?:=.*)?|--ext-diff|--textconv|--exec(?:=.*)?|--upload-pack(?:=.*)?|"
    r"--receive-pack(?:=.*)?|-c|--config(?:-env)?(?:=.*)?|--git-dir(?:=.*)?|--work-tree(?:=.*)?|"
    r"--exec-path(?:=.*)?|--open-files-in-pager|-O.*|--run|--web|-w)$"
)


def _git_so_leitura(cmd: str) -> bool:
    bruto = str(cmd or "").strip()
    # Valida o texto CRU: quebra de linha esconderia um 2º comando.
    if not bruto or not _literal_seguro(bruto):
        return False
    c = " ".join(bruto.split())
    if _GIT_PERIGO_SINTAXE.search(c) or _GIT_ESCRITA_EMBUTIDA.search(c):
        return False
    if any(_GIT_OPCAO_PERIGOSA.match(tok) for tok in c.split()[1:]):
        return False
    return bool(_GIT_LEITURA.match(c))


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
        if not _powershell_so_leitura(cmd):
            return "comando PowerShell que pode alterar o PC (não é só consulta)"
        return ""
    if nome == "executar_git_gh":
        if not _git_so_leitura(str(a.get("comando") or "")):
            return "comando git/gh que altera ou publica (não é só consulta)"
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

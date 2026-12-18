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

# ALLOWLIST ESTRITA (não denylist): só roda sem perguntar o que está numa lista curta e explícita
# de comandos de CONSULTA, com argumentos literais simples. Decidir por regex se um comando
# arbitrário é "só leitura" é frágil (3 revisões de segurança acharam fugas), então a lista é
# deliberadamente pequena: na dúvida, pede confirmação. Ler CONTEÚDO de arquivo (Get-Content,
# cat, Select-String) fica fora — "gci | Get-Content" ou curingas alcançariam o .env.
_PS_LEITURA = frozenset(
    {
        "get-process", "get-service", "get-childitem", "get-item", "get-date", "get-location",
        "get-computerinfo", "get-volume", "get-netadapter", "get-netipaddress", "get-hotfix",
        "get-uptime", "get-timezone", "get-culture", "get-ciminstance",
        "select-object", "where-object", "sort-object", "measure-object", "group-object",
        "format-table", "format-list", "format-wide", "out-string", "convertto-json", "convertto-csv",
        "test-path", "test-connection", "resolve-path", "split-path", "join-path",
        "hostname", "whoami", "ipconfig", "systeminfo", "tasklist", "ping", "nslookup",
        "ls", "dir", "gci", "gps", "gsv", "pwd",
    }
)
# Acesso remoto / credenciais em qualquer cmdlet da lista.
_PS_OPCAO_PERIGOSA = re.compile(
    r"^(?:-computername|-cimsession|-session|-credential|-cn|/s|/u|/p)$", re.I
)

_GIT_LEITURA = re.compile(
    r"^git\s+(?:status|log|diff|show|blame|shortlog|describe|rev-parse|ls-files|ls-tree|"
    r"remote(?:\s+-v|\s+show\b.*)?|branch(?:\s+(?:-a|-r|-v|-vv|--list|--show-current|--contains\s+\S+))*|"
    r"tag(?:\s+(?:-l|--list)\b.*)?|stash\s+list|reflog(?:\s+show)?|config\s+--(?:get|list)\b.*)(?:\s|$)"
    r"|^gh\s+(?:pr|issue|run|release|repo|workflow)\s+(?:list|view|status|diff|checks)(?:\s|$)"
    r"|^gh\s+auth\s+status$",  # sem argumentos: "--show-token"/"-t" imprimiria o token
    re.I,
)
# Alterações de config/branch disfarçadas dentro de um comando de "leitura".
_GIT_ESCRITA_EMBUTIDA = re.compile(r"\s(?:-d|-D|-m|-M|--delete|--move|--set-upstream-to|--unset|--add)\b")
# Opções que transformam um subcomando de leitura em escrita de arquivo ou execução de programa.
_GIT_OPCAO_PERIGOSA = re.compile(
    r"^(?:-o|--output(?:=.*)?|--ext-diff|--textconv|--exec(?:=.*)?|--upload-pack(?:=.*)?|"
    r"--receive-pack(?:=.*)?|-c|--config(?:-env)?(?:=.*)?|--git-dir(?:=.*)?|--work-tree(?:=.*)?|"
    r"--exec-path(?:=.*)?|--open-files-in-pager|-O.*|--run|--web|-w|--show-token|-t)$"
)

# Só caracteres de comando simples. Fica de fora: quebra de linha (2º comando escondido),
# $ ( [ { = ; & > ` @ (variáveis, expressões, .NET, redirecionamento), aspas (o executor
# tira as aspas e "--output=x" escaparia da checagem de opções), curingas * ? e ~ (nome 8.3
# PREFER~1.JSO), %.  O "|" só é aceito no PowerShell (pipe entre cmdlets da lista).
_CHARSET_PS = re.compile(r"^[A-Za-z0-9 _\-.:\\/,|^]+$")
_CHARSET_GIT = re.compile(r"^[A-Za-z0-9 _\-.:\\/,^]+$")
# Arquivos que nunca podem ir para a IA sem o usuário ver (regras do projeto).
_ARQUIVOS_SECRETOS = re.compile(r"\.env\b|jarvis_memory|preferencias|biometric|voiceprint|\.db\b", re.I)
# Caminho de rede/dispositivo: \\servidor\x, //servidor/x, \\?\ — vazaria credencial NTLM.
_CAMINHO_REDE = re.compile(r"(?:^|[\s,])(?:\\\\|//)")
# No PowerShell, ":" só como letra de unidade (C:\...). Bloqueia Env:, HKLM:, Cert:, Variable:...
_DOIS_PONTOS_PS_OK = re.compile(r"^[A-Za-z]:(?:[\\/]|$)")


def _texto_seguro(cmd: str, charset) -> bool:
    return (
        bool(charset.match(cmd))
        and "::" not in cmd
        and not _ARQUIVOS_SECRETOS.search(cmd)
        and not _CAMINHO_REDE.search(cmd)
    )


def _powershell_so_leitura(cmd: str) -> bool:
    c = cmd.strip()
    if not c or not _texto_seguro(c, _CHARSET_PS) or "||" in c:
        return False
    for etapa in c.split("|"):
        partes = etapa.split()
        if not partes or partes[0].lower() not in _PS_LEITURA:
            return False
        for tok in partes[1:]:
            if _PS_OPCAO_PERIGOSA.match(tok):
                return False
            if ":" in tok and not _DOIS_PONTOS_PS_OK.match(tok):
                return False
    return True


def _git_so_leitura(cmd: str) -> bool:
    bruto = str(cmd or "").strip()
    # Valida o texto CRU: quebra de linha esconderia um 2º comando.
    if not bruto or not _texto_seguro(bruto, _CHARSET_GIT):
        return False
    c = " ".join(bruto.split())
    if _GIT_ESCRITA_EMBUTIDA.search(c):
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

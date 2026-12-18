"""Hooks determinísticos PreToolUse / PostToolUse (padrão Anthropic Claude Code — 0 tokens, 0 MB extra)."""
import re

_PADRAO_SEGREDO_HOOK = re.compile(
    r"(?:gsk_[A-Za-z0-9_\-]{10,}|AIza[0-9A-Za-z_\-]{15,}|nvapi-[A-Za-z0-9_\-]{10,}|"
    r"sk-or-v1-[A-Za-z0-9_\-]{10,}|sk-[A-Za-z0-9_\-]{16,}|xai-[A-Za-z0-9_\-]{12,}|"
    r"(?<=Bearer\s)[A-Za-z0-9._\-]{12,})"
)

# PasteGuard PII brasileiro: mascara CPF, CNPJ e cartões antes de saírem para LLMs/nuvem
_PADRAO_CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
_PADRAO_CNPJ = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")
_PADRAO_CARTAO = re.compile(r"\b(?:\d{4}[\s\-]?){3}\d{4}\b")


def sanitizar_pii_e_segredos(texto) -> str:
    """Mascara chaves de API, tokens, CPF, CNPJ e números de cartão (estilo PasteGuard)."""
    s = _PADRAO_SEGREDO_HOOK.sub("[REDACTED]", str(texto or ""))
    s = _PADRAO_CPF.sub("[CPF_OCULTO]", s)
    s = _PADRAO_CNPJ.sub("[CNPJ_OCULTO]", s)
    s = _PADRAO_CARTAO.sub("[CARTAO_OCULTO]", s)
    return s

_COMANDOS_DESTRUTIVOS = re.compile(
    r"(?:"
    r"\bformat\s+[a-z]:|"
    r"\bdel\s+/[sqf]+\s+[a-z]:\\(?:windows)?|"
    r"\brd\s+/s\s+/q\s+[a-z]:\\|"
    r"\bremove-item\b[^\n]*?(?:c:\\windows|c:\\program files|system32|c:\\\*)[^\n]*?-recurse|"
    r"\brm\s+-rf\s+(?:/|c:\\windows|c:/windows|\*)|"
    r"\bbcdedit\b|\bdiskpart\b|\bclear-disk\b|\breg\s+delete\s+hklm\\system|"
    r"\bgit\s+push\s+(?:--force|-f)\b[^\n]*\b(?:main|master)\b|"
    r"\bgit\s+reset\s+--hard\b"
    r")",
    re.I,
)

_CAMINHOS_CRITICOS = (
    "c:\\windows",
    "c:/windows",
    "c:\\program files",
    "c:/program files",
    "system32",
)

_FERRAMENTAS_GUI = {
    "clicar_elemento_id",
    "interagir_elemento_ui",
    "controlar_mouse",
    "digitar_texto",
    "pressionar_atalho",
    "enviar_whatsapp",
    "controlar_navegador",
}


def pre_tool_use(nome: str, args: dict) -> dict:
    """Validação determinística executada ANTES de qualquer ferramenta (0 tokens gastos no LLM)."""
    n = str(nome or "").strip()
    a = args if isinstance(args, dict) else {}

    # 1) Kill-switch Duplo Esc ativo bloqueia imediatamente novas ações GUI
    if n in _FERRAMENTAS_GUI:
        try:
            from core.overlay import aborto_solicitado

            if aborto_solicitado():
                return {
                    "permitir": False,
                    "motivo": "Automação interrompida pelo usuário (duplo Esc).",
                }
        except Exception:
            pass

    # 2) Bloqueia comandos destrutivos críticos no PowerShell ou Git (Claude Code Safety Net)
    if n in ("executar_powershell", "executar_git_gh"):
        cmd = str(a.get("comando") or "")
        if _COMANDOS_DESTRUTIVOS.search(cmd):
            return {
                "permitir": False,
                "motivo": "Safety Net bloqueou comando destrutivo irreversível em área crítica do sistema ou branch principal.",
            }

    # 3) Bloqueia exclusão/sobrescrita em pastas críticas do Windows
    if n == "gerenciar_sistema_arquivos":
        acao = str(a.get("operacao") or a.get("acao") or "").strip().lower()
        caminho = str(a.get("local") or a.get("caminho") or "").strip().lower()
        if acao in ("excluir", "deletar", "apagar", "remover", "mover") and any(p in caminho for p in _CAMINHOS_CRITICOS):
            return {
                "permitir": False,
                "motivo": "Safety Net bloqueou modificação em diretório crítico do Windows.",
            }

    # 4) Bloqueia envio de WhatsApp sem mensagem ou sem destinatário (contato ou ID do elemento na tela).
    # Antes usava "and": só bloqueava com os DOIS vazios, deixando passar mensagem vazia.
    if n == "enviar_whatsapp":
        contato = str(a.get("contato") or "").strip()
        msg = str(a.get("mensagem") or "").strip()
        tem_elemento = a.get("elemento_id") not in (None, "")
        if not msg or (not contato and not tem_elemento):
            return {
                "permitir": False,
                "motivo": "Informe o contato e a mensagem antes de enviar no WhatsApp.",
            }

    return {"permitir": True, "motivo": ""}


def post_tool_use(nome: str, args: dict, resultado: dict) -> dict:
    """Hook pós-execução: sanitiza segredos, chaves e PII brasileiro (CPF/CNPJ/cartão) em qualquer saída."""
    if not isinstance(resultado, dict):
        return resultado
    if isinstance(resultado.get("resumo"), str):
        resultado["resumo"] = sanitizar_pii_e_segredos(resultado["resumo"])
    dados = resultado.get("dados")
    if isinstance(dados, dict) and isinstance(dados.get("texto"), str):
        dados["texto"] = sanitizar_pii_e_segredos(dados["texto"])
    return resultado

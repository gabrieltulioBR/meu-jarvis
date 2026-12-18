"""Segurança unificada: sanitização de segredos (única) e bloqueio de arquivos secretos.

Antes havia 4+ cópias do mesmo regex (main, hooks, logger, persona, cloud_memory, documents).
Tudo passa por aqui. Módulo leve: só `re`/`os`/`pathlib` (0 MB extra).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# União dos formatos conhecidos (Groq, Gemini, NVIDIA, OpenRouter, OpenAI, GitHub, xAI, Bearer).
PADRAO_SEGREDO = re.compile(
    r"(?:gsk_[A-Za-z0-9_\-]{10,}|AIza[0-9A-Za-z_\-]{15,}|nvapi-[A-Za-z0-9_\-]{10,}|"
    r"sk-or-v1-[A-Za-z0-9_\-]{10,}|sk-[A-Za-z0-9_\-]{16,}|"
    r"ghp_[A-Za-z0-9_\-]{12,}|github_pat_[A-Za-z0-9_\-]{12,}|xai-[A-Za-z0-9_\-]{12,}|"
    r"(?<=Bearer\s)[A-Za-z0-9._\-]{12,})"
)


def sanitizar_segredos(texto) -> str:
    """Troca chaves de API/tokens Bearer por [REDACTED] (logs, mensagens, memória, nuvem)."""
    return PADRAO_SEGREDO.sub("[REDACTED]", str(texto or ""))


# ---------------------------------------------------------------- arquivos secretos

# Nomes exatos (minúsculos). ".env.example"/"preferencias.example.json" ficam livres.
_NOMES_SECRETOS = frozenset(
    {
        ".env",
        "jarvis_memory.db",
        "jarvis_memory.db-wal",
        "jarvis_memory.db-shm",
        "preferencias.json",
        "owner_voice.json",
        "owner_face.jpg",
        "biometric_vault.json",
    }
)
_SUFIXOS_LIVRES = (".example", ".sample", ".template")

# Texto de comando: o nome do arquivo secreto em qualquer ponto (PowerShell não é parseado
# por inteiro; bloquear pelo NOME é a defesa possível e conservadora).
_RE_NOME_NO_TEXTO = re.compile(
    r"(?<![\w])(?:\.env(?![\w])(?!\.(?:example|sample|template)\b)"
    r"|jarvis_memory\.db|preferencias\.json|owner_voice\.json|owner_face\.jpg|biometric_vault)",
    re.I,
)

MOTIVO_BLOQUEIO = "arquivo protegido (segredos/biometria): o J.A.R.V.I.S. não lê nem altera este arquivo por ferramenta"


def _nome_secreto(nome: str) -> bool:
    n = nome.strip().lower().rstrip(". ")  # Windows ignora ponto/espaço finais
    if not n:
        return False
    if n.endswith(_SUFIXOS_LIVRES):
        return False
    if n in _NOMES_SECRETOS or n.startswith("biometric_vault"):
        return True
    # fluxo alternativo NTFS (".env::$DATA", ".env:stream") e variantes ".env.local"
    base = n.split(":", 1)[0]
    return base in _NOMES_SECRETOS or base.startswith(".env.") or base.startswith("biometric_vault")


def caminho_protegido(caminho) -> bool:
    """True se o caminho (resolvido: relativo, '..', symlink, 8.3) aponta p/ arquivo secreto."""
    bruto = str(caminho or "").strip().strip("\"'")
    if not bruto:
        return False
    candidatos = {bruto}
    try:
        candidatos.add(os.path.realpath(os.path.expanduser(bruto)))
    except (OSError, ValueError):
        pass
    for c in candidatos:
        partes = [p for p in re.split(r"[\\/]+", c) if p]
        if any(_nome_secreto(p) for p in partes):  # inclui pasta "biometric_vault/"
            return True
    return False


# Ofuscação FORTE (sem uso legítimo em consulta simples): acento grave, -EncodedCommand (qualquer
# abreviação, "-" ou "/"), shell aninhado (powershell/pwsh/cmd), iex/Invoke-Expression/
# Invoke-Command, [char]/[scriptblock]/[convert], .invoke( e %VAR%. Recusado sempre.
_RE_OFUSCACAO = re.compile(
    r"`|%[A-Za-z_]+%"
    r"|(?<![\w])[-/]e(?:c|nc?o?d?e?d?c?o?m?m?a?n?d?)?(?![\w-])"
    r"|(?<![\w-])(?:powershell|pwsh|cmd)(?:\.exe)?(?![\w-])"
    r"|\b(?:iex|invoke-expression|invoke-command|icm)\b"
    r"|\[\s*(?:char|scriptblock|convert)\s*\]|\.invoke\(",
    re.I,
)
# Operadores COMUNS em PowerShell legítimo ("{0:N2}" -f 3, -replace, -split, -join, ^ de regex,
# [System.Environment]). Só viram bloqueio se montarem um nome secreto (ver _monta_nome_secreto).
_RE_OPERADOR_COMUM = re.compile(r"\^|(?<![\w])-(?:join|f|replace|creplace|split)(?![\w-])|\[\s*(?:system|io)\.", re.I)
_RE_LITERAL = re.compile(r"\"([^\"]*)\"|'([^']*)'")
_RE_CURINGA = re.compile(r"[*?\[]")
_NOMES_PARA_CURINGA = tuple(_NOMES_SECRETOS) + ("biometric_vault",)
# Curinga só importa quando o comando LÊ/COPIA conteúdo: "Format-List *" e "Get-Process j*" não leem arquivo.
_RE_LE_CONTEUDO = re.compile(
    r"(?<![\w-])(?:get-content|gc|cat|type|more|select-string|sls|copy-item|copy|cp|move-item|move|mv|"
    r"import-csv|import-clixml|invoke-item|ii|start-process|start|get-filehash|compress-archive|"
    r"out-file|set-content|add-content|remove-item|ri|rm|del)(?![\w-])|\[\s*(?:system\.)?io\.|readall",
    re.I,
)


# Cmdlet que lê/copia recebendo um caminho CALCULADO: "gc ('.xnv' -replace ...)" ou "gc $p".
_RE_LE_CAMINHO_CALCULADO = re.compile(
    r"(?<![\w-])(?:get-content|gc|cat|type|more|select-string|sls|copy-item|copy|cp|move-item|move|mv|"
    r"import-csv|import-clixml|get-filehash)\s+(?:-\w+(?::\S+)?\s+(?:(?!-)[^\s($]\S*\s+)?)*(?:-\w+:)?[($]",
    re.I,
)


# Leitura via .NET ([IO.File]::ReadAllText, .OpenText, .ReadToEnd): com operador de montagem
# no mesmo comando o caminho não é verificável; recusa (uso legítimo é raro em consulta simples).
_RE_LEITURA_DOTNET = re.compile(r"\[\s*(?:system\.)?io\.|readall\w*|\.opentext|\.readtoend|streamreader", re.I)


def _monta_nome_secreto(texto: str) -> bool:
    """Operador de montagem (-f, -replace, -join, ^) junto de pedaços de um nome secreto
    ou de um caminho calculado passado a um cmdlet que lê arquivo."""
    if _RE_LE_CAMINHO_CALCULADO.search(texto) or _RE_LEITURA_DOTNET.search(texto):
        return True
    limpo = re.sub(r"[\^`\"'+\s]", "", texto)
    if _RE_NOME_NO_TEXTO.search(limpo):
        return True
    for m in _RE_LITERAL.finditer(texto):
        frag = (m.group(1) or m.group(2) or "").strip().lower()
        if len(frag) >= 2 and any(frag in n for n in _NOMES_PARA_CURINGA):
            return True
    return False


def _curinga_casa_secreto(tok: str) -> bool:
    """Token com curinga (.e*, *.env, jarvis_mem*, pref*.json, *) que casaria com um arquivo secreto."""
    base = re.split(r"[\\/]", tok.strip("\"'"))[-1].lower()
    if not _RE_CURINGA.search(base):
        return False
    import fnmatch

    return any(fnmatch.fnmatchcase(n, base) or fnmatch.fnmatchcase(n, base + "*") for n in _NOMES_PARA_CURINGA)


def comando_toca_arquivo_protegido(comando) -> bool:
    """True se um comando de shell pode tocar um arquivo secreto.

    Defesa em camadas, NÃO prova: nome no texto, caminho resolvido, curinga que casaria,
    concatenação de strings ('.e'+'nv') e ofuscação (acento grave, -EncodedCommand, iex) são
    recusados. A proteção forte (ACL/relocação dos segredos) fica fora do escopo da ferramenta.
    """
    texto = str(comando or "")
    if _RE_OFUSCACAO.search(texto):
        return True
    if _RE_OPERADOR_COMUM.search(texto) and _monta_nome_secreto(texto):
        return True
    # junta concatenações simples: '.e'+'nv', ".e" + "nv"
    colado = re.sub(r"[\"']\s*\+\s*[\"']", "", texto)
    for t in (texto, colado, re.sub(r"[\"']", "", colado)):
        if _RE_NOME_NO_TEXTO.search(t):
            return True
    le_conteudo = bool(_RE_LE_CONTEUDO.search(texto))
    for tok in re.findall(r"[^\s|;,&<>()]+", colado):
        limpo = tok.strip("\"'")
        if caminho_protegido(limpo):
            return True
        if _curinga_casa_secreto(limpo):
            # Curinga só de metacaracteres ("*", "?", "*.*") é inofensivo fora de um comando que
            # lê conteúdo ("Format-List *"). Com letras ("j*", ".e*", "pref*") continua sempre barrado.
            if le_conteudo or re.search(r"[A-Za-z0-9_.]", limpo.replace("*", "").replace("?", "")):
                return True
    return False

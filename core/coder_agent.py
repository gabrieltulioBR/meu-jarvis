"""Modo Programador Autônomo do J.A.R.V.I.S. (inspeção de projeto via fd/rg + execução segura de testes/verificadores).

Permite que o J.A.R.V.I.S. atue como engenheiro de software sobre qualquer pasta do PC:
mapeia arquivos, lê código, roda checagens (py_compile, unittest, pytest, node --check) sem shell=True
e devolve diagnóstico estruturado para corrigir bugs em loop até passar.
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile

from core.logger import log_aviso, log_evento, sanitizar_log
from core.tools.documents import resolver_caminho

FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_IGNORAR_DIRS = {".venv", ".piper", "node_modules", ".git", "__pycache__", ".uv-cache", ".webview-test", "dist", "build"}
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_OPENCODE_MAX_TIMEOUT_S = 150
_OPENCODE_MAX_RETORNO_CHARS = 2400
_ROOT_PROJETO = Path(__file__).resolve().parents[1]


def mapear_projeto_codigo(pasta: str = ".", limite: int = 40) -> dict:
    """Mapeia rapidamente a árvore de arquivos de código de um projeto (usa fd quando disponível)."""
    raiz = Path(resolver_caminho(pasta, "") if pasta and pasta != "." else Path.cwd())
    if not raiz.is_dir():
        return {"ok": False, "mensagem": f"Pasta de projeto não encontrada: {raiz}"}

    arquivos = []
    fd_bin = shutil.which("fd")
    if fd_bin:
        try:
            r = subprocess.run(
                [fd_bin, "--type", "f", "--max-results", str(int(limite)), "-E", ".venv", "-E", ".piper", "-E", "node_modules", "-E", ".git", "-E", "__pycache__", ".", str(raiz)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=8,
                shell=False,
                creationflags=FLAGS,
            )
            for ln in (r.stdout or "").splitlines():
                p = Path(ln.strip())
                try:
                    arquivos.append(str(p.relative_to(raiz)))
                except ValueError:
                    arquivos.append(str(p))
        except Exception:
            arquivos = []

    if not arquivos:
        for p in raiz.rglob("*"):
            if any(part in _IGNORAR_DIRS for part in p.parts):
                continue
            if p.is_file():
                try:
                    arquivos.append(str(p.relative_to(raiz)))
                except ValueError:
                    arquivos.append(str(p))
                if len(arquivos) >= int(limite):
                    break

    arquivos.sort()
    resumo = f"Projeto '{raiz.name}' ({len(arquivos)} arquivo(s) mapeado(s)):\n" + "\n".join(f"- {a}" for a in arquivos[:limite])
    return {"ok": True, "raiz": str(raiz), "arquivos": arquivos, "mensagem": resumo}


def validar_projeto_codigo(pasta: str = ".", alvo_arquivo: str = "") -> dict:
    """Valida sintaxe e executa testes automatizados de um projeto Python/JS sem shell=True."""
    raiz = Path(resolver_caminho(pasta, "") if pasta and pasta != "." else Path.cwd())
    if not raiz.is_dir():
        return {"ok": False, "mensagem": f"Pasta de projeto não encontrada: {raiz}"}

    py_venv = raiz / ".venv" / "Scripts" / "python.exe"
    py_exe = str(py_venv) if py_venv.is_file() else sys.executable
    erros = []
    checks = []

    # 1) Sintaxe Python
    if alvo_arquivo:
        arqs_py = [raiz / alvo_arquivo] if str(alvo_arquivo).endswith(".py") else []
        arqs_js = [raiz / alvo_arquivo] if str(alvo_arquivo).endswith((".js", ".mjs", ".cjs")) else []
    else:
        arqs_py = [p for p in raiz.rglob("*.py") if not any(d in _IGNORAR_DIRS for d in p.parts)][:25]
        arqs_js = [p for p in raiz.rglob("*.js") if not any(d in _IGNORAR_DIRS for d in p.parts)][:15]

    if arqs_py:
        r_py = subprocess.run(
            [py_exe, "-m", "py_compile", *[str(p) for p in arqs_py]],
            cwd=str(raiz),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=25,
            shell=False,
            creationflags=FLAGS,
        )
        if r_py.returncode == 0:
            checks.append(f"py_compile OK ({len(arqs_py)} arquivo(s))")
        else:
            erros.append("py_compile falhou:\n" + (r_py.stderr or r_py.stdout)[:1000])

    # 2) Sintaxe JS
    node_bin = shutil.which("node")
    if node_bin and arqs_js:
        ok_js = 0
        for jsf in arqs_js:
            r_js = subprocess.run(
                [node_bin, "--check", str(jsf)],
                cwd=str(raiz),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=10,
                shell=False,
                creationflags=FLAGS,
            )
            if r_js.returncode == 0:
                ok_js += 1
            else:
                erros.append(f"node --check {jsf.name}:\n" + (r_js.stderr or r_js.stdout)[:600])
        if ok_js:
            checks.append(f"node --check OK ({ok_js} arquivo(s))")

    # 3) Testes unitários se existir pasta tests/
    if (raiz / "tests").is_dir() and not erros:
        r_t = subprocess.run(
            [py_exe, "-m", "unittest", "discover", "-s", "tests"],
            cwd=str(raiz),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=60,
            shell=False,
            creationflags=FLAGS,
        )
        saida_t = ((r_t.stdout or "") + "\n" + (r_t.stderr or "")).strip()
        if r_t.returncode == 0:
            checks.append("unittest OK")
        else:
            erros.append("unittest falhou:\n" + saida_t[-1200:])

    ok = len(erros) == 0
    msg = ("Validação aprovada: " + " | ".join(checks)) if ok else ("Erros encontrados na validação:\n" + "\n\n".join(erros))
    return {"ok": ok, "checks": checks, "erros": erros, "mensagem": msg}


def _pastas_permitidas_opencode() -> list[Path]:
    """Pastas de trabalho autorizadas para execução do OpenCode (bloqueia pastas de sistema do Windows)."""
    home = Path.home()
    candidatos = [
        _ROOT_PROJETO,
        Path.cwd(),
        home / "Documents",
        home / "Documentos",
        home / "Desktop",
        home / "Downloads",
        home / "Projects",
        home / "Projetos",
        home / "source",
        Path(tempfile.gettempdir()),
    ]
    permitidas = []
    for c in candidatos:
        try:
            r = c.resolve()
            if r not in permitidas:
                permitidas.append(r)
        except OSError:
            pass
    return permitidas


def validar_pasta_opencode(pasta: str = ".") -> tuple[bool, Path | None, str]:
    """Valida e normaliza o diretório alvo do OpenCode, bloqueando diretórios de sistema ou fora das áreas permitidas."""
    bruto = str(pasta or ".").strip()
    try:
        if bruto in ("", "."):
            alvo = _ROOT_PROJETO.resolve()
        else:
            p = Path(bruto)
            if p.is_absolute():
                alvo = p.resolve()
            else:
                alvo = Path(resolver_caminho(bruto, "")).resolve()
    except Exception as exc:
        return False, None, f"Caminho inválido para o OpenCode: {exc}"

    if not alvo.is_dir():
        return False, None, f"Pasta não encontrada: {alvo}"

    # Bloqueia explicitamente raízes de disco e pastas críticas do Windows
    alvo_low = str(alvo).lower().rstrip("\\/")
    bloqueadas = (
        "c:",
        "c:\\windows",
        "c:\\program files",
        "c:\\program files (x86)",
        "c:\\programdata",
        "c:\\users",
    )
    if alvo_low in bloqueadas or any(alvo_low.startswith(b + "\\") for b in bloqueadas[1:-1]):
        return False, None, f"Acesso bloqueado por segurança: '{alvo}' é uma pasta protegida do sistema."

    permitidas = _pastas_permitidas_opencode()
    for base in permitidas:
        try:
            alvo.relative_to(base)
            return True, alvo, ""
        except ValueError:
            continue
    return (
        False,
        None,
        f"Pasta '{alvo}' fora das áreas permitidas (workspace, Documents, Desktop, Downloads ou Projects).",
    )


def localizar_binario_opencode() -> str | None:
    """Resolve o binário do OpenCode via shutil.which (priorizando shim .cmd/.exe no Windows sem shell=True)."""
    if os.name == "nt":
        for nome in ("opencode.cmd", "opencode.exe", "opencode"):
            achado = shutil.which(nome)
            if achado:
                return achado
        return None
    return shutil.which("opencode")


def _limpar_saida_opencode(texto: str, limite: int = _OPENCODE_MAX_RETORNO_CHARS) -> str:
    limpo = _ANSI_RE.sub("", str(texto or ""))
    limpo = sanitizar_log(limpo).strip()
    if len(limpo) <= limite:
        return limpo
    cab = limpo[: int(limite * 0.45)].rstrip()
    rod = limpo[-int(limite * 0.45) :].lstrip()
    return f"{cab}\n\n[... saída resumida ({len(limpo)} chars) ...]\n\n{rod}"


def delegar_opencode(
    tarefa: str,
    pasta: str = ".",
    modelo: str = "",
    timeout_s: int = _OPENCODE_MAX_TIMEOUT_S,
) -> dict:
    """Delega tarefas estruturadas de código/refatoração para o OpenCode CLI sob demanda (0 MB em repouso, shell=False)."""
    prompt_tarefa = " ".join(str(tarefa or "").split()).strip()
    if len(prompt_tarefa) < 4:
        return {"ok": False, "mensagem": "Informe uma descrição clara da tarefa de código para delegar ao OpenCode."}

    ok_dir, raiz, motivo_dir = validar_pasta_opencode(pasta)
    if not ok_dir or raiz is None:
        log_aviso("coder.opencode", f"Pasta bloqueada/inválida: {pasta} ({motivo_dir})")
        return {"ok": False, "mensagem": motivo_dir}

    bin_oc = localizar_binario_opencode()
    if not bin_oc:
        return {
            "ok": False,
            "mensagem": "OpenCode CLI não encontrado no PATH. Instale com `npm i -g opencode-ai` ou execute manualmente.",
        }

    # No Windows, shims .cmd exigem ser invocados diretamente (lista + shell=False funciona com .cmd no CreateProcess/cmd)
    if bin_oc.lower().endswith(".ps1"):
        pwsh = shutil.which("pwsh") or shutil.which("powershell")
        if not pwsh:
            return {"ok": False, "mensagem": "Shim .ps1 do OpenCode encontrado sem PowerShell disponível."}
        cmd = [pwsh, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", bin_oc, "run", "--archived"]
    else:
        cmd = [bin_oc, "run", "--archived"]

    mod_limpo = str(modelo or "").strip()
    if mod_limpo and re.fullmatch(r"[A-Za-z0-9._:/#-]{2,120}", mod_limpo):
        cmd.extend(["--model", mod_limpo])
    cmd.append(prompt_tarefa[:2000])

    limite_to = max(15, min(_OPENCODE_MAX_TIMEOUT_S, int(timeout_s or _OPENCODE_MAX_TIMEOUT_S)))
    log_evento("coder.opencode", f"Delegando tarefa em '{raiz.name}' (timeout={limite_to}s)")
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(raiz),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=limite_to,
            shell=False,
            creationflags=FLAGS,
        )
    except subprocess.TimeoutExpired as exc:
        parcial = _limpar_saida_opencode((exc.stdout or "") + "\n" + (exc.stderr or ""), limite=800)
        log_aviso("coder.opencode", f"Timeout de {limite_to}s ao executar OpenCode em '{raiz.name}'")
        return {
            "ok": False,
            "timeout": True,
            "pasta": str(raiz),
            "mensagem": f"OpenCode excedeu o tempo limite de {limite_to}s em '{raiz.name}'."
            + (f"\nSaída parcial:\n{parcial}" if parcial else ""),
        }
    except OSError as exc:
        return {"ok": False, "pasta": str(raiz), "mensagem": f"Falha ao iniciar OpenCode CLI: {exc}"}

    bruto = ((proc.stdout or "").strip() or (proc.stderr or "").strip())
    saida = _limpar_saida_opencode(bruto)
    ok = proc.returncode == 0
    if not saida:
        saida = "OpenCode concluiu sem saída textual." if ok else f"OpenCode encerrou com código {proc.returncode}."
    return {
        "ok": ok,
        "returncode": int(proc.returncode),
        "pasta": str(raiz),
        "binario": bin_oc,
        "mensagem": f"[OpenCode • {raiz.name}]\n{saida}",
    }

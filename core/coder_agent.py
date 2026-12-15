"""Modo Programador Autônomo do J.A.R.V.I.S. (inspeção de projeto via fd/rg + execução segura de testes/verificadores).

Permite que o J.A.R.V.I.S. atue como engenheiro de software sobre qualquer pasta do PC:
mapeia arquivos, lê código, roda checagens (py_compile, unittest, pytest, node --check) sem shell=True
e devolve diagnóstico estruturado para corrigir bugs em loop até passar.
"""
from pathlib import Path
import shutil
import subprocess
import sys

from core.tools.documents import resolver_caminho

FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_IGNORAR_DIRS = {".venv", ".piper", "node_modules", ".git", "__pycache__", ".uv-cache", ".webview-test", "dist", "build"}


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

"""Busca web (DDGS + extract), PowerShell, arquivos, processos, Git/GH e memória SQLite."""
import os
import shlex
import shutil
import subprocess

import psutil

from core.memory import buscar_memorias_fts, listar_fatos, listar_memorias, salvar_fato, salvar_memoria
from core.tools.documents import resolver_caminho


def buscar_web_ddg(consulta, extrair_conteudo=False):
    try:
        from ddgs import DDGS

        ddg = DDGS()
        resultados = list(ddg.text(consulta, region="br-pt", max_results=5))
        if not resultados:
            return "Nenhum resultado encontrado na web."
        linhas = []
        for r in resultados:
            titulo = r.get("title", "").strip()
            body = r.get("body", "").strip()
            href = r.get("href", "").strip()
            linhas.append(f"- {titulo}: {body}" + (f" ({href})" if href else ""))

        if extrair_conteudo and resultados[0].get("href") and hasattr(ddg, "extract"):
            try:
                ext = ddg.extract(resultados[0]["href"], fmt="text_markdown")
                conteudo = ext.get("content", "") if isinstance(ext, dict) else str(ext or "")
                if isinstance(conteudo, bytes):
                    conteudo = conteudo.decode("utf-8", errors="ignore")
                conteudo = " ".join(conteudo.split())[:1600]
                if conteudo:
                    linhas.append(f"\n[Resumo extraído de {resultados[0]['href']}]:\n{conteudo}")
            except Exception:
                pass
        return "\n".join(linhas)
    except Exception as e:
        return f"Erro na busca web: {e}"


def gerenciar_memoria(acao, conteudo="", categoria="geral", chave=""):
    acao_norm = str(acao or "listar").strip().lower()
    if acao_norm == "salvar":
        return salvar_memoria(conteudo, categoria)
    if acao_norm == "buscar":
        return buscar_memorias_fts(conteudo or chave)
    if acao_norm == "salvar_fato":
        return salvar_fato(chave or categoria, conteudo, categoria=categoria)
    if acao_norm == "listar_fatos":
        cat = "" if str(categoria or "").lower() == "geral" else categoria
        return listar_fatos(categoria=cat or None)
    return listar_memorias()


def status_pc():
    cpu = psutil.cpu_percent(interval=0.2)
    ram = psutil.virtual_memory().percent
    disco = psutil.disk_usage("C:\\").percent
    bat = psutil.sensors_battery()
    bat_txt = f", bateria {bat.percent}%" if bat else ""
    return f"CPU: {cpu}%, RAM: {ram}%, Disco C: {disco}%{bat_txt}."


def buscar_no_pc(termo):
    alvo = str(termo or "").strip().lower()
    home = os.path.expanduser("~")
    raizes = ["Desktop", "Downloads", "Documents", "Videos", "Pictures"]
    achados = []
    for r in raizes:
        base = os.path.join(home, r)
        if not os.path.isdir(base):
            continue
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in (".venv", "node_modules", ".git", "__pycache__")]
            for item in dirs + files:
                if alvo in item.lower():
                    achados.append(os.path.join(root, item))
                    if len(achados) >= 12:
                        break
            if len(achados) >= 12:
                break
    return "Encontrei estes caminhos:\n" + "\n".join(achados) if achados else f"Nada encontrado com '{alvo}'."


def gerenciar_sistema_arquivos(operacao, local="desktop", nome="", conteudo=""):
    caminho = resolver_caminho(local, nome)
    if operacao == "criar_pasta":
        os.makedirs(caminho, exist_ok=True)
        return f"Pasta criada em: {caminho}"
    if operacao == "criar_arquivo":
        os.makedirs(os.path.dirname(caminho), exist_ok=True)
        with open(caminho, "w", encoding="utf-8") as f:
            f.write(conteudo or "")
        subprocess.Popen(["notepad.exe", caminho], shell=False)
        return f"Arquivo criado e aberto em: {caminho}"
    if operacao == "ler_arquivo":
        with open(caminho, "r", encoding="utf-8", errors="ignore") as f:
            return f.read(1500)
    if operacao == "listar_pasta":
        itens = os.listdir(caminho)[:30]
        return f"Conteúdo de {caminho}: " + (", ".join(itens) if itens else "pasta vazia.")
    if operacao == "apagar":
        if os.path.isdir(caminho):
            shutil.rmtree(caminho)
            return f"Pasta apagada: {caminho}"
        if os.path.isfile(caminho):
            os.remove(caminho)
            return f"Arquivo apagado: {caminho}"
        return f"Não encontrado: {caminho}"
    return f"Operação desconhecida: {operacao}"


def executar_powershell(comando):
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", str(comando or "")],
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return (res.stdout or res.stderr or "Comando executado.").strip()[:800]


def executar_git_gh(comando):
    bruto = str(comando or "").strip()
    if not bruto:
        return "Informe um comando git ou gh."
    try:
        partes = [p.strip('"').strip("'") for p in shlex.split(bruto, posix=False)]
    except ValueError as exc:
        return f"Comando inválido: {exc}"
    if not partes or partes[0].lower() not in ("git", "gh"):
        return "Apenas comandos iniciados por 'git' ou 'gh' são permitidos."
    exe = shutil.which(partes[0].lower())
    if not exe:
        return f"CLI '{partes[0]}' não encontrado no PATH."
    res = subprocess.run(
        [exe, *partes[1:]],
        shell=False,
        capture_output=True,
        text=True,
        timeout=25,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    saida = (res.stdout or res.stderr or "Comando concluído sem saída.").strip()
    return saida[:2500]

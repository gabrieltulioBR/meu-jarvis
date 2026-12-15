"""Busca web (DDGS + extract), PowerShell, arquivos, processos, Git/GH e memória SQLite."""
import os
import shlex
import shutil
import subprocess

import psutil

from datetime import datetime, timedelta
import re
import time

from core.memory import (
    buscar_memorias_fts,
    criar_lembrete_db,
    listar_fatos,
    listar_lembretes_pendentes,
    listar_memorias,
    salvar_fato,
    salvar_memoria,
)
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




def diagnosticar_sistema():
    """Retorna diagnóstico natural completo: CPU, RAM + top 5 processos, Disco C, rede, energia e worker 3.12."""
    from core.ai_worker import worker_status_resumo
    from core.connectivity import status_rede

    cpu = psutil.cpu_percent(interval=0.15)
    vm = psutil.virtual_memory()
    ram_total = vm.total / (1024 ** 3)
    ram_usada = vm.used / (1024 ** 3)
    ram_livre = vm.available / (1024 ** 3)

    disco = psutil.disk_usage("C:\\")
    disco_livre = disco.free / (1024 ** 3)

    procs = []
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            mem_mb = (p.info["memory_info"].rss or 0) / (1024 ** 2)
            nome = p.info.get("name") or "?"
            if mem_mb >= 10:
                procs.append((mem_mb, nome))
        except Exception:
            continue
    procs.sort(reverse=True)
    top5 = [f"{nome} ({mb:.0f} MB)" for mb, nome in procs[:5]]

    bat = psutil.sensors_battery()
    if bat is None:
        energia = "ligado na tomada"
    else:
        energia = f"{round(bat.percent)}% ({'carregando' if bat.power_plugged else 'na bateria'})"

    rede = status_rede()
    worker_st = worker_status_resumo()
    top_txt = ", ".join(top5) if top5 else "sem leitura de processos"
    return (
        f"CPU em {cpu:.0f}%, RAM em {vm.percent:.0f}% ({ram_usada:.1f} GB usados de {ram_total:.1f} GB, "
        f"{ram_livre:.1f} GB livres). Maiores consumos: {top_txt}. "
        f"Disco C tem {disco_livre:.1f} GB livres ({disco.percent:.0f}% usado). "
        f"Rede {rede}, energia {energia} e worker Python 3.12 {worker_st}."
    )


def agendar_lembrete(acao="criar", texto="", minutos=0, horario=""):
    """Cria ou lista lembretes persistidos no SQLite (suporta contagem regressiva em minutos ou horário HH:MM)."""
    acao_norm = str(acao or "criar").strip().lower()
    if acao_norm == "listar":
        pendentes = listar_lembretes_pendentes()
        if not pendentes:
            return "Não há lembretes pendentes no momento."
        return "Lembretes pendentes:\n" + "\n".join(f"- [{h}] {txt}" for _, txt, _, h in pendentes[:10])

    msg = str(texto or "").strip()
    if not msg:
        return "Informe o texto do lembrete."

    agora = datetime.now()
    alvo_dt = None
    mins = float(minutos or 0)
    if mins > 0:
        alvo_dt = agora + timedelta(minutes=mins)
    elif horario:
        m_h = re.search(r"(\d{1,2})[:h](\d{2})?", str(horario).strip(), re.I)
        if m_h:
            hh = max(0, min(23, int(m_h.group(1))))
            mm = max(0, min(59, int(m_h.group(2) or 0)))
            alvo_dt = agora.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if alvo_dt <= agora:
                alvo_dt += timedelta(days=1)

    if alvo_dt is None:
        return "Informe quantos minutos (ex: minutos=20) ou o horário (ex: horario='19:00')."

    horario_str = alvo_dt.strftime("%H:%M")
    criar_lembrete_db(msg, alvo_dt.timestamp(), horario_str)
    return f"Lembrete agendado para {horario_str}: {msg}."


def status_pc():
    cpu = psutil.cpu_percent(interval=0.2)
    ram = psutil.virtual_memory().percent
    disco = psutil.disk_usage("C:\\").percent
    bat = psutil.sensors_battery()
    bat_txt = f", bateria {bat.percent}%" if bat else ""
    return f"CPU: {cpu}%, RAM: {ram}%, Disco C: {disco}%{bat_txt}."


def buscar_no_pc(termo):
    alvo = str(termo or "").strip()
    if not alvo:
        return "Informe o nome do arquivo ou pasta para buscar."
    home = os.path.expanduser("~")
    raizes = [os.path.join(home, r) for r in ("Desktop", "Downloads", "Documents", "Videos", "Pictures") if os.path.isdir(os.path.join(home, r))]
    achados = []

    # Usa fd (Rust, ultrarrápido) se instalado no Windows, com fallback transparente para os.walk
    fd_bin = shutil.which("fd")
    if fd_bin and raizes:
        try:
            res = subprocess.run(
                [fd_bin, "-i", "--max-results", "12", "-E", ".venv", "-E", "node_modules", "-E", ".git", alvo, *raizes],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=8,
                shell=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            achados = [ln.strip() for ln in (res.stdout or "").splitlines() if ln.strip()][:12]
        except Exception:
            achados = []

    if not achados:
        alvo_low = alvo.lower()
        for base in raizes:
            for root, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if d not in (".venv", "node_modules", ".git", "__pycache__")]
                for item in dirs + files:
                    if alvo_low in item.lower():
                        achados.append(os.path.join(root, item))
                        if len(achados) >= 12:
                            break
                if len(achados) >= 12:
                    break
    return "Encontrei estes caminhos:\n" + "\n".join(achados) if achados else f"Nada encontrado com '{alvo}'."


def buscar_texto_arquivos(termo, pasta="."):
    """Busca texto ou código dentro de arquivos em milissegundos usando ripgrep (rg) sem shell=True (com fallback Python)."""
    q = str(termo or "").strip()
    if not q:
        return "Informe o texto ou trecho de código que deseja procurar."
    alvo_dir = str(resolver_caminho(pasta, "") if pasta and pasta != "." else os.getcwd())
    if not os.path.exists(alvo_dir):
        return f"Pasta não encontrada: {alvo_dir}"

    rg_bin = shutil.which("rg")
    if not rg_bin:
        cand_winget = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links", "rg.exe")
        if os.path.isfile(cand_winget):
            rg_bin = cand_winget

    if rg_bin:
        try:
            res = subprocess.run(
                [
                    rg_bin, "-n", "-i", "--max-count", "3", "--max-filesize", "2M",
                    "--glob", "!.venv/**", "--glob", "!node_modules/**", "--glob", "!.git/**",
                    q, alvo_dir,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=10,
                shell=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            linhas = [ln.strip() for ln in (res.stdout or "").splitlines() if ln.strip()][:20]
            if not linhas:
                return f"Nenhuma ocorrência de '{q}' encontrada em {alvo_dir}."
            return f"Ocorrências de '{q}':\n" + "\n".join(linhas)
        except Exception:
            pass

    # Fallback nativo em Python caso rg não esteja no PATH
    q_low = q.lower()
    linhas = []
    for root, dirs, files in os.walk(alvo_dir):
        dirs[:] = [d for d in dirs if d not in (".venv", ".piper", "node_modules", ".git", "__pycache__")]
        for fn in files:
            caminho = os.path.join(root, fn)
            try:
                if os.path.getsize(caminho) > 2 * 1024 * 1024:
                    continue
                with open(caminho, "r", encoding="utf-8", errors="ignore") as f:
                    achados_arq = 0
                    for num, linha in enumerate(f, start=1):
                        if q_low in linha.lower():
                            linhas.append(f"{caminho}:{num}:{linha.strip()[:160]}")
                            achados_arq += 1
                            if achados_arq >= 3 or len(linhas) >= 20:
                                break
            except OSError:
                continue
            if len(linhas) >= 20:
                break
        if len(linhas) >= 20:
            break
    if not linhas:
        return f"Nenhuma ocorrência de '{q}' encontrada em {alvo_dir}."
    return f"Ocorrências de '{q}':\n" + "\n".join(linhas)


def gerenciar_sistema_arquivos(operacao, local="desktop", nome="", conteudo=""):
    caminho = resolver_caminho(local, nome)
    try:
        if operacao == "criar_pasta":
            os.makedirs(caminho, exist_ok=True)
            return f"Pasta criada em: {caminho}"
        if operacao == "criar_arquivo":
            os.makedirs(os.path.dirname(caminho), exist_ok=True)
            with open(caminho, "w", encoding="utf-8") as f:
                f.write(conteudo or "")
            ext = os.path.splitext(caminho)[1].lower()
            if ext in (".html", ".htm"):
                try:
                    os.startfile(caminho)
                except OSError:
                    pass
                return f"Página HTML criada e aberta no navegador: {caminho}"
            if ext in (".txt", ".log"):
                subprocess.Popen(["notepad.exe", caminho], shell=False)
                return f"Arquivo criado e aberto em: {caminho}"
            return f"Arquivo criado com sucesso em: {caminho}"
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
    except PermissionError:
        return (
            f"Sem permissão do Windows para acessar '{caminho}' (WinError 5). "
            "Abra Configurações & Voz e clique em 'Reiniciar como Administrador' (ou use Iniciar-Jarvis-Admin.cmd) para liberar acesso completo ao sistema."
        )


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

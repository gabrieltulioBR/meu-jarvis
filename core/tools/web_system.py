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
from core.segredos import MOTIVO_BLOQUEIO, caminho_protegido, comando_toca_arquivo_protegido, sanitizar_segredos
from core.tools.documents import resolver_caminho


_PALAVRAS_PERGUNTA = re.compile(
    r"^(?:qual|quais|quem|quando|onde|como|quanto|quantos|o que|me diga|pesquise|pesquisar|busque|procure)\b"
    r"(?:\s+(?:é|e|são|sao|foi|o|a|os|as|na web|sobre))*\s*",
    re.I,
)


def _ddg_text_resiliente(ddg, consulta: str) -> list:
    """O DuckDuckGo devolve 'No results found' de forma intermitente: tenta variações antes de desistir."""
    simples = _PALAVRAS_PERGUNTA.sub("", str(consulta or "")).strip(" ?.!") or consulta
    # Obs.: não usar "wt-wt" — o backend Wikipedia do ddgs resolve wt.wikipedia.org (DNSError).
    tentativas = [(consulta, "br-pt"), (simples, "br-pt"), (consulta, "us-en"), (simples, "us-en")]
    vistas = set()
    ultimo_erro = None
    for q, regiao in tentativas:
        if (q, regiao) in vistas:
            continue
        vistas.add((q, regiao))
        try:
            res = list(ddg.text(q, region=regiao, max_results=5))
            if res:
                return res
        except Exception as exc:  # DDGSException/RatelimitException/TimeoutException
            ultimo_erro = exc
            time.sleep(0.6)
    if ultimo_erro is not None:
        raise ultimo_erro
    return []


def buscar_web_ddg(consulta, extrair_conteudo=False):
    try:
        from ddgs import DDGS

        ddg = DDGS()
        resultados = _ddg_text_resiliente(ddg, consulta)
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
    if caminho_protegido(alvo_dir):
        return f"Bloqueado: {MOTIVO_BLOQUEIO}: {alvo_dir}"
    if not os.path.isdir(alvo_dir):
        return f"A busca precisa de uma pasta, não de um arquivo: {alvo_dir}"

    rg_bin = shutil.which("rg")
    if not rg_bin:
        cand_winget = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links", "rg.exe")
        if os.path.isfile(cand_winget):
            rg_bin = cand_winget

    if rg_bin:
        try:
            res = subprocess.run(
                [
                    rg_bin, "-n", "-i", "-F", "--with-filename", "--no-heading", "--max-count", "3", "--max-filesize", "2M",
                    "--glob", "!.venv/**", "--glob", "!node_modules/**", "--glob", "!.git/**",
                    "--glob", "!.env", "--glob", "!.env.*", "--glob", "!jarvis_memory.db*",
                    "--glob", "!preferencias.json", "--glob", "!owner_voice.json",
                    "--glob", "!owner_face.jpg", "--glob", "!biometric_vault*", "--glob", "!biometric_vault*/**",
                    "-e", q, "--", alvo_dir,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=10,
                shell=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            linhas = []
            for ln in (res.stdout or "").splitlines():
                m = re.match(r"^((?:[A-Za-z]:)?[^:]+):\d+:", ln.strip())
                # Falha fechada: linha sem "caminho:número:" legível ou de arquivo protegido é descartada.
                if m and not caminho_protegido(m.group(1)):
                    linhas.append(sanitizar_segredos(ln.strip()))
            linhas = linhas[:20]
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
            if caminho_protegido(caminho):
                continue
            try:
                if os.path.getsize(caminho) > 2 * 1024 * 1024:
                    continue
                with open(caminho, "r", encoding="utf-8", errors="ignore") as f:
                    achados_arq = 0
                    for num, linha in enumerate(f, start=1):
                        if q_low in linha.lower():
                            linhas.append(sanitizar_segredos(f"{caminho}:{num}:{linha.strip()[:160]}"))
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


def gerenciar_sistema_arquivos(operacao, local="desktop", nome="", conteudo="", confirmar=""):
    """Compat (retorna texto). O agente usa gerenciar_sistema_arquivos_estruturado (ok real)."""
    return gerenciar_sistema_arquivos_estruturado(operacao, local, nome, conteudo, confirmar)["resumo"]


def _escrever_verificado(caminho: str, conteudo: str) -> int:
    """Grava UTF-8 e RELÊ o arquivo: só retorna se o conteúdo no disco bate com o pedido."""
    pasta = os.path.dirname(caminho)
    if pasta:
        os.makedirs(pasta, exist_ok=True)
    with open(caminho, "w", encoding="utf-8", newline="") as f:
        f.write(conteudo or "")
    with open(caminho, "r", encoding="utf-8", newline="") as f:
        if f.read() != (conteudo or ""):
            raise OSError(f"Verificação falhou: o conteúdo gravado em {caminho} não confere.")
    return os.path.getsize(caminho)


def gerenciar_sistema_arquivos_estruturado(operacao, local="desktop", nome="", conteudo="", confirmar=""):
    """Operações de arquivo com contrato {ok, resumo, dados, proximo_passo} e ok VERIFICADO.

    - Path traversal ('..') bloqueado.
    - Destrutivo (apagar, ou criar_arquivo sobre arquivo existente) só com confirmar='SIM'.
    - editar_arquivo guarda cópia '<arquivo>.bak' antes de sobrescrever.
    """
    operacao = str(operacao or "").strip().lower()
    caminho = resolver_caminho(local, nome)
    confirmado = str(confirmar or "").strip().upper() == "SIM"

    def r(ok, resumo, proximo="", **dados):
        dados.setdefault("caminho", caminho)
        dados.setdefault("operacao", operacao)
        return _resposta_powershell(ok, resumo, dados=dados, proximo_passo=proximo)

    if not _caminho_permitido(caminho):
        return r(False, f"Caminho não permitido (possível traversal via '..'): {caminho}")
    if caminho_protegido(caminho):
        return r(False, f"Bloqueado: {MOTIVO_BLOQUEIO}: {caminho}")
    try:
        if operacao == "criar_pasta":
            os.makedirs(caminho, exist_ok=True)
            return r(os.path.isdir(caminho), f"Pasta criada em: {caminho}")
        if operacao == "criar_arquivo":
            if os.path.isfile(caminho) and os.path.getsize(caminho) > 0 and not confirmado:
                return r(
                    False,
                    f"Arquivo já existe e NÃO foi alterado: {caminho}",
                    "Peça confirmação ao usuário e repita com confirmar='SIM', ou use editar_arquivo.",
                    confirmacao_necessaria=True,
                )
            tamanho = _escrever_verificado(caminho, conteudo)
            ext = os.path.splitext(caminho)[1].lower()
            if ext in (".html", ".htm"):
                try:
                    os.startfile(caminho)
                except OSError:
                    pass
                return r(True, f"Página HTML criada e aberta no navegador: {caminho}", bytes=tamanho)
            if ext in (".txt", ".log"):
                subprocess.Popen(["notepad.exe", caminho], shell=False)
                return r(True, f"Arquivo criado e aberto em: {caminho}", bytes=tamanho)
            return r(True, f"Arquivo criado com sucesso em: {caminho} ({tamanho} bytes)", bytes=tamanho)
        if operacao == "editar_arquivo":
            backup = ""
            if os.path.isfile(caminho):
                backup = caminho + ".bak"
                shutil.copy2(caminho, backup)
            tamanho = _escrever_verificado(caminho, conteudo)
            extra = f" (cópia anterior em {backup})" if backup else ""
            return r(True, f"Arquivo editado em: {caminho} ({tamanho} bytes){extra}", bytes=tamanho, backup=backup)
        if operacao == "ler_arquivo":
            if not os.path.isfile(caminho):
                return r(False, f"Arquivo não encontrado: {caminho}")
            with open(caminho, "r", encoding="utf-8", errors="ignore") as f:
                texto = f.read(4000)
            return r(True, texto if texto else "(arquivo vazio)", bytes=os.path.getsize(caminho))
        if operacao == "listar_pasta":
            try:
                todos = os.listdir(caminho)
            except (FileNotFoundError, NotADirectoryError):
                return r(False, f"Pasta não encontrada: {caminho}")
            itens = todos[:60]
            mais = f" (+{len(todos) - 60} itens)" if len(todos) > 60 else ""
            return r(True, f"Conteúdo de {caminho}: " + (", ".join(itens) if itens else "pasta vazia.") + mais, total=len(todos))
        if operacao == "apagar":
            if not os.path.exists(caminho):
                return r(False, f"Não encontrado (nada foi apagado): {caminho}")
            if not confirmado:
                tipo = "a pasta inteira" if os.path.isdir(caminho) else "o arquivo"
                return r(
                    False,
                    f"Apagar {tipo} '{caminho}' exige confirmação. NADA foi apagado.",
                    "Pergunte ao usuário; só repita com confirmar='SIM' se ele confirmar.",
                    confirmacao_necessaria=True,
                )
            if os.path.isdir(caminho):
                shutil.rmtree(caminho)
            else:
                os.remove(caminho)
            ok = not os.path.exists(caminho)
            return r(ok, f"{'Apagado' if ok else 'Falha ao apagar'}: {caminho}")
        return r(False, f"Operação desconhecida: {operacao}")
    except PermissionError:
        return r(
            False,
            f"Sem permissão do Windows para acessar '{caminho}' (WinError 5). "
            "Abra Configurações & Voz e clique em 'Reiniciar como Administrador' (ou use Iniciar-Jarvis-Admin.cmd) para liberar acesso completo ao sistema.",
        )
    except OSError as exc:
        return r(False, f"Falha em {operacao} '{caminho}': {exc}")


_PADROES_DESTRUTIVOS = re.compile(
    r"\b(?:del|erase|rmdir|deltree|remove-item|clear-recyclebin|rm\b|ri\b)(?=\s|$)"
    r"|\b(?:format|shutdown|stop-computer|restart-computer|diskpart|fdisk|bcdedit)\b"
    r"|\breg\s+delete\b"
    r"|\bnet\s+stop\b"
    r"|\bsc\s+(?:stop|delete)\b"
    r"|\bwsl\s+--uninstall\b",
    re.I,
)


def _caminho_permitido(caminho: str) -> bool:
    """Rejeita tentativa de path traversal (segmentos '..') mas permite caminhos absolutos legítimos.

    O J.A.R.V.I.S. opera sem prisão de pastas (o usuário pode editar/ler em qualquer pasta),
    então não restringimos a raiz; apenas bloqueamos escapes via '..' que são o vetor de traversal.
    A verificacao e feita nos componentes crus (antes de normpath) para nao deixar o '..' ser
    dissolvido pela normalizacao.
    """
    if not caminho:
        return False
    partes = caminho.replace("\\", "/").split("/")
    return ".." not in partes


def _resposta_powershell(ok, resumo, dados=None, proximo_passo=""):
    """Contrato {ok, resumo, dados, proximo_passo} compatível com resposta_estruturada."""
    return {
        "ok": bool(ok),
        "resumo": str(resumo or "").strip(),
        "dados": dados if isinstance(dados, dict) else {},
        "proximo_passo": str(proximo_passo or "").strip(),
    }


def executar_powershell(comando, confirmar=""):
    """Executa comando PowerShell e retorna stdout, stderr e exit_code separados.

    Comandos destrutivos (del, rmdir, format, shutdown, remove-item e similares)
    só executam quando confirmar="SIM".
    """
    comando = str(comando or "").strip()
    if not comando:
        return _resposta_powershell(False, "Informe um comando PowerShell.")
    if comando_toca_arquivo_protegido(comando):
        return _resposta_powershell(
            False,
            f"Comando bloqueado: {MOTIVO_BLOQUEIO}.",
            dados={"comando": comando, "bloqueado": True},
        )
    if _PADROES_DESTRUTIVOS.search(comando) and str(confirmar or "").strip().upper() != "SIM":
        return _resposta_powershell(
            False,
            f"Comando destrutivo bloqueado (confirmação necessária): {comando[:100]}",
            dados={
                "comando": comando,
                "confirmacao_necessaria": True,
                "motivo": "comando destrutivo (exclusão, formatação, desligamento ou similar)",
            },
            proximo_passo="Repita o comando com confirmar='SIM' para executar, ou ignore para cancelar.",
        )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", comando],
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        stdout = (res.stdout or "").strip()
        stderr = (res.stderr or "").strip()
        dados = {"comando": comando, "stdout": stdout, "stderr": stderr, "exit_code": res.returncode}
        if stdout or stderr:
            resumo = f"SAÍDA (exit_code={res.returncode}):\nSTDOUT: {stdout[:400]}\nSTDERR: {stderr[:400]}"
        else:
            resumo = f"SAÍDA (exit_code={res.returncode}): Comando executado sem saída."
        return _resposta_powershell(res.returncode == 0, resumo[:800], dados=dados)
    except subprocess.TimeoutExpired as exc:
        stdout = (
            (exc.stdout or b"").decode("utf-8", errors="ignore").strip()
            if exc.stdout
            else ""
        )
        stderr = (
            (exc.stderr or b"").decode("utf-8", errors="ignore").strip()
            if exc.stderr
            else ""
        )
        dados = {
            "comando": comando,
            "stdout": stdout,
            "stderr": stderr,
            "exit_code": -1,
            "timeout_expirado": True,
        }
        resumo = (stdout or stderr or "Comando excedeu o limite de 15 s e foi interrompido.")[:800]
        return _resposta_powershell(False, f"TIMEOUT (15s): {resumo}", dados=dados, proximo_passo="")
    except Exception as exc:
        return _resposta_powershell(
            False, f"Falha ao executar PowerShell: {exc}", dados={"comando": comando, "exit_code": None}
        )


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

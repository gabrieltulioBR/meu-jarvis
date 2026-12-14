import os
import re
import html
import glob
import json
import shutil
import ctypes
import subprocess
import urllib.parse
from pathlib import Path
import psutil
import requests
from PIL import ImageGrab

from core.memory import salvar_memoria, listar_memorias

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "criar_pdf",
            "description": "Gera um arquivo PDF formatado em português com título e conteúdo e abre na tela imediatamente.",
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string", "description": "Título principal do documento PDF."},
                    "conteudo": {"type": "string", "description": "Conteúdo completo do PDF (use # para subtítulos e - para tópicos)."},
                    "nome_arquivo": {"type": "string", "description": "Nome do arquivo PDF (ex: relatorio.pdf)."},
                    "local": {"type": "string", "description": "'desktop', 'documentos', 'downloads' ou caminho completo.", "default": "desktop"}
                },
                "required": ["titulo", "conteudo", "nome_arquivo"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "ler_arquivo",
            "description": "Lê o conteúdo de qualquer arquivo do PC (PDF, Word .docx, Excel .xlsx, PowerPoint .pptx, CSV, TXT, HTML, código ou áudio) convertendo para Markdown limpo.",
            "parameters": {
                "type": "object",
                "properties": {
                    "caminho": {"type": "string", "description": "Caminho completo ou relativo à pasta do usuário (ex: Desktop/arquivo.pdf ou Downloads/planilha.xlsx)."}
                },
                "required": ["caminho"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "pesquisar_web",
            "description": "Pesquisa na internet em tempo real para responder perguntas atuais ou desconhecidas.",
            "parameters": {
                "type": "object",
                "properties": {"consulta": {"type": "string"}},
                "required": ["consulta"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_memoria",
            "description": "Salva ou consulta memórias permanentes do Gabriel.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["salvar", "listar"]},
                    "conteudo": {"type": "string"},
                    "categoria": {"type": "string"}
                },
                "required": ["acao"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "status_pc",
            "description": "Retorna CPU, RAM, disco C e bateria.",
            "parameters": {"type": "object", "properties": {}}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "controlar_midia",
            "description": "Controla volume ou reprodução de mídia no Windows.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["volume_up", "volume_down", "mute", "play_pause", "next", "prev"]}
                },
                "required": ["acao"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "abrir_app",
            "description": "Abre QUALQUER aplicativo instalado no Windows (inclusive Minecraft Launcher, apps da Microsoft Store, Premiere, VS Code, jogos), sites ou pesquisas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "alvo": {"type": "string", "description": "Nome do app (ex: Minecraft, Spotify, Premiere), URL ou termo."},
                    "tipo": {"type": "string", "enum": ["app", "youtube", "google", "whatsapp_ligar"], "default": "app"}
                },
                "required": ["alvo"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_no_pc",
            "description": "Faz uma busca bruta por arquivos ou pastas no computador do Gabriel (Desktop, Downloads, Documentos, Vídeos, Imagens).",
            "parameters": {
                "type": "object",
                "properties": {
                    "termo": {"type": "string", "description": "Parte do nome do arquivo ou pasta para procurar."}
                },
                "required": ["termo"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_sistema_arquivos",
            "description": "Cria pastas, cria/edita arquivos, lê arquivos, lista diretórios ou apaga itens no local exato.",
            "parameters": {
                "type": "object",
                "properties": {
                    "operacao": {"type": "string", "enum": ["criar_pasta", "criar_arquivo", "ler_arquivo", "listar_pasta", "apagar"]},
                    "local": {"type": "string", "description": "'downloads', 'desktop', 'documentos', 'imagens', 'videos', ou caminho completo."},
                    "nome": {"type": "string"},
                    "conteudo": {"type": "string"}
                },
                "required": ["operacao", "local"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "executar_powershell",
            "description": "Executa qualquer comando PowerShell no Windows e retorna a saída.",
            "parameters": {
                "type": "object",
                "properties": {"comando": {"type": "string"}},
                "required": ["comando"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "tirar_print",
            "description": "Tira um print da tela atual e salva na Área de Trabalho.",
            "parameters": {"type": "object", "properties": {}}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "desligar_jarvis",
            "description": "Encerra e fecha o próprio aplicativo do J.A.R.V.I.S.",
            "parameters": {"type": "object", "properties": {}}
        }
    }
]

def _resolver_caminho(local, nome=""):
    home = os.path.expanduser("~")
    mapa = {
        "downloads": os.path.join(home, "Downloads"),
        "download": os.path.join(home, "Downloads"),
        "desktop": os.path.join(home, "Desktop"),
        "area de trabalho": os.path.join(home, "Desktop"),
        "área de trabalho": os.path.join(home, "Desktop"),
        "documentos": os.path.join(home, "Documents"),
        "documents": os.path.join(home, "Documents"),
        "imagens": os.path.join(home, "Pictures"),
        "videos": os.path.join(home, "Videos"),
        "vídeos": os.path.join(home, "Videos"),
    }
    base = mapa.get((local or "").strip().lower(), local)
    if not base or not os.path.isabs(base):
        base = os.path.join(home, "Desktop")
    return os.path.join(base, nome.strip()) if nome and nome.strip() else base

def _abrir_via_startapps(nome_app):
    # Busca em TODOS os apps do Windows (Store/UWP + Win32, incluindo Minecraft Launcher)
    termo = re.sub(r"[\x00-\x1f*?\[\]`$'\";|&<>(){}]", "", str(nome_app or "")).strip()
    if not termo:
        return None
    ps = (
        "$t = $env:JARVIS_APP_SEARCH; "
        "Get-StartApps | Where-Object { $_.Name -like ('*' + $t + '*') } "
        "| Select-Object -First 1 Name, AppID | ConvertTo-Json"
    )
    env = {**os.environ, "JARVIS_APP_SEARCH": termo}
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, text=True, timeout=10, env=env,
        creationflags=subprocess.CREATE_NO_WINDOW
    )
    saida = (res.stdout or "").strip()
    if saida:
        try:
            app = json.loads(saida)
            if isinstance(app, list):
                app = app[0]
            app_id = str(app.get("AppID") or "").strip()
            app_nome = app.get("Name")
            if app_id and not re.search(r"[\x00-\x1f\"'`|&;<>]", app_id):
                subprocess.Popen(
                    ["explorer.exe", f"shell:AppsFolder\\{app_id}"],
                    shell=False,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                return f"'{app_nome}' aberto com sucesso."
        except Exception:
            pass
    return None

def _procurar_atalho_windows(nome_app):
    termo = nome_app.lower().strip()
    pastas = [
        os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs"),
        os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
        os.path.join(os.path.expanduser("~"), "Desktop")
    ]
    for pasta in pastas:
        if not os.path.isdir(pasta):
            continue
        for lnk in glob.iglob(os.path.join(pasta, "**", "*.lnk"), recursive=True):
            if termo in os.path.splitext(os.path.basename(lnk))[0].lower():
                return lnk
    return None

def _apertar_tecla(vk_code, vezes=1):
    for _ in range(vezes):
        ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk_code, 0, 2, 0)

def _buscar_web_ddg(consulta):
    try:
        from ddgs import DDGS
        resultados = list(DDGS().text(consulta, region="br-pt", max_results=5))
        if not resultados:
            return "Nenhum resultado encontrado na web."
        return "\n".join(f"- {r.get('title', '')}: {r.get('body', '')}" for r in resultados)
    except Exception as e:
        return f"Erro na busca web: {e}"


def _ler_arquivo_markitdown(caminho_str):
    p = Path(os.path.expanduser(caminho_str))
    if not p.is_absolute():
        for base in (Path.home(), Path.home() / "Desktop", Path.home() / "Documents", Path.home() / "Downloads"):
            cand = base / p
            if cand.is_file():
                p = cand
                break
    if not p.is_file():
        return f"Arquivo não encontrado: {caminho_str}"
    try:
        from markitdown import MarkItDown
        md = MarkItDown(enable_plugins=False)
        res = md.convert_local(str(p))
        texto = (getattr(res, "markdown", None) or getattr(res, "text_content", "") or "").strip()
        if not texto:
            return f"O arquivo {p.name} está vazio ou não possui texto legível."
        if len(texto) > 12000:
            return texto[:12000] + "\n\n[... conteúdo truncado em 12.000 caracteres ...]"
        return texto
    except Exception as exc:
        return f"Falha ao ler {p.name} com MarkItDown: {exc}"


def _gerar_pdf_fpdf(titulo, conteudo, caminho):
    from fpdf import FPDF
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    fonte_reg = r"C:\Windows\Fonts\arial.ttf"
    fonte_bold = r"C:\Windows\Fonts\arialbd.ttf"
    if os.path.isfile(fonte_reg):
        pdf.add_font("ArialUni", "", fonte_reg)
        pdf.add_font("ArialUni", "B", fonte_bold if os.path.isfile(fonte_bold) else fonte_reg)
        familia = "ArialUni"
    else:
        familia = "Helvetica"
        titulo = titulo.encode("latin-1", "replace").decode("latin-1")
        conteudo = conteudo.encode("latin-1", "replace").decode("latin-1")

    pdf.set_font(familia, "B", 16)
    pdf.multi_cell(0, 9, titulo.strip())
    pdf.ln(3)
    pdf.set_draw_color(180, 180, 180)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(5)

    for linha in (conteudo or "").splitlines():
        l = linha.strip()
        if not l:
            pdf.ln(3)
        elif l.startswith("#"):
            pdf.set_font(familia, "B", 13)
            pdf.multi_cell(0, 7, l.lstrip("#").strip())
            pdf.ln(1)
        elif l.startswith(("- ", "* ", "• ")):
            pdf.set_font(familia, "", 11)
            pdf.multi_cell(0, 6, "  • " + l[2:].strip())
        else:
            pdf.set_font(familia, "", 11)
            pdf.multi_cell(0, 6, l)

    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    pdf.output(caminho)

def executar_ferramenta(nome, args, on_shutdown=None):
    try:
        if nome == "ler_arquivo":
            return _ler_arquivo_markitdown(args.get("caminho", ""))

        if nome == "criar_pdf":
            nome_arq = (args.get("nome_arquivo") or "documento.pdf").strip()
            if not nome_arq.lower().endswith(".pdf"):
                nome_arq += ".pdf"
            caminho = _resolver_caminho(args.get("local", "desktop"), nome_arq)
            _gerar_pdf_fpdf(args.get("titulo", "Documento"), args.get("conteudo", ""), caminho)
            os.startfile(caminho)
            return f"PDF criado e aberto em: {caminho}"

        if nome == "pesquisar_web":
            return _buscar_web_ddg(args.get("consulta", ""))

        elif nome == "gerenciar_memoria":
            if args.get("acao") == "salvar":
                return salvar_memoria(args.get("conteudo", ""), args.get("categoria", "geral"))
            return listar_memorias()

        elif nome == "status_pc":
            cpu = psutil.cpu_percent(interval=0.2)
            ram = psutil.virtual_memory().percent
            disco = psutil.disk_usage("C:\\").percent
            bat = psutil.sensors_battery()
            bat_txt = f", bateria {bat.percent}%" if bat else ""
            return f"CPU: {cpu}%, RAM: {ram}%, Disco C: {disco}%{bat_txt}."

        elif nome == "controlar_midia":
            mapa = {
                "volume_up": (0xAF, 5), "volume_down": (0xAE, 5),
                "mute": (0xAD, 1), "play_pause": (0xB3, 1),
                "next": (0xB0, 1), "prev": (0xB1, 1)
            }
            vk, n = mapa.get(args.get("acao"), (0xB3, 1))
            _apertar_tecla(vk, n)
            return f"Ação '{args.get('acao')}' executada."

        elif nome == "abrir_app":
            alvo = args.get("alvo", "").strip()
            tipo = args.get("tipo", "app")
            if tipo == "youtube":
                os.startfile(f"https://www.youtube.com/results?search_query={urllib.parse.quote(alvo)}")
                return f"Pesquisa '{alvo}' aberta no YouTube."
            elif tipo == "google":
                os.startfile(f"https://www.google.com/search?q={urllib.parse.quote(alvo)}")
                return f"Pesquisa '{alvo}' aberta no Google."
            elif tipo == "whatsapp_ligar":
                nums = re.sub(r"\D", "", alvo)
                if len(nums) >= 8:
                    os.startfile(f"https://wa.me/55{nums}")
                    return f"Abrindo WhatsApp para {nums}."
                os.startfile("whatsapp:")
                return "WhatsApp aberto."
            else:
                chave = alvo.lower()
                mapa_exec = {
                    "notepad": ["notepad.exe"],
                    "bloco de notas": ["notepad.exe"],
                    "calc": ["calc.exe"],
                    "calculadora": ["calc.exe"],
                    "explorer": ["explorer.exe"],
                    "vscode": [shutil.which("code") or "code"],
                    "vs code": [shutil.which("code") or "code"],
                    "visual studio code": [shutil.which("code") or "code"],
                }
                mapa_uri = {
                    "spotify": "spotify:",
                    "discord": "discord:",
                    "whatsapp": "whatsapp:",
                    "youtube": "https://youtube.com",
                    "github": "https://github.com",
                    "navegador": "https://google.com",
                }
                if chave in mapa_exec:
                    subprocess.Popen(mapa_exec[chave], shell=False)
                    return f"'{alvo}' aberto."
                if chave in mapa_uri:
                    os.startfile(mapa_uri[chave])
                    return f"'{alvo}' aberto."
                parsed = urllib.parse.urlparse(alvo)
                if parsed.scheme in ("http", "https") and parsed.netloc:
                    os.startfile(alvo)
                    return f"Site '{alvo}' aberto."

                # 1) Busca em TODOS os apps do Windows (Minecraft Launcher, Store, etc.)
                res_uwp = _abrir_via_startapps(alvo)
                if res_uwp:
                    return res_uwp

                # 2) Busca em atalhos .lnk
                atalho = _procurar_atalho_windows(alvo)
                if atalho:
                    os.startfile(atalho)
                    return f"'{os.path.basename(atalho)}' aberto com sucesso."

                return f"Não encontrei '{alvo}' instalado no Windows."

        elif nome == "buscar_no_pc":
            termo = args.get("termo", "").strip().lower()
            home = os.path.expanduser("~")
            raizes = ["Desktop", "Downloads", "Documents", "Videos", "Pictures"]
            achados = []
            for r in raizes:
                base = os.path.join(home, r)
                if not os.path.isdir(base):
                    continue
                for root, dirs, files in os.walk(base):
                    # Pula pastas pesadas de sistema/node_modules/.venv
                    dirs[:] = [d for d in dirs if d not in (".venv", "node_modules", ".git", "__pycache__")]
                    for item in dirs + files:
                        if termo in item.lower():
                            achados.append(os.path.join(root, item))
                            if len(achados) >= 12:
                                break
                    if len(achados) >= 12:
                        break
            return "Encontrei estes caminhos:\n" + "\n".join(achados) if achados else f"Nada encontrado com '{termo}'."

        elif nome == "gerenciar_sistema_arquivos":
            op = args.get("operacao")
            caminho = _resolver_caminho(args.get("local", "desktop"), args.get("nome", ""))
            if op == "criar_pasta":
                os.makedirs(caminho, exist_ok=True)
                return f"Pasta criada em: {caminho}"
            elif op == "criar_arquivo":
                os.makedirs(os.path.dirname(caminho), exist_ok=True)
                with open(caminho, "w", encoding="utf-8") as f:
                    f.write(args.get("conteudo", ""))
                subprocess.Popen(["notepad.exe", caminho], shell=False)
                return f"Arquivo criado e aberto em: {caminho}"
            elif op == "ler_arquivo":
                with open(caminho, "r", encoding="utf-8", errors="ignore") as f:
                    return f.read(1500)
            elif op == "listar_pasta":
                itens = os.listdir(caminho)[:30]
                return f"Conteúdo de {caminho}: " + (", ".join(itens) if itens else "pasta vazia.")
            elif op == "apagar":
                if os.path.isdir(caminho):
                    shutil.rmtree(caminho)
                    return f"Pasta apagada: {caminho}"
                elif os.path.isfile(caminho):
                    os.remove(caminho)
                    return f"Arquivo apagado: {caminho}"
                return f"Não encontrado: {caminho}"

        elif nome == "executar_powershell":
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", args.get("comando", "")],
                capture_output=True, text=True, timeout=15,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            return (res.stdout or res.stderr or "Comando executado.").strip()[:800]

        elif nome == "tirar_print":
            caminho = os.path.join(os.path.expanduser("~"), "Desktop", "jarvis_print.png")
            ImageGrab.grab().save(caminho)
            return f"Print salvo em {caminho}."

        elif nome == "desligar_jarvis":
            if on_shutdown:
                on_shutdown()
            return "Encerramento agendado."

        return "Ferramenta desconhecida."
    except Exception as e:
        return f"Erro ao executar {nome}: {e}"


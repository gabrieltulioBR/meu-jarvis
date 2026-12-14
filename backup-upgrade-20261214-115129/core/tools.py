import os
import re
from functools import lru_cache
from datetime import datetime
import glob
import json
import shutil
import ctypes
import subprocess
import urllib.parse
import psutil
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

@lru_cache(maxsize=1)
def _apps():
    ps = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, encoding="utf-8", errors="replace", timeout=6,
        creationflags=subprocess.CREATE_NO_WINDOW
    )
    items = json.loads(res.stdout.strip() or "[]")
    return items if isinstance(items, list) else [items]

def _abrir_via_startapps(nome_app):
    termo = nome_app.casefold().strip()
    for app in sorted(_apps(), key=lambda a: len(a["Name"])):
        if (termo and termo in app["Name"].casefold() and app.get("AppID")
                and not re.search("uninstall|desinstalar|remove ", app["Name"], re.I)):
            subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app["AppID"]])
            return f"Abrindo {app['Name']}."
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
            nome = os.path.splitext(os.path.basename(lnk))[0].lower()
            if termo in nome and not re.search("uninstall|desinstalar|remove ", nome):
                return lnk
    return None

def _apertar_tecla(vk_code, vezes=1):
    for _ in range(vezes):
        ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk_code, 0, 2, 0)

def _buscar_web_ddg(consulta):
    try:
        from ddgs import DDGS
        resultados = list(DDGS(timeout=6).text(consulta, region="br-pt", max_results=5))
        if not resultados:
            return "Nenhum resultado encontrado na web."
        return "\n".join(f"- {r.get('title', '')}: {r.get('body', '')}" for r in resultados)
    except Exception as e:
        return f"Erro na busca web: {e}"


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
            cpu = psutil.cpu_percent(interval=0.05)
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
            vk, n = mapa[args["acao"]]
            _apertar_tecla(vk, n)
            return "Ok, senhor."

        elif nome == "abrir_app":
            alvo = args.get("alvo", "").strip()
            if not alvo:
                return "Informe o aplicativo que deseja abrir."
            tipo = args.get("tipo", "app")
            if tipo == "youtube":
                os.startfile("https://www.youtube.com/results?search_query=" + urllib.parse.quote(alvo))
                return f"Pesquisa '{alvo}' aberta no YouTube."
            elif tipo == "google":
                os.startfile("https://www.google.com/search?q=" + urllib.parse.quote(alvo))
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
                mapa = {
                    "notepad": "notepad", "bloco de notas": "notepad",
                    "calc": "calc", "calculadora": "calc",
                    "spotify": "start spotify:", "discord": "start discord:",
                    "whatsapp": "start whatsapp:", "youtube": "start https://youtube.com",
                    "github": "start https://github.com", "explorer": "explorer",
                    "vscode": "code", "vs code": "code", "visual studio code": "code",
                    "navegador": "start https://google.com"
                }
                if chave in mapa:
                    subprocess.Popen(mapa[chave], shell=True)
                    return f"'{alvo}' aberto."
                if chave.startswith("http://") or chave.startswith("https://"):
                    os.startfile(alvo)
                    return f"Site '{alvo}' aberto."

                atalho = _procurar_atalho_windows(alvo)
                if atalho:
                    os.startfile(atalho)
                    return f"'{os.path.basename(atalho)}' aberto com sucesso."

                return _abrir_via_startapps(alvo) or f"Não encontrei '{alvo}' instalado no Windows."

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
                subprocess.Popen(["notepad.exe", caminho])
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
            caminho = os.path.join(os.path.expanduser("~"), "Desktop",
                                   datetime.now().strftime("Jarvis_%Y%m%d_%H%M%S_%f.png"))
            ImageGrab.grab().save(caminho)
            return f"Print salvo em {caminho}."

        elif nome == "desligar_jarvis":
            if on_shutdown:
                on_shutdown()
            return "Encerramento agendado."

        return "Ferramenta desconhecida."
    except Exception as e:
        return f"Erro ao executar {nome}: {e}"


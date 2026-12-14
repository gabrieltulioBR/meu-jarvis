import os
import re
import glob
import json
import shlex
import shutil
import ctypes
import time
import subprocess
import urllib.parse
from pathlib import Path
import psutil
import requests
from PIL import ImageGrab

from core.memory import salvar_memoria, listar_memorias
from core.overlay import controle_visual, overlay
from core.pc_agent import (
    enviar_whatsapp_inteligente,
    formatar_inspecao_texto,
    inspecionar_janela_ativa,
    interagir_elemento_ui,
)

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "criar_pdf",
            "description": "Gera um arquivo PDF formatado em português (com suporte nativo às normas ABNT NBR 14724) com título e conteúdo completo e abre na tela imediatamente.",
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string", "description": "Título principal do documento PDF."},
                    "conteudo": {"type": "string", "description": "Conteúdo completo de todas as páginas do PDF (use # para títulos/seções e - para tópicos)."},
                    "nome_arquivo": {"type": "string", "description": "Nome do arquivo PDF (ex: trabalho_abnt.pdf)."},
                    "local": {"type": "string", "description": "'desktop', 'documentos', 'downloads' ou caminho completo.", "default": "desktop"},
                    "abnt": {"type": "boolean", "description": "Aplica normas ABNT NBR 14724 (margens 3cm/2cm, fonte 12pt, espaçamento 1,5, recuo 1,25cm e numeração de página no canto superior direito).", "default": True}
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
            "name": "inspecionar_janela_ativa",
            "description": "Lê a janela em foco via Windows UI Automation, retornando elementos interativos (botões, campos, listas, menus) com coordenadas (x, y) exatas e screenshot opcional para visão multimodal.",
            "parameters": {
                "type": "object",
                "properties": {
                    "incluir_screenshot": {"type": "boolean", "description": "Se True, captura screenshot redimensionada da janela ativa para análise visual.", "default": True}
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "interagir_elemento_ui",
            "description": "Encontra um controle real na janela ativa pelo nome ou tipo via Windows UI Automation, move o cursor até o centro dele, clica ou preenche texto e confirma se a tela mudou.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nome_ou_tipo": {"type": "string", "description": "Nome exato/parcial do elemento ou tipo UIA (ex: 'Enviar', 'Pesquisar', 'EditControl')."},
                    "acao": {"type": "string", "enum": ["clicar", "duplo_clique", "clique_direito", "focar", "digitar"], "default": "clicar"},
                    "texto": {"type": "string", "description": "Texto a digitar quando acao='digitar'.", "default": ""},
                    "pressionar_enter": {"type": "boolean", "description": "Se True, aperta Enter após digitar.", "default": False}
                },
                "required": ["nome_ou_tipo"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "digitar_texto",
            "description": "Digita qualquer texto na janela ativa preservando acentos PT-BR (via área de transferência + Ctrl+V) e opcionalmente aperta Enter.",
            "parameters": {
                "type": "object",
                "properties": {
                    "texto": {"type": "string", "description": "Texto exato a digitar/colar."},
                    "pressionar_enter": {"type": "boolean", "description": "Se True, pressiona Enter após colar o texto.", "default": False}
                },
                "required": ["texto"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "pressionar_atalho",
            "description": "Executa um atalho de teclado ou tecla única no Windows (ex: ['ctrl', 'f'], ['alt', 'tab'], ['win'], ['enter']).",
            "parameters": {
                "type": "object",
                "properties": {
                    "teclas": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Lista de teclas do atalho na ordem (ex: ['ctrl', 'c'], ['alt', 'f4'], ['enter'])."
                    }
                },
                "required": ["teclas"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "controlar_mouse",
            "description": "Controla o mouse na tela: move, clica, dá duplo clique, clique direito ou rola a tela.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["mover", "clicar", "duplo_clique", "clique_direito", "rolar"]},
                    "x": {"type": "integer", "description": "Coordenada X opcional na tela."},
                    "y": {"type": "integer", "description": "Coordenada Y opcional na tela."},
                    "cliques": {"type": "integer", "description": "Quantidade de cliques (para 'clicar').", "default": 1},
                    "scroll": {"type": "integer", "description": "Valor de rolagem vertical (positivo sobe, negativo desce).", "default": 0}
                },
                "required": ["acao"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "focar_janela",
            "description": "Localiza uma janela aberta pelo título (ou parte dele) e a traz para o primeiro plano.",
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string", "description": "Título ou trecho do título da janela (ex: 'WhatsApp', 'Chrome', 'VS Code')."}
                },
                "required": ["titulo"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "abrir_teclado_virtual",
            "description": "Abre o teclado virtual do Windows (osk.exe).",
            "parameters": {"type": "object", "properties": {}}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "enviar_whatsapp",
            "description": "Abre ou foca o WhatsApp Desktop (ou Web), busca o contato com Ctrl+F, seleciona a conversa, cola a mensagem e envia.",
            "parameters": {
                "type": "object",
                "properties": {
                    "contato": {"type": "string", "description": "Nome do contato ou grupo no WhatsApp (ex: 'Alan Santos')."},
                    "mensagem": {"type": "string", "description": "Texto da mensagem a enviar."}
                },
                "required": ["contato", "mensagem"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "executar_git_gh",
            "description": "Executa comandos git ou gh CLI (GitHub) para consultar repositórios, status, clonar, commitar ou enviar código no GitHub.",
            "parameters": {
                "type": "object",
                "properties": {
                    "comando": {"type": "string", "description": "Comando completo começando com 'git' ou 'gh' (ex: 'git status' ou 'gh repo list')."}
                },
                "required": ["comando"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "pesquisar_web",
            "description": "Pesquisa na internet em tempo real via DDGS e opcionalmente extrai o conteúdo em Markdown da página principal.",
            "parameters": {
                "type": "object",
                "properties": {
                    "consulta": {"type": "string"},
                    "extrair_conteudo": {"type": "boolean", "description": "Se True, extrai o texto principal em Markdown do primeiro resultado via DDGS.extract.", "default": False}
                },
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


def _buscar_web_ddg(consulta, extrair_conteudo=False):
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


def _normalizar_teclas(teclas):
    if isinstance(teclas, str):
        lista = [p.strip() for p in re.split(r"[+\s,]+", teclas) if p.strip()]
    else:
        lista = [str(p).strip() for p in (teclas or []) if str(p).strip()]
    aliases = {
        "control": "ctrl",
        "windows": "win",
        "super": "win",
        "meta": "win",
        "esc": "escape",
        "espaco": "space",
        "espaço": "space",
        "return": "enter",
        "del": "delete",
    }
    return [aliases.get(t.lower(), t.lower()) for t in lista]


def digitar_texto(texto, pressionar_enter=False):
    import pyautogui
    import pyperclip

    texto_str = str(texto or "")
    if not texto_str:
        return "Nenhum texto informado para digitar."
    with controle_visual(rotulo="J.A.R.V.I.S. • Digitando"):
        pyperclip.copy(texto_str)
        time.sleep(0.08)
        pyautogui.hotkey("ctrl", "v")
        if pressionar_enter:
            time.sleep(0.08)
            pyautogui.press("enter")
    return "Texto digitado e enviado." if pressionar_enter else "Texto digitado na janela ativa."


def pressionar_atalho(teclas):
    import pyautogui

    lista = _normalizar_teclas(teclas)
    if not lista:
        return "Nenhuma tecla informada."
    with controle_visual(rotulo=f"J.A.R.V.I.S. • {'+'.join(lista)}"):
        if len(lista) == 1:
            pyautogui.press(lista[0])
        else:
            pyautogui.hotkey(*lista)
    return f"Atalho {'+'.join(lista)} executado."


def controlar_mouse(acao, x=None, y=None, cliques=1, scroll=0):
    import pyautogui

    acao_norm = (acao or "").strip().lower()
    pos_x = int(x) if x is not None else None
    pos_y = int(y) if y is not None else None
    alvo = (pos_x, pos_y) if (pos_x is not None and pos_y is not None) else None
    tween = getattr(pyautogui, "easeOutQuad", None)
    with controle_visual(rotulo=f"JARVIS • {acao_norm}", alvo=alvo):
        if alvo:
            overlay.atualizar_alvo(pos_x, pos_y)
            if tween is not None:
                pyautogui.moveTo(pos_x, pos_y, duration=0.35, tween=tween)
            else:
                pyautogui.moveTo(pos_x, pos_y, duration=0.35)
        if acao_norm == "mover":
            if pos_x is None or pos_y is None:
                return "Informe coordenadas x e y para mover o mouse."
            return f"Mouse movido para ({pos_x}, {pos_y})."
        if acao_norm == "clicar":
            pyautogui.click(x=pos_x, y=pos_y, clicks=max(1, int(cliques or 1)))
            return "Clique executado."
        if acao_norm == "duplo_clique":
            pyautogui.doubleClick(x=pos_x, y=pos_y)
            return "Duplo clique executado."
        if acao_norm == "clique_direito":
            pyautogui.rightClick(x=pos_x, y=pos_y)
            return "Clique direito executado."
        if acao_norm == "rolar":
            pyautogui.scroll(int(scroll or 0), x=pos_x, y=pos_y)
            return f"Rolagem de {int(scroll or 0)} executada."
        return f"Ação de mouse desconhecida: {acao}"


def focar_janela(titulo):
    import pygetwindow as gw

    termo = (titulo or "").strip()
    if not termo:
        return "Informe o título da janela para focar."
    with controle_visual(rotulo=f"J.A.R.V.I.S. • {termo[:20]}"):
        janelas = gw.getWindowsWithTitle(termo)
        if not janelas:
            alvo = termo.lower()
            janelas = [w for w in gw.getAllWindows() if alvo in (w.title or "").lower()]
        if not janelas:
            return f"Janela '{termo}' não encontrada."
        win = janelas[0]
        try:
            if getattr(win, "isMinimized", False):
                win.restore()
                time.sleep(0.15)
            win.activate()
        except Exception:
            pass
        return f"Janela '{win.title}' focada."


def abrir_teclado_virtual():
    with controle_visual(rotulo="J.A.R.V.I.S. • Teclado"):
        try:
            os.startfile("osk.exe")
        except OSError:
            subprocess.Popen(["osk.exe"], shell=False)
    return "Teclado virtual aberto."


def enviar_whatsapp(contato, mensagem):
    return enviar_whatsapp_inteligente(contato, mensagem)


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


def _limpar_md_pdf(texto):
    texto = re.sub(r"\*\*(.*?)\*\*", r"\1", texto)
    texto = re.sub(r"__(.*?)__", r"\1", texto)
    texto = re.sub(r"`([^`]+)`", r"\1", texto)
    return texto


def _escrever_bloco_pdf(pdf, altura, texto, align="L"):
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(
        pdf.epw,
        altura,
        texto,
        align=align,
        new_x="LMARGIN",
        new_y="NEXT",
        wrapmode="CHAR",
    )


def _gerar_pdf_fpdf(titulo, conteudo, caminho, abnt=True):
    from fpdf import FPDF

    class _PDFDocumento(FPDF):
        def __init__(self, usar_abnt):
            super().__init__(orientation="P", unit="mm", format="A4")
            self._usar_abnt = bool(usar_abnt)
            self._familia_fonte = "Helvetica"

        def header(self):
            if self._usar_abnt:
                self.set_font(self._familia_fonte, "", 10)
                self.set_xy(self.l_margin, 20)
                self.cell(self.epw, 5, str(self.page_no()), align="R", new_x="LMARGIN", new_y="NEXT")
                self.set_y(self.t_margin)

    pdf = _PDFDocumento(usar_abnt=abnt)
    if abnt:
        # Margens ABNT NBR 14724: 3 cm superior e esquerda, 2 cm inferior e direita
        pdf.set_margins(left=30, top=30, right=20)
        pdf.set_auto_page_break(auto=True, margin=20)
    else:
        pdf.set_margins(left=15, top=15, right=15)
        pdf.set_auto_page_break(auto=True, margin=15)

    fonte_reg = r"C:\Windows\Fonts\arial.ttf"
    fonte_bold = r"C:\Windows\Fonts\arialbd.ttf"
    titulo_str = _limpar_md_pdf(str(titulo or "Documento").strip())
    conteudo_str = str(conteudo or "")

    if os.path.isfile(fonte_reg):
        pdf.add_font("ArialUni", "", fonte_reg)
        pdf.add_font("ArialUni", "B", fonte_bold if os.path.isfile(fonte_bold) else fonte_reg)
        familia = "ArialUni"
    else:
        familia = "Helvetica"
        titulo_str = titulo_str.encode("latin-1", "replace").decode("latin-1")
        conteudo_str = conteudo_str.encode("latin-1", "replace").decode("latin-1")

    pdf._familia_fonte = familia
    pdf.add_page()

    if abnt:
        tamanho_corpo = 12
        altura_linha = 6.5  # Espaçamento 1,5 para fonte 12 pt
        pdf.set_font(familia, "B", 12)
        _escrever_bloco_pdf(pdf, altura_linha + 1.0, titulo_str.upper(), align="C")
        pdf.ln(5)
        pdf.set_font(familia, "", tamanho_corpo)
        largura_nbsp = max(pdf.get_string_width("\u00a0"), 0.5)
        recuo_abnt = "\u00a0" * max(1, round(12.5 / largura_nbsp))
    else:
        tamanho_corpo = 11
        altura_linha = 6.0
        pdf.set_font(familia, "B", 16)
        _escrever_bloco_pdf(pdf, 9, titulo_str, align="L")
        pdf.ln(3)
        pdf.set_draw_color(180, 180, 180)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
        pdf.ln(5)
        recuo_abnt = ""

    for linha in conteudo_str.splitlines():
        l = _limpar_md_pdf(linha.strip())
        if not l:
            pdf.ln(4 if abnt else 3)
        elif l.startswith("#"):
            secao = l.lstrip("#").strip()
            if not secao:
                continue
            pdf.ln(2)
            pdf.set_font(familia, "B", 12 if abnt else 13)
            _escrever_bloco_pdf(pdf, altura_linha + 0.5, secao, align="L")
            pdf.ln(1.5)
        elif l.startswith(("- ", "* ", "• ")):
            pdf.set_font(familia, "", tamanho_corpo)
            _escrever_bloco_pdf(pdf, altura_linha, "  • " + l[2:].strip(), align="L")
        else:
            pdf.set_font(familia, "", tamanho_corpo)
            if abnt:
                _escrever_bloco_pdf(pdf, altura_linha, recuo_abnt + l, align="J")
            else:
                _escrever_bloco_pdf(pdf, altura_linha, l, align="L")

    pasta = os.path.dirname(caminho)
    if pasta:
        os.makedirs(pasta, exist_ok=True)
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
            usar_abnt = bool(args.get("abnt", True))
            _gerar_pdf_fpdf(
                args.get("titulo", "Documento"),
                args.get("conteudo", ""),
                caminho,
                abnt=usar_abnt,
            )
            os.startfile(caminho)
            padrao = " (padrão ABNT)" if usar_abnt else ""
            return f"PDF{padrao} criado e aberto em: {caminho}"

        if nome == "inspecionar_janela_ativa":
            with controle_visual(rotulo="J.A.R.V.I.S. • Inspecionando"):
                dados = inspecionar_janela_ativa(
                    incluir_screenshot=bool(args.get("incluir_screenshot", True))
                )
            dados["texto"] = formatar_inspecao_texto(dados)
            return dados

        if nome == "interagir_elemento_ui":
            return interagir_elemento_ui(
                args.get("nome_ou_tipo", ""),
                acao=args.get("acao", "clicar"),
                texto=args.get("texto", ""),
                pressionar_enter=bool(args.get("pressionar_enter", False)),
            )

        if nome == "digitar_texto":
            return digitar_texto(args.get("texto", ""), bool(args.get("pressionar_enter", False)))

        if nome == "pressionar_atalho":
            return pressionar_atalho(args.get("teclas", []))

        if nome == "controlar_mouse":
            return controlar_mouse(
                args.get("acao", ""),
                x=args.get("x"),
                y=args.get("y"),
                cliques=args.get("cliques", 1),
                scroll=args.get("scroll", 0),
            )

        if nome == "focar_janela":
            return focar_janela(args.get("titulo", ""))

        if nome == "abrir_teclado_virtual":
            return abrir_teclado_virtual()

        if nome == "enviar_whatsapp":
            return enviar_whatsapp(args.get("contato", ""), args.get("mensagem", ""))

        if nome == "executar_git_gh":
            return executar_git_gh(args.get("comando", ""))

        if nome == "pesquisar_web":
            return _buscar_web_ddg(
                args.get("consulta", ""),
                extrair_conteudo=bool(args.get("extrair_conteudo", False)),
            )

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
                    "teclado virtual": ["osk.exe"],
                    "osk": ["osk.exe"],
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

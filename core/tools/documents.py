"""Leitura de documentos (MarkItDown) e geração de PDF com normas ABNT NBR 14724."""
import os
from pathlib import Path
import re


def resolver_caminho(local, nome=""):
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


def ler_arquivo_markitdown(caminho_str):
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


def gerar_pdf_fpdf(titulo, conteudo, caminho, abnt=True):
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
        altura_linha = 6.5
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




_PADRAO_SEGREDO_CLIP = re.compile(
    r"(?:gsk_[A-Za-z0-9_\-]{10,}|AIza[0-9A-Za-z_\-]{15,}|nvapi-[A-Za-z0-9_\-]{10,}|"
    r"sk-or-v1-[A-Za-z0-9_\-]{10,}|sk-[A-Za-z0-9_\-]{16,}|(?<=Bearer\s)[A-Za-z0-9._\-]{12,})"
)
NOTAS_PATH = Path(__file__).resolve().parents[2] / "notas_jarvis.md"


def _sanitizar_clip(texto):
    return _PADRAO_SEGREDO_CLIP.sub("[REDACTED]", str(texto or ""))


def gerenciar_clipboard(acao="ler", texto=""):
    """Lê a área de transferência (sanitizando chaves/tokens) ou copia texto para o clipboard."""
    import pyperclip

    acao_norm = str(acao or "ler").strip().lower()
    if acao_norm == "copiar":
        txt = str(texto or "")
        if not txt:
            return "Nenhum texto informado para copiar."
        pyperclip.copy(txt)
        return "Texto copiado para a área de transferência."
    bruto = str(pyperclip.paste() or "").strip()
    if not bruto:
        return "A área de transferência está vazia."
    limpo = _sanitizar_clip(bruto)
    return limpo[:3000] + ("..." if len(limpo) > 3000 else "")


def nota_rapida(acao="salvar", texto="", titulo="", caminho_notas=None):
    """Salva ou consulta notas rápidas em notas_jarvis.md (sanitizando segredos)."""
    from datetime import datetime

    arq = Path(caminho_notas) if caminho_notas else NOTAS_PATH
    acao_norm = str(acao or "salvar").strip().lower()
    if acao_norm in ("listar", "ler"):
        if not arq.is_file():
            return "Nenhuma nota rápida salva ainda."
        conteudo = arq.read_text("utf-8", errors="ignore").strip()
        return conteudo[-2500:] if conteudo else "Nenhuma nota rápida salva ainda."

    txt = _sanitizar_clip(str(texto or "").strip())
    if not txt:
        return "Informe o conteúdo da nota rápida."
    cab = f"### {datetime.now():%d/%m/%Y %H:%M}" + (f" — {titulo.strip()}" if titulo else "")
    bloco = f"{cab}\n{txt}\n\n"
    with arq.open("a", encoding="utf-8") as f:
        f.write(bloco)
    return f"Nota rápida salva em {arq.name}."


def criar_pdf(titulo, conteudo, nome_arquivo="documento.pdf", local="desktop", abnt=True, abrir=True):
    nome_arq = (nome_arquivo or "documento.pdf").strip()
    if not nome_arq.lower().endswith(".pdf"):
        nome_arq += ".pdf"
    caminho = resolver_caminho(local, nome_arq)
    gerar_pdf_fpdf(titulo, conteudo, caminho, abnt=bool(abnt))
    if abrir:
        os.startfile(caminho)
    padrao = " (padrão ABNT)" if abnt else ""
    return f"PDF{padrao} criado e aberto em: {caminho}"

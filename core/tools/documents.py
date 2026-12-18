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
    from core.segredos import MOTIVO_BLOQUEIO, caminho_protegido

    if caminho_protegido(caminho_str) or caminho_protegido(p):
        return f"Bloqueado: {MOTIVO_BLOQUEIO}."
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




from core.segredos import PADRAO_SEGREDO as _PADRAO_SEGREDO_CLIP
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
    from core.hooks import sanitizar_pii_e_segredos

    limpo = sanitizar_pii_e_segredos(_sanitizar_clip(bruto))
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
    try:
        from core.memory import marcar_sync_pendente

        marcar_sync_pendente(incrementar_sessao=False)
    except Exception:
        pass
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


def criar_apresentacao(titulo, slides, nome_arquivo="apresentacao.html", local="desktop", abrir=True):
    """Gera apresentação de slides interativa em HTML standalone (setas ←/→, tela cheia F, impressão PDF — estilo Presenton offline)."""
    import html as _html

    nome_arq = (nome_arquivo or "apresentacao.html").strip()
    if not nome_arq.lower().endswith(".html"):
        nome_arq += ".html"
    caminho = resolver_caminho(local, nome_arq)

    # Aceita lista de dicts [{"titulo": ..., "topicos": [...]}] OU texto Markdown separado por "---" / "#"
    lista_slides = []
    if isinstance(slides, list):
        for s in slides:
            if isinstance(s, dict):
                lista_slides.append(
                    {
                        "titulo": str(s.get("titulo") or titulo or "Slide").strip(),
                        "topicos": [str(x).strip() for x in (s.get("topicos") or []) if str(x).strip()],
                    }
                )
            elif str(s).strip():
                lista_slides.append({"titulo": str(titulo or "Slide"), "topicos": [str(s).strip()]})
    else:
        bruto = str(slides or "").strip()
        blocos = [b.strip() for b in re.split(r"\n\s*---+\s*\n", bruto) if b.strip()]
        for b in blocos:
            linhas = [l.strip() for l in b.splitlines() if l.strip()]
            if not linhas:
                continue
            tit = linhas[0].lstrip("#").strip()
            tops = [l.lstrip("-*• ").strip() for l in linhas[1:] if l.lstrip("-*• ").strip()]
            lista_slides.append({"titulo": tit, "topicos": tops})

    if not lista_slides:
        lista_slides = [{"titulo": str(titulo or "Apresentação"), "topicos": ["Slide gerado pelo J.A.R.V.I.S."]}]

    secoes_html = [
        f'<section class="slide capa ativo"><span class="tag">J.A.R.V.I.S. DECK</span>'
        f'<h1>{_html.escape(str(titulo or "Apresentação"))}</h1>'
        f'<p class="sub">Use ← e → para navegar • Tecla F para tela cheia • Ctrl+P para salvar em PDF</p></section>'
    ]
    for idx, sl in enumerate(lista_slides, start=1):
        itens = "".join(f"<li>{_html.escape(tp)}</li>" for tp in sl["topicos"])
        secoes_html.append(
            f'<section class="slide"><span class="tag">SLIDE {idx:02d} / {len(lista_slides):02d}</span>'
            f'<h2>{_html.escape(sl["titulo"])}</h2><ul>{itens}</ul></section>'
        )

    doc = (
        "<!DOCTYPE html><html lang='pt-BR'><head><meta charset='UTF-8'>"
        f"<title>{_html.escape(str(titulo or 'Apresentação'))}</title><style>"
        "*{box-sizing:border-box;margin:0;padding:0;font-family:'Segoe UI',system-ui,sans-serif}"
        "body{background:#090d16;color:#f1f5f9;height:100vh;overflow:hidden;display:flex;align-items:center;justify-content:center}"
        ".slide{display:none;width:min(960px,92vw);min-height:72vh;padding:56px 64px;border-radius:24px;"
        "background:linear-gradient(160deg,rgba(255,255,255,.06),rgba(13,19,34,.94));border:1px solid rgba(255,255,255,.12);"
        "box-shadow:0 28px 70px rgba(0,0,0,.6);flex-direction:column;justify-content:center;gap:22px}"
        ".slide.ativo{display:flex}.tag{font-size:12px;letter-spacing:.18em;color:#22d3ee;font-weight:700}"
        "h1{font-size:48px;line-height:1.15;background:linear-gradient(90deg,#f8fafc,#67e8f9);-webkit-background-clip:text;-webkit-text-fill-color:transparent}"
        "h2{font-size:34px;color:#f8fafc;line-height:1.2}ul{display:flex;flex-direction:column;gap:14px;padding-left:22px;font-size:21px;line-height:1.5;color:#cbd5e1}"
        ".sub{font-size:15px;color:#94a3b8}.nav{position:fixed;bottom:22px;display:flex;gap:10px}"
        ".nav button{padding:8px 16px;border-radius:999px;border:1px solid rgba(255,255,255,.16);background:rgba(15,23,42,.8);color:#e2e8f0;cursor:pointer}"
        "@media print{body{display:block;overflow:visible;background:#fff;color:#111}.slide{display:flex!important;page-break-after:always;width:100%;min-height:92vh;background:#fff;color:#111;border:none;box-shadow:none}.nav{display:none}}"
        "</style></head><body>"
        + "".join(secoes_html)
        + "<div class='nav'><button onclick='ir(-1)'>← Anterior</button><button onclick='ir(1)'>Próximo →</button></div>"
        "<script>const s=[...document.querySelectorAll('.slide')];let i=0;"
        "function ir(d){s[i].classList.remove('ativo');i=(i+d+s.length)%s.length;s[i].classList.add('ativo');}"
        "document.addEventListener('keydown',e=>{if(e.key==='ArrowRight'||e.key===' ')ir(1);"
        "else if(e.key==='ArrowLeft')ir(-1);else if(e.key.toLowerCase()==='f'){document.documentElement.requestFullscreen?.();}});</script>"
        "</body></html>"
    )
    Path(caminho).write_text(doc, encoding="utf-8")
    if abrir:
        os.startfile(caminho)
    return f"Apresentação criada ({len(lista_slides)} slides) e aberta em: {caminho}"


def criar_docx(titulo, conteudo, nome_arquivo="documento.docx", local="desktop", abnt=True, abrir=True):
    """Cria documento Word (.docx) formatado nas normas ABNT NBR 14724 via python-docx."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    nome_arq = (nome_arquivo or "documento.docx").strip()
    if not nome_arq.lower().endswith(".docx"):
        nome_arq += ".docx"
    caminho = resolver_caminho(local, nome_arq)

    doc = Document()
    for sec in doc.sections:
        if abnt:
            sec.top_margin = Cm(3.0)
            sec.left_margin = Cm(3.0)
            sec.bottom_margin = Cm(2.0)
            sec.right_margin = Cm(2.0)
        else:
            sec.top_margin = Cm(2.0)
            sec.left_margin = Cm(2.0)
            sec.bottom_margin = Cm(2.0)
            sec.right_margin = Cm(2.0)

    estilo = doc.styles["Normal"]
    estilo.font.name = "Arial"
    estilo.font.size = Pt(12)
    estilo.paragraph_format.line_spacing = 1.5 if abnt else 1.15
    estilo.paragraph_format.space_after = Pt(6)

    p_tit = doc.add_paragraph()
    p_tit.alignment = WD_ALIGN_PARAGRAPH.CENTER if abnt else WD_ALIGN_PARAGRAPH.LEFT
    run_t = p_tit.add_run(str(titulo or "Documento").strip().upper() if abnt else str(titulo or "Documento").strip())
    run_t.bold = True
    run_t.font.name = "Arial"
    run_t.font.size = Pt(14 if abnt else 16)

    for linha in str(conteudo or "").splitlines():
        txt = linha.strip()
        if not txt:
            continue
        if txt.startswith("#"):
            h = doc.add_paragraph()
            h.paragraph_format.space_before = Pt(10)
            r = h.add_run(txt.lstrip("#").strip())
            r.bold = True
            r.font.name = "Arial"
            r.font.size = Pt(12)
        else:
            p = doc.add_paragraph()
            if abnt:
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                p.paragraph_format.first_line_indent = Cm(1.25)
            r = p.add_run(txt)
            r.font.name = "Arial"
            r.font.size = Pt(12)

    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    doc.save(caminho)
    if abrir:
        os.startfile(caminho)
    padrao = " (padrão ABNT)" if abnt else ""
    return f"Documento Word (.docx){padrao} criado e aberto em: {caminho}"


def criar_diagrama(titulo, nos, tipo="fluxograma", nome_arquivo="diagrama.html", local="desktop", abrir=True):
    """Gera diagrama vetorial SVG interativo 100% offline (estilo Excalidraw/Penpot leve com exportação SVG em 1 clique)."""
    import html as _html

    nome_arq = (nome_arquivo or "diagrama.html").strip()
    if not nome_arq.lower().endswith(".html"):
        nome_arq += ".html"
    caminho = resolver_caminho(local, nome_arq)

    # Aceita linhas "Etapa A -> Etapa B" ou lista separada por quebra de linha / ponto-e-vírgula
    bruto = "\n".join(str(x) for x in nos) if isinstance(nos, list) else str(nos or "")
    etapas = []
    for ln in re.split(r"[\n;]+", bruto):
        ln = ln.strip().lstrip("-*•0123456789.) ").strip()
        if not ln:
            continue
        if "->" in ln:
            for parte in ln.split("->"):
                p = parte.strip()
                if p and p not in etapas:
                    etapas.append(p)
        else:
            etapas.append(ln)
    if not etapas:
        etapas = ["Início", "Processamento", "Resultado"]
    etapas = etapas[:14]

    modo = str(tipo or "fluxograma").strip().lower()
    svg_parts = [
        '<defs><linearGradient id="gNode" x1="0%" y1="0%" x2="100%" y2="100%">'
        '<stop offset="0%" stop-color="#162238"/><stop offset="100%" stop-color="#0f172a"/></linearGradient>'
        '<marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#22d3ee"/></marker></defs>'
    ]

    if modo in ("mapa_mental", "mindmap"):
        w_svg, h_svg = 980, 620
        cx, cy = 490, 310
        import math

        svg_parts.append(
            f'<rect x="{cx-115}" y="{cy-34}" width="230" height="68" rx="18" fill="#172554" stroke="#22d3ee" stroke-width="2.4"/>'
            f'<text x="{cx}" y="{cy+6}" text-anchor="middle" fill="#f8fafc" font-size="16" font-weight="700">{_html.escape(str(titulo or "Mapa")[:26])}</text>'
        )
        n = max(1, len(etapas))
        for idx, item in enumerate(etapas):
            ang = (2 * math.pi * idx) / n - math.pi / 2
            nx = int(cx + 310 * math.cos(ang))
            ny = int(cy + 215 * math.sin(ang))
            svg_parts.append(f'<line x1="{cx}" y1="{cy}" x2="{nx}" y2="{ny}" stroke="#638cff" stroke-width="2" stroke-dasharray="5 4"/>')
            svg_parts.append(
                f'<rect x="{nx-105}" y="{ny-24}" width="210" height="48" rx="12" fill="url(#gNode)" stroke="#a855f7" stroke-width="1.6"/>'
                f'<text x="{nx}" y="{ny+5}" text-anchor="middle" fill="#e2e8f0" font-size="13">{_html.escape(item[:28])}</text>'
            )
    else:
        # Fluxograma / Arquitetura / Timeline vertical-horizontal limpo
        cols = 3 if len(etapas) > 4 else max(1, len(etapas))
        cell_w, cell_h = 280, 125
        w_svg = max(720, cols * cell_w + 80)
        rows = (len(etapas) + cols - 1) // cols
        h_svg = max(320, rows * cell_h + 110)
        coords = []
        for idx, item in enumerate(etapas):
            r = idx // cols
            c = idx % cols
            if r % 2 == 1:
                c = (cols - 1) - c
            x = 55 + c * cell_w
            y = 55 + r * cell_h
            coords.append((x, y))
        for idx in range(len(coords) - 1):
            x1, y1 = coords[idx]
            x2, y2 = coords[idx + 1]
            cx1, cy1 = x1 + 115, y1 + 34
            cx2, cy2 = x2 + 115, y2 + 34
            svg_parts.append(
                f'<line x1="{cx1}" y1="{cy1}" x2="{cx2}" y2="{cy2}" stroke="#22d3ee" stroke-width="2.2" marker-end="url(#arrow)"/>'
            )
        for idx, (item, (x, y)) in enumerate(zip(etapas, coords), start=1):
            cor_b = "#22d3ee" if idx == 1 else ("#a855f7" if idx == len(etapas) else "#638cff")
            svg_parts.append(
                f'<rect x="{x}" y="{y}" width="230" height="68" rx="14" fill="url(#gNode)" stroke="{cor_b}" stroke-width="2"/>'
                f'<text x="{x+14}" y="{y+22}" fill="{cor_b}" font-size="11" font-weight="700">{idx:02d}</text>'
                f'<text x="{x+115}" y="{y+43}" text-anchor="middle" fill="#f1f5f9" font-size="14" font-weight="600">{_html.escape(item[:28])}</text>'
            )

    svg_code = f'<svg id="jarvisSvg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w_svg} {h_svg}" width="100%" height="100%">{"".join(svg_parts)}</svg>'
    doc = (
        "<!DOCTYPE html><html lang='pt-BR'><head><meta charset='UTF-8'>"
        f"<title>{_html.escape(str(titulo or 'Diagrama'))}</title><style>"
        "body{margin:0;background:#070b14;color:#f1f5f9;font-family:'Segoe UI',system-ui,sans-serif;display:flex;flex-direction:column;height:100vh}"
        "header{display:flex;justify-content:space-between;align-items:center;padding:14px 22px;border-bottom:1px solid rgba(255,255,255,.1);background:#0c1322}"
        "button{background:#22d3ee;color:#05101c;border:none;border-radius:10px;padding:8px 14px;font-weight:700;cursor:pointer}"
        "main{flex:1;display:flex;align-items:center;justify-content:center;padding:24px;overflow:auto}"
        "</style></head><body><header><div><strong>J.A.R.V.I.S. Diagramas</strong> — "
        f"{_html.escape(str(titulo or 'Diagrama'))}</div>"
        "<button onclick='baixarSvg()'>Exportar SVG</button></header>"
        f"<main>{svg_code}</main>"
        "<script>function baixarSvg(){const s=document.getElementById('jarvisSvg').outerHTML;"
        "const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([s],{type:'image/svg+xml'}));"
        "a.download='diagrama-jarvis.svg';a.click();}</script></body></html>"
    )
    Path(caminho).write_text(doc, encoding="utf-8")
    if abrir:
        os.startfile(caminho)
    return f"Diagrama ({modo}, {len(etapas)} nós) criado e aberto em: {caminho}"


def gerar_qrcode(conteudo, nome_arquivo="qrcode_jarvis.png", local="desktop", abrir=True):
    """Gera QR Code PNG de alta nitidez (links, Wi-Fi, Painel Remoto) via qrcode."""
    import qrcode

    txt = str(conteudo or "").strip()
    if not txt:
        return "Informe o link ou texto para gerar o QR Code."
    nome_arq = (nome_arquivo or "qrcode_jarvis.png").strip()
    if not nome_arq.lower().endswith(".png"):
        nome_arq += ".png"
    caminho = resolver_caminho(local, nome_arq)
    img = qrcode.make(txt)
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    img.save(caminho)
    if abrir:
        os.startfile(caminho)
    return f"QR Code gerado e aberto em: {caminho}"


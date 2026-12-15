"""Suíte Criador, PDF Pro, SEO, Cowork & Memória Visual Pensieve (0 MB extras em repouso).

Reúne versões nativas ultraleves de:
- Documenso / iLovePDF (manipular_pdf via pypdf + fpdf2: info, juntar, extrair, girar, assinar)
- Planilhas Excel reais (criar_planilha_excel via openpyxl)
- BridgeClip (cortar_clipes_video via ffmpeg -> clipes 9:16 prontos para Reels/Shorts)
- Recordly (gravar_tela_zoom -> gravação MP4 com zoom suave acompanhando o cursor)
- Open SEO (auditar_seo_site via bs4 + trafilatura)
- OpenWork (organizar_pasta_cowork -> organiza pastas em lote com modo preview seguro)
- Skydive Ao Vivo + arkohut/pensieve (observar_tela_continuo + buscar_memoria_visual em SQLite FTS5)
"""
from contextlib import contextmanager
from datetime import datetime
import io
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.request

import core.memory as mem
from core.tools.documents import resolver_caminho

FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# --- 1. Documenso / iLovePDF nativo (pypdf + fpdf2) ---

def manipular_pdf(
    acao: str = "info",
    arquivos=None,
    paginas: str = "",
    angulo: int = 90,
    assinatura: str = "",
    nome_saida: str = "",
    local: str = "desktop",
) -> str:
    """Manipula e assina PDFs localmente 100% offline (info, juntar, extrair, girar, assinar)."""
    from pypdf import PdfReader, PdfWriter

    op = str(acao or "info").strip().lower()
    if isinstance(arquivos, str):
        lista_raw = [p.strip().strip('"') for p in re.split(r"[;\n]+", arquivos) if p.strip()]
    elif isinstance(arquivos, list):
        lista_raw = [str(p).strip().strip('"') for p in arquivos if str(p).strip()]
    else:
        lista_raw = []

    caminhos = [Path(p) for p in lista_raw]
    if not caminhos or not caminhos[0].is_file():
        return f"Informe o caminho válido de um arquivo PDF (recebido: {lista_raw})."

    if op == "info":
        rd = PdfReader(str(caminhos[0]))
        meta = rd.metadata or {}
        tit = str(getattr(meta, "title", "") or "")
        return f"PDF '{caminhos[0].name}': {len(rd.pages)} página(s)" + (f", título '{tit}'" if tit else "") + "."

    if op == "juntar":
        validos = [p for p in caminhos if p.is_file()]
        if len(validos) < 2:
            return "Informe pelo menos 2 caminhos de PDF separados por ';' para juntar."
        wr = PdfWriter()
        for p in validos:
            wr.append(str(p))
        saida = resolver_caminho(local, nome_saida or "pdfs_unidos.pdf")
        with open(saida, "wb") as f:
            wr.write(f)
        return f"{len(validos)} PDFs unidos em: {saida}"

    if op == "extrair":
        rd = PdfReader(str(caminhos[0]))
        total = len(rd.pages)
        selecionadas = []
        for parte in str(paginas or "1").split(","):
            parte = parte.strip()
            if "-" in parte:
                a, b = parte.split("-", 1)
                for i in range(max(1, int(a)), min(total, int(b)) + 1):
                    selecionadas.append(i - 1)
            elif parte.isdigit():
                idx = int(parte) - 1
                if 0 <= idx < total:
                    selecionadas.append(idx)
        if not selecionadas:
            return f"Intervalo de páginas inválido (o PDF tem {total} páginas)."
        wr = PdfWriter()
        for idx in selecionadas:
            wr.add_page(rd.pages[idx])
        saida = resolver_caminho(local, nome_saida or f"{caminhos[0].stem}_recorte.pdf")
        with open(saida, "wb") as f:
            wr.write(f)
        return f"{len(selecionadas)} página(s) extraída(s) para: {saida}"

    if op == "girar":
        rd = PdfReader(str(caminhos[0]))
        wr = PdfWriter()
        ang = int(angulo or 90)
        for pg in rd.pages:
            pg.rotate(ang)
            wr.add_page(pg)
        saida = resolver_caminho(local, nome_saida or f"{caminhos[0].stem}_girado.pdf")
        with open(saida, "wb") as f:
            wr.write(f)
        return f"PDF girado em {ang}° e salvo em: {saida}"

    if op == "assinar":
        from fpdf import FPDF

        rd = PdfReader(str(caminhos[0]))
        wr = PdfWriter()
        texto_ass = str(assinatura or "Assinado digitalmente via J.A.R.V.I.S.").strip()
        carimbo = f"{texto_ass} — {datetime.now().strftime('%d/%m/%Y %H:%M')}"

        pdf_ov = FPDF()
        pdf_ov.add_page()
        pdf_ov.set_font("Helvetica", "B", 10)
        pdf_ov.set_text_color(20, 90, 160)
        pdf_ov.set_xy(18, 272)
        pdf_ov.cell(174, 8, carimbo.encode("latin-1", "replace").decode("latin-1"), border=1, align="C")
        ov_reader = PdfReader(io.BytesIO(bytes(pdf_ov.output())))
        selo = ov_reader.pages[0]

        wr = PdfWriter(clone_from=str(caminhos[0]))
        alvo_idx = len(wr.pages) - 1
        if str(paginas or "").strip().isdigit():
            alvo_idx = max(0, min(len(wr.pages) - 1, int(paginas) - 1))
        wr.pages[alvo_idx].merge_page(selo)
        saida = resolver_caminho(local, nome_saida or f"{caminhos[0].stem}_assinado.pdf")
        with open(saida, "wb") as f:
            wr.write(f)
        return f"PDF assinado (pág. {alvo_idx + 1}) salvo em: {saida}"

    return "Ação inválida em manipular_pdf. Use: info, juntar, extrair, girar ou assinar."


# --- 2. Gerador de Planilhas Excel (.xlsx) ---

def criar_planilha_excel(
    titulo: str,
    colunas: list,
    linhas: list,
    nome_arquivo: str = "planilha_jarvis.xlsx",
    local: str = "desktop",
    abrir: bool = True,
) -> str:
    """Cria planilha Excel (.xlsx) formatada com cabeçalho estilizado e largura automática via openpyxl."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    nome_arq = str(nome_arquivo or "planilha_jarvis.xlsx").strip()
    if not nome_arq.lower().endswith(".xlsx"):
        nome_arq += ".xlsx"
    caminho = resolver_caminho(local, nome_arq)

    wb = Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\[\]:*?/\\]", "", str(titulo or "Planilha"))[:28] or "Planilha"

    cols = list(colunas or [])
    if cols:
        ws.append(cols)
        fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        font = Font(name="Calibri", size=11, bold=True, color="22D3EE")
        for cell in ws[1]:
            cell.fill = fill
            cell.font = font
            cell.alignment = Alignment(horizontal="center")

    for ln in (linhas or []):
        ws.append(list(ln) if isinstance(ln, (list, tuple)) else [ln])

    for col in ws.columns:
        max_len = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(46, max(12, max_len + 4))

    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    wb.save(caminho)
    if abrir:
        try:
            os.startfile(caminho)
        except OSError:
            pass
    return f"Planilha Excel criada ({len(linhas or [])} linhas) em: {caminho}"


# --- 3. BridgeClip nativo (Cortar Vídeo Longo em Clipes 9:16) ---

def cortar_clipes_video(
    caminho_video: str,
    duracao_clipe_s: int = 30,
    max_clipes: int = 3,
    vertical_9x16: bool = True,
    destino_dir=None,
) -> str:
    """Divide um vídeo longo em clipes prontos para Reels/Shorts (estilo BridgeClip via FFmpeg)."""
    p = Path(str(caminho_video or "").strip().strip('"'))
    if not p.is_file():
        return f"Vídeo não encontrado: {caminho_video}"

    ffmpeg = Path.home() / "scoop/apps/ffmpeg/current/bin/ffmpeg.exe"
    ffmpeg_bin = str(ffmpeg) if ffmpeg.is_file() else (shutil.which("ffmpeg") or "")
    if not ffmpeg_bin:
        return "FFmpeg não encontrado no sistema."

    dur = max(5, min(90, int(duracao_clipe_s or 30)))
    qtd = max(1, min(6, int(max_clipes or 3)))
    pasta = Path(destino_dir) if destino_dir else (Path.home() / "Desktop" / f"Clipes_{p.stem[:20]}")
    pasta.mkdir(parents=True, exist_ok=True)

    gerados = []
    for i in range(qtd):
        inicio = i * dur
        saida = pasta / f"{p.stem}_clipe_{i + 1:02d}.mp4"
        cmd = [ffmpeg_bin, "-loglevel", "error", "-y", "-ss", str(inicio), "-t", str(dur), "-i", str(p)]
        if vertical_9x16:
            cmd.extend([
                "-vf", "crop='min(iw,ih*9/16)':ih,scale=1080:1920:flags=lanczos",
                "-c:v", "libx264", "-crf", "24", "-preset", "fast", "-c:a", "aac", "-b:a", "128k",
            ])
        else:
            cmd.extend(["-c", "copy"])
        cmd.append(str(saida))
        try:
            subprocess.run(cmd, check=True, timeout=90, capture_output=True, shell=False, creationflags=FLAGS)
            if saida.is_file() and saida.stat().st_size > 2048:
                gerados.append(saida.name)
        except Exception:
            break

    if not gerados:
        return "Não foi possível gerar clipes do vídeo informado."
    return f"{len(gerados)} clipe(s) gerado(s) em {pasta}: {', '.join(gerados)}"


# --- 4. Recordly nativo (Gravação de Tela com Zoom Suave no Cursor) ---

def gravar_tela_zoom(duracao_s: int = 8, fps: int = 12, zoom: float = 1.35, nome_arquivo: str = "", destino_dir=None) -> str:
    """Grava tela em MP4 acompanhando o cursor do mouse com zoom suave automático (estilo Recordly)."""
    import cv2
    import mss
    import numpy as np
    import pyautogui

    dur = max(2, min(45, int(duracao_s or 8)))
    taxa = max(6, min(24, int(fps or 12)))
    fator = max(1.0, min(2.0, float(zoom or 1.35)))
    pasta = Path(destino_dir) if destino_dir else (Path.home() / "Desktop")
    pasta.mkdir(parents=True, exist_ok=True)
    nome = (nome_arquivo or f"jarvis_recordly_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4").strip()
    if not nome.lower().endswith(".mp4"):
        nome += ".mp4"
    saida = pasta / nome

    try:
        with mss.mss() as sct:
            mon = sct.monitors[1]
            sw, sh = int(mon["width"]), int(mon["height"])
            out_w, out_h = 1280, int(1280 * sh / max(1, sw))
            writer = cv2.VideoWriter(str(saida), cv2.VideoWriter_fourcc(*"mp4v"), float(taxa), (out_w, out_h))
            cx, cy = sw / 2.0, sh / 2.0
            total_frames = dur * taxa
            intervalo = 1.0 / taxa
            for _ in range(total_frames):
                t0 = time.perf_counter()
                raw = sct.grab(mon)
                frame = np.array(raw)[:, :, :3]
                mx, my = pyautogui.position()
                # Suavização exponencial do foco da câmera sobre o cursor
                cx = cx * 0.78 + mx * 0.22
                cy = cy * 0.78 + my * 0.22
                cw = int(sw / fator)
                ch = int(sh / fator)
                x1 = max(0, min(sw - cw, int(cx - cw / 2)))
                y1 = max(0, min(sh - ch, int(cy - ch / 2)))
                recorte = frame[y1 : y1 + ch, x1 : x1 + cw]
                frame_out = cv2.resize(recorte, (out_w, out_h), interpolation=cv2.INTER_LINEAR)
                writer.write(frame_out)
                dt = time.perf_counter() - t0
                if dt < intervalo:
                    time.sleep(intervalo - dt)
            writer.release()
        if saida.is_file() and saida.stat().st_size > 2048:
            return f"Gravação com zoom dinâmico ({dur}s, {fator:.2f}x) salva em: {saida}"
        return "Gravação finalizada mas o arquivo MP4 ficou vazio."
    except Exception as exc:
        return f"Erro na gravação com zoom: {type(exc).__name__}."


# --- 5. Open SEO nativo ---

def auditar_seo_site(url: str) -> dict:
    """Audita SEO técnico de qualquer página (título, meta description, H1/H2, imagens sem alt, canonical e nota 0-100)."""
    from bs4 import BeautifulSoup
    from core.connectivity import esta_online

    alvo = str(url or "").strip()
    if not alvo:
        return {"ok": False, "mensagem": "Informe a URL do site para auditar SEO."}
    if not alvo.startswith(("http://", "https://")):
        alvo = "https://" + alvo
    if not esta_online():
        return {"ok": False, "mensagem": "No momento eu não posso auditar sites, pois estou sem acesso à internet."}

    try:
        req = urllib.request.Request(alvo, headers={"User-Agent": "Mozilla/5.0 JARVIS-SEO/1.0"})
        html = urllib.request.urlopen(req, timeout=10).read().decode("utf-8", errors="ignore")
    except Exception as exc:
        return {"ok": False, "mensagem": f"Não consegui acessar {alvo} ({type(exc).__name__})."}

    soup = BeautifulSoup(html, "lxml")
    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    meta_desc_el = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    meta_desc = (meta_desc_el.get("content") or "").strip() if meta_desc_el else ""
    canonical_el = soup.find("link", attrs={"rel": lambda v: v and "canonical" in [x.lower() for x in (v if isinstance(v, list) else [v])]})
    tem_og = bool(soup.find("meta", attrs={"property": re.compile(r"^og:", re.I)}))
    h1s = [h.get_text(" ", strip=True) for h in soup.find_all("h1")]
    h2s = soup.find_all("h2")
    imgs = soup.find_all("img")
    imgs_sem_alt = sum(1 for im in imgs if not (im.get("alt") or "").strip())
    palavras = len(soup.get_text(" ", strip=True).split())

    nota = 100
    dicas = []
    if not title or len(title) < 15 or len(title) > 65:
        nota -= 20
        dicas.append(f"Title ideal tem 15-65 chars (atual: {len(title)}).")
    if not meta_desc or len(meta_desc) < 50:
        nota -= 20
        dicas.append("Falta meta description forte (50-160 chars).")
    if len(h1s) != 1:
        nota -= 15
        dicas.append(f"Recomendado exatamente 1 tag H1 (encontradas: {len(h1s)}).")
    if not canonical_el:
        nota -= 10
        dicas.append("Adicione <link rel='canonical'>.")
    if not tem_og:
        nota -= 10
        dicas.append("Adicione tags OpenGraph (og:title, og:image) para compartilhamento.")
    if imgs_sem_alt > 0:
        nota -= min(15, imgs_sem_alt * 3)
        dicas.append(f"{imgs_sem_alt}/{len(imgs)} imagem(ns) sem atributo alt.")
    if palavras < 180:
        nota -= 10
        dicas.append(f"Conteúdo curto ({palavras} palavras).")
    nota = max(0, nota)

    resumo = (
        f"Auditoria SEO de {alvo} — Nota {nota}/100\n"
        f"- Title ({len(title)}c): {title[:70] or '(ausente)'}\n"
        f"- H1: {len(h1s)} | H2: {len(h2s)} | Palavras: {palavras} | Imagens sem alt: {imgs_sem_alt}/{len(imgs)}\n"
        + ("- Melhorias: " + " ".join(dicas) if dicas else "- Estrutura técnica SEO excelente!")
    )
    return {"ok": True, "nota": nota, "dicas": dicas, "mensagem": resumo}


# --- 6. OpenWork nativo (Organizador Cowork de Pastas) ---

_CATEGORIAS_EXT = {
    "Documentos": {".pdf", ".docx", ".doc", ".txt", ".md", ".odt", ".rtf"},
    "Planilhas_Dados": {".xlsx", ".xls", ".csv", ".json", ".db", ".sqlite"},
    "Imagens": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp"},
    "Videos": {".mp4", ".mkv", ".mov", ".avi", ".webm"},
    "Audios": {".mp3", ".wav", ".ogg", ".m4a", ".flac"},
    "Instaladores_Zip": {".exe", ".msi", ".zip", ".rar", ".7z"},
    "Codigo": {".py", ".js", ".ts", ".html", ".css", ".java", ".cpp", ".ps1"},
}


def organizar_pasta_cowork(pasta: str = "downloads", aplicar: bool = False) -> dict:
    """Analisa e organiza uma pasta por categoria (estilo OpenWork; preview seguro quando aplicar=False)."""
    alvo = Path(resolver_caminho(pasta, ""))
    if not alvo.is_dir():
        return {"ok": False, "mensagem": f"Pasta não encontrada: {alvo}"}

    plano: dict[str, list[Path]] = {}
    for item in alvo.iterdir():
        if not item.is_file():
            continue
        ext = item.suffix.lower()
        cat = "Outros"
        for nome_cat, exts in _CATEGORIAS_EXT.items():
            if ext in exts:
                cat = nome_cat
                break
        plano.setdefault(cat, []).append(item)

    if not plano:
        return {"ok": True, "total": 0, "mensagem": f"A pasta '{alvo}' não possui arquivos soltos para organizar."}

    total = sum(len(v) for v in plano.values())
    if not aplicar:
        resumo_cat = ", ".join(f"{k}: {len(v)}" for k, v in sorted(plano.items()))
        return {
            "ok": True,
            "preview": True,
            "total": total,
            "mensagem": f"Prévia Cowork em '{alvo}' ({total} arquivo(s)): {resumo_cat}. Chame novamente com aplicar=True para mover para subpastas.",
        }

    movidos = 0
    for cat, arqs in plano.items():
        sub = alvo / cat
        sub.mkdir(exist_ok=True)
        for arq in arqs:
            dest = sub / arq.name
            if dest.exists():
                dest = sub / f"{arq.stem}_{int(time.time())}{arq.suffix}"
            shutil.move(str(arq), str(dest))
            movidos += 1
    return {
        "ok": True,
        "preview": False,
        "movidos": movidos,
        "mensagem": f"Pasta '{alvo}' organizada! {movidos} arquivo(s) distribuído(s) em {len(plano)} categoria(s).",
    }


# --- 7. Skydive Ao Vivo + Pensieve (Memória Visual OCR em SQLite FTS5) ---

@contextmanager
def _conn_pensieve():
    mem.init_db()
    conn = sqlite3.connect(mem.DB_PATH, timeout=5.0)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pensieve_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                janela TEXT DEFAULT '',
                processo TEXT DEFAULT '',
                resumo_texto TEXT NOT NULL,
                criado_em TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS pensieve_fts USING fts5(
                janela, resumo_texto, content='pensieve_log', content_rowid='id'
            )
            """
        )
        conn.commit()
        yield conn
    finally:
        conn.close()


def registrar_frame_pensieve(janela: str, processo: str, resumo_texto: str):
    agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    txt = str(resumo_texto or "").strip()[:1200]
    if not txt:
        return
    with _conn_pensieve() as conn:
        cur = conn.execute(
            "INSERT INTO pensieve_log (janela, processo, resumo_texto, criado_em) VALUES (?, ?, ?, ?)",
            (str(janela or "")[:180], str(processo or "")[:80], txt, agora),
        )
        conn.execute(
            "INSERT INTO pensieve_fts (rowid, janela, resumo_texto) VALUES (?, ?, ?)",
            (cur.lastrowid, str(janela or "")[:180], txt),
        )
        conn.commit()


def observar_tela_continuo(duracao_s: int = 10, intervalo_s: float = 2.0) -> dict:
    """Modo Skydive Ao Vivo + Pensieve: monitora mudanças na tela por N segundos (para com 2x Esc) e salva resumo no SQLite."""
    from core.overlay import aborto_solicitado, limpar_aborto
    from core.tools.vision_uia import inspecionar_janela_ativa

    limpar_aborto()
    dur = max(2, min(40, int(duracao_s or 10)))
    passo = max(1.0, min(5.0, float(intervalo_s or 2.0)))
    fim = time.monotonic() + dur
    ultimo_sig = ""
    mudancas = []

    while time.monotonic() < fim:
        if aborto_solicitado():
            mudancas.append("Observação interrompida pelo usuário (duplo Esc).")
            break
        try:
            insp = inspecionar_janela_ativa(incluir_screenshot=False, set_of_mark=False)
            jan = str(insp.get("janela") or "Desktop")
            proc = str(insp.get("processo") or "")
            els = [str(e.get("nome") or "") for e in (insp.get("elementos") or [])[:12] if e.get("nome")]
            resumo = " | ".join(els)
            sig = f"{jan}::{resumo[:180]}"
            if sig != ultimo_sig:
                ultimo_sig = sig
                hora = datetime.now().strftime("%H:%M:%S")
                mudancas.append(f"[{hora}] {jan} ({proc}): {resumo[:180] or 'sem textos visíveis'}")
                registrar_frame_pensieve(jan, proc, resumo or jan)
        except Exception:
            pass
        restante = fim - time.monotonic()
        if restante > 0:
            time.sleep(min(passo, restante))

    return {
        "ok": True,
        "eventos": len(mudancas),
        "mensagem": f"Observação ao vivo concluída ({len(mudancas)} estado(s) capturado(s) no Pensieve):\n" + "\n".join(mudancas[:10]),
    }


def buscar_memoria_visual(consulta: str, limite: int = 6) -> dict:
    """Pesquisa no histórico Pensieve (FTS5) o que apareceu na sua tela anteriormente."""
    termos = [t for t in re.findall(r"[A-Za-zÀ-ÿ0-9_]{2,}", str(consulta or ""))][:6]
    if not termos:
        return {"ok": False, "mensagem": "Informe palavras-chave para buscar na memória visual (Pensieve)."}
    query_fts = " OR ".join(f'"{t}"' for t in termos)
    with _conn_pensieve() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.criado_em, p.janela, p.processo, p.resumo_texto
                FROM pensieve_fts f
                JOIN pensieve_log p ON p.id = f.rowid
                WHERE pensieve_fts MATCH ?
                ORDER BY bm25(pensieve_fts) LIMIT ?
                """,
                (query_fts, int(limite or 6)),
            ).fetchall()
        ]
    if not rows:
        return {"ok": True, "itens": [], "mensagem": f"Nada encontrado na memória visual para '{consulta}'."}
    linhas = [f"[{r['criado_em']}] {r['janela']}: {r['resumo_texto'][:130]}" for r in rows]
    return {"ok": True, "itens": rows, "mensagem": "Encontrado na sua memória visual (Pensieve):\n" + "\n".join(linhas)}

"""Collections local offline (estilo Grok Collections sobre SQLite WAL + FTS5 BM25 — 0 MB de vector DB)."""
from datetime import datetime
from pathlib import Path
import re
import sqlite3

from core import memory as _mem

_EXT_TEXTO = {".txt", ".md", ".py", ".js", ".ts", ".json", ".csv", ".html", ".css", ".yml", ".yaml", ".ini", ".log"}


def _conectar(db_path=None):
    caminho = str(db_path) if db_path else _mem.DB_PATH
    conn = sqlite3.connect(caminho, timeout=5.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init_collections_db(db_path=None):
    conn = _conectar(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS colecoes_docs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                colecao TEXT NOT NULL,
                arquivo TEXT NOT NULL,
                trecho_idx INTEGER NOT NULL,
                conteudo TEXT NOT NULL,
                indexado_em TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS colecoes_fts USING fts5(
                colecao,
                arquivo,
                conteudo,
                tokenize='unicode61 remove_diacritics 2'
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def _ler_conteudo_arquivo(caminho: Path) -> str:
    if caminho.suffix.lower() in _EXT_TEXTO:
        return caminho.read_text("utf-8", errors="ignore")
    try:
        from core.tools.documents import ler_arquivo_markitdown

        txt = ler_arquivo_markitdown(str(caminho))
        if txt and not txt.startswith(("Arquivo não encontrado", "Erro ao ler")):
            return txt
    except Exception:
        pass
    return caminho.read_text("utf-8", errors="ignore")


def _quebrar_trechos(texto: str, tamanho=750, sobreposicao=100) -> list[str]:
    limpo = " ".join(str(texto or "").split())
    if not limpo:
        return []
    trechos = []
    i = 0
    n = len(limpo)
    passo = max(120, int(tamanho) - int(sobreposicao))
    while i < n and len(trechos) < 120:
        pedaco = limpo[i : i + int(tamanho)].strip()
        if pedaco:
            trechos.append(pedaco)
        i += passo
    return trechos


def indexar_arquivo_colecao(caminho_arquivo: str, colecao="geral", db_path=None) -> dict:
    """Indexa um arquivo local (TXT/MD/PDF/DOCX/código) em trechos FTS5 para busca offline instantânea."""
    p = Path(str(caminho_arquivo or "").strip().strip('"'))
    if not p.is_file():
        return {"ok": False, "mensagem": f"Arquivo não encontrado: {caminho_arquivo}"}
    col = re.sub(r"[^a-zA-Z0-9_\-]+", "_", str(colecao or "geral").strip().lower()).strip("_") or "geral"
    try:
        texto = _ler_conteudo_arquivo(p)
    except Exception as exc:
        return {"ok": False, "mensagem": f"Não consegui ler '{p.name}': {exc}"}
    trechos = _quebrar_trechos(texto)
    if not trechos:
        return {"ok": False, "mensagem": f"O arquivo '{p.name}' está vazio ou sem texto legível."}

    init_collections_db(db_path)
    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    conn = _conectar(db_path)
    try:
        # Remove indexação anterior do mesmo arquivo na mesma coleção para não duplicar
        ids_ant = [r[0] for r in conn.execute("SELECT id FROM colecoes_docs WHERE colecao=? AND arquivo=?", (col, str(p))).fetchall()]
        for rid in ids_ant:
            conn.execute("DELETE FROM colecoes_fts WHERE rowid=?", (rid,))
        conn.execute("DELETE FROM colecoes_docs WHERE colecao=? AND arquivo=?", (col, str(p)))

        for idx, tr in enumerate(trechos):
            cur = conn.execute(
                "INSERT INTO colecoes_docs (colecao, arquivo, trecho_idx, conteudo, indexado_em) VALUES (?, ?, ?, ?, ?)",
                (col, str(p), idx, tr, agora),
            )
            conn.execute(
                "INSERT INTO colecoes_fts (rowid, colecao, arquivo, conteudo) VALUES (?, ?, ?, ?)",
                (cur.lastrowid, col, p.name, tr),
            )
        conn.commit()
    finally:
        conn.close()
    return {
        "ok": True,
        "colecao": col,
        "arquivo": p.name,
        "trechos": len(trechos),
        "mensagem": f"Arquivo '{p.name}' indexado na coleção '{col}' ({len(trechos)} trechos) para consulta offline.",
    }


def buscar_em_colecao(consulta: str, colecao="", limite=5, db_path=None) -> dict:
    """Busca determinística instantânea via FTS5 BM25 nos arquivos indexados (100% offline)."""
    init_collections_db(db_path)
    q = _mem._limpar_query_fts(consulta)
    if not q:
        return {"ok": False, "itens": [], "mensagem": "Informe termos para buscar na coleção."}
    col = re.sub(r"[^a-zA-Z0-9_\-]+", "_", str(colecao or "").strip().lower()).strip("_")
    conn = _conectar(db_path)
    try:
        if col:
            rows = conn.execute(
                "SELECT colecao, arquivo, conteudo FROM colecoes_fts WHERE colecao=? AND colecoes_fts MATCH ? ORDER BY bm25(colecoes_fts) LIMIT ?",
                (col, q, int(limite)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT colecao, arquivo, conteudo FROM colecoes_fts WHERE colecoes_fts MATCH ? ORDER BY bm25(colecoes_fts) LIMIT ?",
                (q, int(limite)),
            ).fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        conn.close()

    if not rows:
        return {"ok": True, "itens": [], "mensagem": f"Nenhum trecho encontrado nas coleções para '{consulta}'."}
    itens = [{"colecao": c, "arquivo": a, "trecho": t[:320]} for c, a, t in rows]
    resumo = "\n".join(f"[{it['colecao']}/{it['arquivo']}] {it['trecho']}" for it in itens)
    return {"ok": True, "itens": itens, "mensagem": resumo}


def listar_colecoes(db_path=None) -> dict:
    init_collections_db(db_path)
    conn = _conectar(db_path)
    try:
        rows = conn.execute(
            "SELECT colecao, COUNT(DISTINCT arquivo) AS arqs, COUNT(*) AS trechos FROM colecoes_docs GROUP BY colecao ORDER BY colecao"
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return {"ok": True, "colecoes": [], "mensagem": "Nenhuma coleção local indexada ainda."}
    lista = [{"colecao": c, "arquivos": a, "trechos": t} for c, a, t in rows]
    msg = "Coleções locais: " + ", ".join(f"{x['colecao']} ({x['arquivos']} arq., {x['trechos']} trechos)" for x in lista)
    return {"ok": True, "colecoes": lista, "mensagem": msg}

"""Memória determinística de longo prazo com SQLite WAL + FTS5 (BM25 + Porter) e fatos permanentes."""
from contextlib import contextmanager
from datetime import datetime
import os
import re
import sqlite3

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "jarvis_memory.db")


@contextmanager
def _conectar():
    conn = sqlite3.connect(DB_PATH, timeout=5.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _limpar_query_fts(consulta):
    tokens = re.findall(r"[0-9A-Za-zÀ-ÿ_]{2,}", str(consulta or ""))
    if not tokens:
        return ""
    unicos = list(dict.fromkeys(tokens[:8]))
    return " OR ".join(f'"{t}"' for t in unicos)


def init_db():
    with _conectar() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS memorias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                categoria TEXT NOT NULL,
                conteudo TEXT NOT NULL,
                criado_em TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS fatos_usuario (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chave TEXT UNIQUE NOT NULL,
                categoria TEXT NOT NULL DEFAULT 'geral',
                valor TEXT NOT NULL,
                atualizado_em TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS memorias_fts
            USING fts5(categoria, conteudo, tokenize='porter unicode61')
            """
        )
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS eventos_fts
            USING fts5(origem, texto, criado_em UNINDEXED, tokenize='porter unicode61')
            """
        )
        # Backfill automático se houver memórias antigas ainda não indexadas no FTS5
        qtd_mem = conn.execute("SELECT COUNT(*) FROM memorias").fetchone()[0]
        qtd_fts = conn.execute("SELECT COUNT(*) FROM memorias_fts").fetchone()[0]
        if qtd_mem > 0 and qtd_fts == 0:
            conn.execute("INSERT INTO memorias_fts(rowid, categoria, conteudo) SELECT id, categoria, conteudo FROM memorias")


def salvar_memoria(conteudo, categoria="geral"):
    init_db()
    texto = str(conteudo or "").strip()
    cat = str(categoria or "geral").strip() or "geral"
    if not texto:
        return "Conteúdo vazio; nenhuma memória salva."
    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    with _conectar() as conn:
        cur = conn.execute(
            "INSERT INTO memorias (categoria, conteudo, criado_em) VALUES (?, ?, ?)",
            (cat, texto, agora),
        )
        conn.execute(
            "INSERT INTO memorias_fts (rowid, categoria, conteudo) VALUES (?, ?, ?)",
            (cur.lastrowid, cat, texto),
        )
    return f"Memória salva ({cat}): {texto}"


def salvar_fato(chave, valor, categoria="geral"):
    """Salva ou atualiza fato permanente estruturado (contatos, apelidos, pastas, regras pessoais)."""
    init_db()
    k = str(chave or "").strip()
    v = str(valor or "").strip()
    cat = str(categoria or "geral").strip() or "geral"
    if not k or not v:
        return "Informe chave e valor para salvar o fato."
    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    with _conectar() as conn:
        conn.execute(
            """
            INSERT INTO fatos_usuario (chave, categoria, valor, atualizado_em)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(chave) DO UPDATE SET
                categoria = excluded.categoria,
                valor = excluded.valor,
                atualizado_em = excluded.atualizado_em
            """,
            (k, cat, v, agora),
        )
    return f"Fato permanente salvo [{cat}] {k}: {v}"


def listar_fatos(categoria=None, limite=25):
    init_db()
    with _conectar() as conn:
        if categoria:
            rows = conn.execute(
                "SELECT categoria, chave, valor, atualizado_em FROM fatos_usuario WHERE lower(categoria)=lower(?) ORDER BY id DESC LIMIT ?",
                (str(categoria).strip(), int(limite)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT categoria, chave, valor, atualizado_em FROM fatos_usuario ORDER BY categoria ASC, chave ASC LIMIT ?",
                (int(limite),),
            ).fetchall()
    if not rows:
        return "Nenhum fato permanente cadastrado ainda."
    return "\n".join(f"- [{cat}] {chave}: {val}" for cat, chave, val, _ in rows)


def registrar_evento(origem, texto):
    """Indexa turno/comando no log FTS5 para busca determinística instantânea via BM25."""
    txt = str(texto or "").strip()
    if not txt:
        return False
    init_db()
    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    with _conectar() as conn:
        conn.execute(
            "INSERT INTO eventos_fts (origem, texto, criado_em) VALUES (?, ?, ?)",
            (str(origem or "sistema").strip(), txt[:1500], agora),
        )
    return True


def buscar_memorias_fts(consulta, limite=8):
    """Busca determinística instantânea via SQLite FTS5 (BM25) em memórias, fatos e histórico."""
    init_db()
    q_fts = _limpar_query_fts(consulta)
    if not q_fts:
        return "Informe palavras-chave para buscar na memória."
    achados = []
    vistos = set()
    with _conectar() as conn:
        # 1) Fatos permanentes exatos/parciais
        termo_like = f"%{str(consulta or '').strip()}%"
        for cat, chave, val in conn.execute(
            "SELECT categoria, chave, valor FROM fatos_usuario WHERE chave LIKE ? OR valor LIKE ? LIMIT 5",
            (termo_like, termo_like),
        ).fetchall():
            linha = f"- [fato/{cat}] {chave}: {val}"
            if linha not in vistos:
                vistos.add(linha)
                achados.append(linha)

        # 2) Memórias indexadas FTS5 (BM25)
        for cat, txt in conn.execute(
            "SELECT categoria, conteudo FROM memorias_fts WHERE memorias_fts MATCH ? ORDER BY bm25(memorias_fts) LIMIT ?",
            (q_fts, int(limite)),
        ).fetchall():
            linha = f"- [{cat}] {txt}"
            if linha not in vistos:
                vistos.add(linha)
                achados.append(linha)

        # 3) Log de eventos/conversas FTS5 (BM25)
        restante = max(1, int(limite) - len(achados))
        if len(achados) < int(limite):
            for origem, txt, dt in conn.execute(
                "SELECT origem, texto, criado_em FROM eventos_fts WHERE eventos_fts MATCH ? ORDER BY bm25(eventos_fts) LIMIT ?",
                (q_fts, restante),
            ).fetchall():
                resumo = txt[:220] + ("..." if len(txt) > 220 else "")
                linha = f"- [log/{origem} {dt}] {resumo}"
                if linha not in vistos:
                    vistos.add(linha)
                    achados.append(linha)

    if not achados:
        return f"Nenhuma memória encontrada para '{consulta}'."
    return "\n".join(achados[: int(limite)])


def listar_memorias(limite=20):
    init_db()
    with _conectar() as conn:
        rows = conn.execute(
            "SELECT categoria, conteudo, criado_em FROM memorias ORDER BY id DESC LIMIT ?",
            (int(limite),),
        ).fetchall()
    if not rows:
        return "Nenhuma memória salva ainda."
    return "\n".join(f"- [{cat}] {txt} ({dt})" for cat, txt, dt in rows)


def resumo_para_prompt(consulta="", max_chars=750):
    """Injeta fatos permanentes + memórias relevantes via FTS5 de forma compacta (~150 tokens)."""
    init_db()
    blocos = []
    with _conectar() as conn:
        fatos = conn.execute(
            "SELECT categoria, chave, valor FROM fatos_usuario ORDER BY id DESC LIMIT 12"
        ).fetchall()
        if fatos:
            itens_f = "; ".join(f"{k} ({cat}): {v}" for cat, k, v in fatos)
            blocos.append(f"FATOS PERMANENTES DO USUÁRIO: {itens_f}")

        relevantes = []
        q_fts = _limpar_query_fts(consulta)
        if q_fts:
            try:
                for cat, txt in conn.execute(
                    "SELECT categoria, conteudo FROM memorias_fts WHERE memorias_fts MATCH ? ORDER BY bm25(memorias_fts) LIMIT 4",
                    (q_fts,),
                ).fetchall():
                    relevantes.append(f"({cat}) {txt}")
            except sqlite3.OperationalError:
                pass

        if len(relevantes) < 4:
            for cat, txt in conn.execute(
                "SELECT categoria, conteudo FROM memorias ORDER BY id DESC LIMIT 6"
            ).fetchall():
                item = f"({cat}) {txt}"
                if item not in relevantes:
                    relevantes.append(item)
                if len(relevantes) >= 6:
                    break

        if relevantes:
            blocos.append("MEMÓRIAS RECENTES/RELEVANTES: " + " | ".join(relevantes))

    if not blocos:
        return ""
    texto = "\n" + "\n".join(blocos) + "\n"
    if len(texto) > max_chars:
        texto = texto[: max_chars - 3].rstrip() + "...\n"
    return texto

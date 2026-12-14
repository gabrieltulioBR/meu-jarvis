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
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS episodios_resumo (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                data_dia TEXT NOT NULL,
                resumo TEXT NOT NULL,
                topicos TEXT NOT NULL DEFAULT '',
                criado_em TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS lembretes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                texto TEXT NOT NULL,
                dispara_em_ts REAL NOT NULL,
                horario_str TEXT NOT NULL,
                disparado INTEGER NOT NULL DEFAULT 0,
                criado_em TEXT NOT NULL
            )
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




_BLOQUEIO_SEGREDOS_MEM = re.compile(
    r"\b(senha|password|passphrase|token|api[\s_-]?key|chave\s+de\s+api|chave\s+secreta|secret|pin\b|cvv|cart[aã]o\s+de\s+cr[eé]dito)\b"
    r"|gsk_[A-Za-z0-9_\-]{8,}|AIza[0-9A-Za-z_\-]{12,}|nvapi-[A-Za-z0-9_\-]{8,}|sk-[A-Za-z0-9_\-]{12,}|Bearer\s+[A-Za-z0-9._\-]{10,}",
    re.I,
)


def contem_segredo_sensivel(texto) -> bool:
    return bool(_BLOQUEIO_SEGREDOS_MEM.search(str(texto or "")))


def extrair_fatos_automaticos(texto_usuario) -> list[dict]:
    """Extrai fatos permanentes úteis (contatos, pastas, preferências) por regras PT-BR sem gastar LLM; bloqueia segredos."""
    bruto = " ".join(str(texto_usuario or "").split()).strip()
    if len(bruto) < 8 or contem_segredo_sensivel(bruto):
        return []

    salvos = []
    # 1) Contatos e relações pessoais
    m_rel = re.search(
        r"\b(?:[Mm]eu|[Mm]inha)\s+(amigo|amiga|m[aã]e|pai|irm[aã]o|irm[aã]|namorada|namorado|chefe|colega)\s+(?:se\s+chama\s+|é\s+)?([A-ZÀ-Ý][a-zà-ÿ]+(?:\s+[A-ZÀ-Ý][a-zà-ÿ]+)?)",
        bruto,
    )
    if m_rel:
        rel, nome = m_rel.group(1).lower(), m_rel.group(2).strip()
        salvar_fato(nome, f"{rel} do usuário", categoria="contato")
        salvos.append({"chave": nome, "categoria": "contato", "valor": f"{rel} do usuário"})

    m_num = re.search(
        r"\bo\s+(?:n[uú]mero|contato|whatsapp|telefone)\s+(?:de|da|do)\s+([A-Za-zÀ-ÿ]+(?:\s+[A-Za-zÀ-ÿ]+)?)\s+(?:é|e)\s+([+\d\s()\-]{8,22})",
        bruto,
        re.I,
    )
    if m_num:
        nome, num = m_num.group(1).strip(), m_num.group(2).strip()
        salvar_fato(f"contato {nome}", num, categoria="contato")
        salvos.append({"chave": f"contato {nome}", "categoria": "contato", "valor": num})

    # 2) Pastas e diretórios de trabalho
    m_pasta = re.search(
        r"\b(?:minha\s+pasta\s+(?:de\s+[\wÀ-ÿ]+\s+)?|meus\s+projetos\s+)(?:fica|ficam|est[aá]|est[aã]o)\s+em\s+([^.,;!?]{3,120})",
        bruto,
        re.I,
    )
    if m_pasta:
        caminho = m_pasta.group(1).strip()
        salvar_fato("pasta_trabalho", caminho, categoria="pasta")
        salvos.append({"chave": "pasta_trabalho", "categoria": "pasta", "valor": caminho})

    # 3) Preferências explícitas
    m_pref = re.search(
        r"\b(?:lembr[ae]\s+que\s+eu\s+(?:prefiro|gosto\s+de|uso)|eu\s+prefiro\s+(?:usar\s+)?)([^.!?]{4,120})",
        bruto,
        re.I,
    )
    if m_pref:
        pref_val = m_pref.group(1).strip()
        chave_pref = f"preferencia_{abs(hash(pref_val.lower())) % 10000}"
        salvar_fato(chave_pref, pref_val, categoria="preferencia")
        salvos.append({"chave": chave_pref, "categoria": "preferencia", "valor": pref_val})

    return salvos


def registrar_episodio(resumo, topicos=""):
    """Consolida um resumo episódico de sessão/atividade no SQLite WAL."""
    txt = str(resumo or "").strip()
    if not txt or contem_segredo_sensivel(txt):
        return False
    init_db()
    agora = datetime.now()
    with _conectar() as conn:
        conn.execute(
            "INSERT INTO episodios_resumo (data_dia, resumo, topicos, criado_em) VALUES (?, ?, ?, ?)",
            (agora.strftime("%d/%m/%Y"), txt[:500], str(topicos or "")[:200], agora.strftime("%d/%m/%Y %H:%M")),
        )
    return True


def listar_episodios_recentes(limite=3):
    init_db()
    with _conectar() as conn:
        return conn.execute(
            "SELECT data_dia, resumo, criado_em FROM episodios_resumo ORDER BY id DESC LIMIT ?",
            (int(limite),),
        ).fetchall()


def criar_lembrete_db(texto, dispara_em_ts, horario_str):
    init_db()
    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    with _conectar() as conn:
        cur = conn.execute(
            "INSERT INTO lembretes (texto, dispara_em_ts, horario_str, disparado, criado_em) VALUES (?, ?, ?, 0, ?)",
            (str(texto).strip()[:300], float(dispara_em_ts), str(horario_str), agora),
        )
        return int(cur.lastrowid)


def listar_lembretes_pendentes():
    init_db()
    with _conectar() as conn:
        return conn.execute(
            "SELECT id, texto, dispara_em_ts, horario_str FROM lembretes WHERE disparado = 0 ORDER BY dispara_em_ts ASC"
        ).fetchall()


def consumir_lembretes_vencidos(agora_ts):
    init_db()
    with _conectar() as conn:
        vencidos = conn.execute(
            "SELECT id, texto, horario_str FROM lembretes WHERE disparado = 0 AND dispara_em_ts <= ? ORDER BY dispara_em_ts ASC",
            (float(agora_ts),),
        ).fetchall()
        if vencidos:
            ids = [(r[0],) for r in vencidos]
            conn.executemany("UPDATE lembretes SET disparado = 1 WHERE id = ?", ids)
        return vencidos


def resumo_para_prompt(consulta="", max_chars=900):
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

        episodios = conn.execute(
            "SELECT data_dia, resumo FROM episodios_resumo ORDER BY id DESC LIMIT 2"
        ).fetchall()
        if episodios:
            ep_txt = " | ".join(f"[{d}] {r[:110]}" for d, r in episodios)
            blocos.append(f"SESSÕES RECENTES: {ep_txt}")

    if not blocos:
        return ""
    texto = "\n" + "\n".join(blocos) + "\n"
    if len(texto) > max_chars:
        texto = texto[: max_chars - 3].rstrip() + "...\n"
    return texto

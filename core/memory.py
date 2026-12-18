"""Memória determinística de longo prazo com SQLite WAL + FTS5 (BM25 + Porter) e fatos permanentes."""
from contextlib import contextmanager
from datetime import datetime
import json
import os
import re
import sqlite3
import time
import uuid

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
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessao_ativa (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                mensagens_json TEXT NOT NULL,
                atualizado_em_ts REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sync_estado (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                pendente_envio INTEGER NOT NULL DEFAULT 0,
                ultima_revisao_local TEXT NOT NULL DEFAULT '',
                ultima_sincronizacao_nuvem TEXT NOT NULL DEFAULT '',
                sessoes_offline_acumuladas INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chats (
                id TEXT PRIMARY KEY,
                titulo TEXT NOT NULL,
                fixado INTEGER NOT NULL DEFAULT 0,
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL,
                atualizado_ts REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_mensagens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id TEXT NOT NULL,
                role TEXT NOT NULL,
                conteudo TEXT NOT NULL,
                origem TEXT NOT NULL DEFAULT '',
                ms INTEGER,
                criado_em TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_chat_mensagens_chat_id ON chat_mensagens(chat_id, id)"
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
    marcar_sync_pendente(incrementar_sessao=False)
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
    marcar_sync_pendente(incrementar_sessao=False)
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
    marcar_sync_pendente(incrementar_sessao=False)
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






def obter_sync_estado() -> dict:
    """Retorna o estado atual da fila de pendências offline para o Google Drive."""
    init_db()
    with _conectar() as conn:
        row = conn.execute(
            "SELECT pendente_envio, ultima_revisao_local, ultima_sincronizacao_nuvem, sessoes_offline_acumuladas FROM sync_estado WHERE id = 1"
        ).fetchone()
    if not row:
        return {
            "pendente_envio": False,
            "ultima_revisao_local": "",
            "ultima_sincronizacao_nuvem": "",
            "sessoes_offline_acumuladas": 0,
        }
    return {
        "pendente_envio": bool(row[0]),
        "ultima_revisao_local": str(row[1] or ""),
        "ultima_sincronizacao_nuvem": str(row[2] or ""),
        "sessoes_offline_acumuladas": int(row[3] or 0),
    }


def marcar_sync_pendente(incrementar_sessao=False) -> dict:
    """Marca pendência local de sincronização no SQLite (sem custo de rede)."""
    init_db()
    agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    inc = 1 if incrementar_sessao else 0
    with _conectar() as conn:
        conn.execute(
            """
            INSERT INTO sync_estado (id, pendente_envio, ultima_revisao_local, ultima_sincronizacao_nuvem, sessoes_offline_acumuladas)
            VALUES (1, 1, ?, '', ?)
            ON CONFLICT(id) DO UPDATE SET
                pendente_envio = 1,
                ultima_revisao_local = excluded.ultima_revisao_local,
                sessoes_offline_acumuladas = sync_estado.sessoes_offline_acumuladas + ?
            """,
            (agora, inc, inc),
        )
    return obter_sync_estado()


def marcar_sync_concluido() -> dict:
    """Zera pendente_envio e sessoes_offline_acumuladas após reconciliação confirmada no Google Drive."""
    init_db()
    agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    with _conectar() as conn:
        conn.execute(
            """
            INSERT INTO sync_estado (id, pendente_envio, ultima_revisao_local, ultima_sincronizacao_nuvem, sessoes_offline_acumuladas)
            VALUES (1, 0, ?, ?, 0)
            ON CONFLICT(id) DO UPDATE SET
                pendente_envio = 0,
                ultima_sincronizacao_nuvem = excluded.ultima_sincronizacao_nuvem,
                sessoes_offline_acumuladas = 0
            """,
            (agora, agora),
        )
    return obter_sync_estado()


class SessionCache:
    """Cache vivo da conversa ativa em RAM (64.000 chars / 80 turnos) com alerta em 85%, compactação e destilação."""

    def __init__(self, max_chars=None, max_turnos=None, limiar_alerta=0.85):
        self.max_chars = int(max_chars or os.getenv("JARVIS_CACHE_MAX_CHARS", "64000"))
        self.max_turnos = int(max_turnos or os.getenv("JARVIS_CACHE_MAX_TURNOS", "80"))
        self.limiar_alerta = float(limiar_alerta)
        self._mensagens = []
        self._alerta_emitido = False
        self._turnos_desde_checkpoint = 0

    def salvar_checkpoint(self) -> bool:
        """Persiste checkpoint leve da sessão ativa no SQLite (sem segredos) para sobreviver a quedas."""
        init_db()
        seguras = [
            m for m in self._mensagens
            if not contem_segredo_sensivel(m.get("content", ""))
        ]
        if not seguras:
            return False
        with _conectar() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO sessao_ativa (id, mensagens_json, atualizado_em_ts) VALUES (1, ?, ?)",
                (json.dumps(seguras, ensure_ascii=False), time.time()),
            )
        self._turnos_desde_checkpoint = 0
        return True

    def limpar_checkpoint(self):
        init_db()
        with _conectar() as conn:
            conn.execute("DELETE FROM sessao_ativa WHERE id = 1")
        self._turnos_desde_checkpoint = 0

    def restaurar_ou_destilar_checkpoint(self, max_idade_horas=6.0) -> dict:
        """Restaura sessão interrompida se recente (<6h) ou destila no SQLite se antiga."""
        init_db()
        with _conectar() as conn:
            row = conn.execute("SELECT mensagens_json, atualizado_em_ts FROM sessao_ativa WHERE id = 1").fetchone()
        if not row:
            return {"acao": "nenhuma", "mensagens": 0}
        try:
            msgs = json.loads(row[0] or "[]")
            if not isinstance(msgs, list):
                msgs = []
        except ValueError:
            msgs = []
        idade_s = max(0.0, time.time() - float(row[1] or 0.0))
        if not msgs:
            self.limpar_checkpoint()
            return {"acao": "nenhuma", "mensagens": 0}

        if idade_s <= float(max_idade_horas) * 3600.0:
            self._mensagens = [m for m in msgs if isinstance(m, dict) and m.get("role") and m.get("content")]
            return {"acao": "restaurada", "mensagens": len(self._mensagens)}

        self._mensagens = [m for m in msgs if isinstance(m, dict) and m.get("role") and m.get("content")]
        res = self.destilar_e_limpar()
        marcar_sync_pendente(incrementar_sessao=True)
        return {"acao": "destilada", "mensagens": res.get("mensagens_descartadas", 0)}

    def adicionar(self, role, content, tag=""):
        txt = str(content or "").strip()
        if not txt:
            return
        self._mensagens.append({"role": str(role), "content": txt, "tag": str(tag or "")})
        self._turnos_desde_checkpoint += 1
        if self.total_chars > self.max_chars or self.total_turnos > self.max_turnos:
            self.compactar_antigos()
        elif self._turnos_desde_checkpoint >= 3 or self.percentual_uso() >= self.limiar_alerta:
            try:
                self.salvar_checkpoint()
            except Exception:
                pass

    @property
    def total_chars(self) -> int:
        return sum(len(m.get("content", "")) for m in self._mensagens)

    @property
    def total_turnos(self) -> int:
        return len(self._mensagens)

    def percentual_uso(self) -> float:
        p_chars = self.total_chars / float(max(1, self.max_chars))
        p_turnos = self.total_turnos / float(max(1, self.max_turnos))
        return round(max(p_chars, p_turnos), 3)

    def verificar_alerta_capacidade(self) -> str:
        """Retorna aviso claro uma única vez quando o cache da sessão atingir >= 85% do limite."""
        uso = self.percentual_uso()
        if uso >= self.limiar_alerta and not self._alerta_emitido:
            self._alerta_emitido = True
            pct = min(100, int(round(uso * 100)))
            return (
                f"Atenção, senhor: o cache da conversa atual atingiu {pct}% do limite. "
                "Me diga o que deseja manter salvo antes que eu compacte os trechos mais antigos."
            )
        return ""

    def ultimas_mensagens(self, limite_turnos=16, max_chars=14000) -> list[dict]:
        """Retorna janela recente pronta para o SDK OpenAI/Gemini sem estourar a janela de contexto."""
        selecionadas = []
        acum = 0
        for m in reversed(self._mensagens[-int(limite_turnos) :]):
            tam = len(m["content"])
            if selecionadas and (acum + tam) > int(max_chars):
                break
            selecionadas.append({"role": m["role"], "content": m["content"]})
            acum += tam
        selecionadas.reverse()
        return selecionadas

    def compactar_antigos(self) -> bool:
        """Destila os 40% mais antigos em episodios_resumo no SQLite e mantém os turnos recentes em RAM."""
        if len(self._mensagens) < 4:
            return False
        corte = max(2, int(len(self._mensagens) * 0.4))
        antigos = self._mensagens[:corte]
        self._mensagens = self._mensagens[corte:]
        self._alerta_emitido = False

        trechos = []
        for m in antigos:
            if m["role"] == "user":
                extrair_fatos_automaticos(m["content"])
            if not contem_segredo_sensivel(m["content"]):
                trechos.append(f"{m['role']}: {m['content'][:120]}")
        if trechos:
            resumo = " | ".join(trechos[:6])
            registrar_episodio(f"[Compactação de sessão] {resumo[:460]}", topicos="sessao_compactada")
        try:
            self.salvar_checkpoint()
        except Exception:
            pass
        return True

    def compactar_inteligente(self, manter_recentes=6) -> dict:
        """Compactação em 2 fases (padrão Claude /compact): (1) limpa dumps técnicos antigos; (2) resume histórico antigo preservando T0."""
        chars_antes = self.total_chars
        turnos_antes = self.total_turnos
        if not self._mensagens:
            return {"compactado": False, "chars_antes": 0, "chars_depois": 0, "dumps_limpos": 0}

        # Fase 1: purga saídas técnicas extensas (OCR, Set-of-Mark, logs) das mensagens mais antigas
        dumps_limpos = 0
        marcadores_dump = ("Janela real:", "Controles Set-of-Mark:", "[CONTEXTO AUTOMÁTICO", "Traceback (")
        limite_f1 = max(0, len(self._mensagens) - 2)
        for i in range(limite_f1):
            c = self._mensagens[i]["content"]
            if len(c) > 420 and (any(m in c for m in marcadores_dump) or c.count("\n") >= 8):
                self._mensagens[i]["content"] = c[:140].rstrip() + " … [saída técnica compactada]"
                dumps_limpos += 1

        # Fase 2: resume turnos mais antigos em 1 bloco compacto mantendo os últimos manter_recentes frescos
        resumidos = 0
        manter = max(2, int(manter_recentes))
        if len(self._mensagens) > manter:
            antigos = self._mensagens[:-manter]
            recentes = self._mensagens[-manter:]
            resumidos = len(antigos)
            trechos = []
            for m in antigos:
                if m["role"] == "user":
                    extrair_fatos_automaticos(m["content"])
                if not contem_segredo_sensivel(m["content"]):
                    trechos.append(f"{m['role']}: {m['content'][:95]}")
            resumo_txt = " | ".join(trechos[-6:])[:420]
            if resumo_txt:
                registrar_episodio(f"[Compactação /compact] {resumo_txt}", topicos="compactacao_2fases")
                self._mensagens = [
                    {"role": "assistant", "content": f"[Resumo compacto anterior] {resumo_txt}", "ts": time.time()},
                    *recentes,
                ]
            else:
                self._mensagens = recentes

        self._alerta_emitido = False
        try:
            self.salvar_checkpoint()
        except Exception:
            pass
        return {
            "compactado": (dumps_limpos > 0 or resumidos > 0),
            "dumps_limpos": dumps_limpos,
            "turnos_resumidos": resumidos,
            "turnos_antes": turnos_antes,
            "turnos_depois": self.total_turnos,
            "chars_antes": chars_antes,
            "chars_depois": self.total_chars,
        }

    def destilar_e_limpar(self) -> dict:
        """Destila fatos e resumo relevante da sessão para o SQLite e descarta o histórico bruto da RAM."""
        qtd_antes = len(self._mensagens)
        if not self._mensagens:
            return {"destilado": False, "mensagens_descartadas": 0, "fatos_salvos": 0}

        fatos_salvos = 0
        pedidos_usr = []
        respostas_ass = []
        for m in self._mensagens:
            txt = m["content"]
            if m["role"] == "user":
                fatos_salvos += len(extrair_fatos_automaticos(txt))
                if not contem_segredo_sensivel(txt):
                    pedidos_usr.append(txt[:110])
            elif m["role"] == "assistant" and not contem_segredo_sensivel(txt):
                respostas_ass.append(txt[:110])

        resumo_sessao = ""
        if pedidos_usr:
            resumo_sessao = "Pedidos: " + "; ".join(pedidos_usr[-4:])
            if respostas_ass:
                resumo_sessao += " | Última resposta: " + respostas_ass[-1]
            registrar_episodio(resumo_sessao[:480], topicos="destilacao_sessao")

        self._mensagens.clear()
        self._alerta_emitido = False
        try:
            self.limpar_checkpoint()
        except Exception:
            pass
        return {
            "destilado": bool(resumo_sessao or fatos_salvos),
            "mensagens_descartadas": qtd_antes,
            "fatos_salvos": fatos_salvos,
            "resumo": resumo_sessao,
        }


def verificar_tamanho_banco(limite_mb=25.0) -> dict:
    """Monitora o tamanho de jarvis_memory.db e alerta quando ultrapassar limite_mb (padrão 25 MB)."""
    tam_bytes = os.path.getsize(DB_PATH) if os.path.isfile(DB_PATH) else 0
    tam_mb = round(tam_bytes / (1024 * 1024), 2)
    excedeu = tam_mb >= float(limite_mb)
    aviso = (
        f"O banco de memória local atingiu {tam_mb:.1f} MB (acima de {limite_mb:.0f} MB). "
        "Deseja arquivar e limpar registros antigos para liberar espaço no SSD?"
        if excedeu
        else ""
    )
    return {"tamanho_mb": tam_mb, "limite_mb": float(limite_mb), "excedeu": excedeu, "aviso": aviso}


def arquivar_e_limpar_banco_antigo(manter_episodios=40) -> dict:
    """Remove logs antigos de eventos_fts e episódios excedentes, executando VACUUM no SQLite."""
    init_db()
    with _conectar() as conn:
        conn.execute("DELETE FROM eventos_fts WHERE rowid NOT IN (SELECT rowid FROM eventos_fts ORDER BY rowid DESC LIMIT 200)")
        conn.execute(
            "DELETE FROM episodios_resumo WHERE id NOT IN (SELECT id FROM episodios_resumo ORDER BY id DESC LIMIT ?)",
            (int(manter_episodios),),
        )
    conn = sqlite3.connect(DB_PATH, timeout=5.0)
    try:
        conn.execute("VACUUM")
    finally:
        conn.close()
    st = verificar_tamanho_banco()
    return {"ok": True, "tamanho_mb": st["tamanho_mb"], "mensagem": f"Registros antigos limpos. Banco atual: {st['tamanho_mb']:.2f} MB."}


def coletar_memoria_para_prompt(consulta=""):
    """Fontes de memória do banco já separadas em itens: (fatos, memorias, episodios). Sem formatação nem teto."""
    init_db()
    with _conectar() as conn:
        fatos = [
            f"{k} ({cat}): {v}"
            for cat, k, v in conn.execute(
                "SELECT categoria, chave, valor FROM fatos_usuario ORDER BY id DESC LIMIT 12"
            ).fetchall()
        ]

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

        episodios = [
            f"[{d}] {r[:110]}"
            for d, r in conn.execute("SELECT data_dia, resumo FROM episodios_resumo ORDER BY id DESC LIMIT 2").fetchall()
        ]
    return fatos, relevantes, episodios


def resumo_para_prompt(consulta="", max_chars=900):
    """Injeta fatos permanentes + memórias relevantes via FTS5 de forma compacta (~150 tokens)."""
    fatos, relevantes, episodios = coletar_memoria_para_prompt(consulta)
    blocos = []
    if fatos:
        blocos.append(f"FATOS PERMANENTES DO USUÁRIO: {'; '.join(fatos)}")
    if relevantes:
        blocos.append("MEMÓRIAS RECENTES/RELEVANTES: " + " | ".join(relevantes))
    if episodios:
        blocos.append(f"SESSÕES RECENTES: {' | '.join(episodios)}")
    if not blocos:
        return ""
    texto = "\n" + "\n".join(blocos) + "\n"
    if len(texto) > max_chars:
        texto = texto[: max_chars - 3].rstrip() + "...\n"
    return texto


# --- MÚLTIPLOS CHATS PERSISTIDOS (ESTILO GROK / CHATGPT / CLAUDE) ---

def _resumir_titulo_chat(texto, limite=44) -> str:
    limpo = " ".join(str(texto or "").split()).strip(" .,:;!?\"'")
    if not limpo:
        return "Novo chat"
    if len(limpo) <= limite:
        return limpo
    return limpo[: limite - 1].rstrip() + "…"


def criar_chat(titulo="Novo chat") -> dict:
    """Cria uma nova conversa isolada no SQLite e retorna seus metadados."""
    init_db()
    chat_id = "chat_" + uuid.uuid4().hex[:10]
    tit = _resumir_titulo_chat(titulo) if str(titulo or "").strip() else "Novo chat"
    agora = datetime.now().strftime("%d/%m %H:%M")
    ts = time.time()
    with _conectar() as conn:
        conn.execute(
            "INSERT INTO chats (id, titulo, fixado, criado_em, atualizado_em, atualizado_ts) VALUES (?, ?, 0, ?, ?, ?)",
            (chat_id, tit, agora, agora, ts),
        )
    return {
        "id": chat_id,
        "titulo": tit,
        "fixado": False,
        "criado_em": agora,
        "atualizado_em": agora,
        "preview": "",
        "qtd_mensagens": 0,
    }


def listar_chats(busca="", limite=50) -> list[dict]:
    """Lista chats ordenados por fixados primeiro e última atividade, com prévia e busca."""
    init_db()
    termo = str(busca or "").strip().lower()
    with _conectar() as conn:
        rows = conn.execute(
            """
            SELECT c.id, c.titulo, c.fixado, c.criado_em, c.atualizado_em,
                   (SELECT COUNT(*) FROM chat_mensagens m WHERE m.chat_id = c.id) AS qtd,
                   (SELECT m.conteudo FROM chat_mensagens m WHERE m.chat_id = c.id ORDER BY m.id DESC LIMIT 1) AS ultima
            FROM chats c
            ORDER BY c.fixado DESC, c.atualizado_ts DESC
            LIMIT ?
            """,
            (int(limite),),
        ).fetchall()
    saida = []
    for cid, tit, fix, cr, at, qtd, ult in rows:
        prev = " ".join(str(ult or "").split())[:90]
        if termo and termo not in str(tit or "").lower() and termo not in prev.lower():
            continue
        saida.append(
            {
                "id": cid,
                "titulo": tit,
                "fixado": bool(fix),
                "criado_em": cr,
                "atualizado_em": at,
                "qtd_mensagens": int(qtd or 0),
                "preview": prev,
            }
        )
    return saida


def obter_chat(chat_id) -> dict | None:
    init_db()
    with _conectar() as conn:
        row = conn.execute(
            "SELECT id, titulo, fixado, criado_em, atualizado_em FROM chats WHERE id = ?",
            (str(chat_id or ""),),
        ).fetchone()
    if not row:
        return None
    return {
        "id": row[0],
        "titulo": row[1],
        "fixado": bool(row[2]),
        "criado_em": row[3],
        "atualizado_em": row[4],
    }


def obter_ou_criar_chat_padrao() -> dict:
    """Retorna o chat mais recente ou cria um novo se ainda não houver nenhum."""
    chats = listar_chats(limite=1)
    if chats:
        return chats[0]
    return criar_chat("Novo chat")


def obter_mensagens_chat(chat_id, limite=200) -> list[dict]:
    init_db()
    with _conectar() as conn:
        rows = conn.execute(
            """
            SELECT id, role, conteudo, origem, ms, criado_em
            FROM chat_mensagens
            WHERE chat_id = ?
            ORDER BY id ASC
            LIMIT ?
            """,
            (str(chat_id or ""), int(limite)),
        ).fetchall()
    return [
        {
            "id": int(r[0]),
            "role": r[1],
            "conteudo": r[2],
            "origem": r[3] or "",
            "ms": r[4],
            "criado_em": r[5],
        }
        for r in rows
    ]


def adicionar_mensagem_chat(chat_id, role, conteudo, origem="", ms=None) -> dict:
    """Persiste mensagem no chat (mascarando segredos) e auto-titula 'Novo chat' na 1ª fala do usuário."""
    init_db()
    cid = str(chat_id or "").strip()
    if not cid or not obter_chat(cid):
        cid = obter_ou_criar_chat_padrao()["id"]
    txt = str(conteudo or "").strip()
    if not txt:
        return {"chat_id": cid, "salvo": False}
    if contem_segredo_sensivel(txt):
        txt_salvo = "[Conteúdo sensível ocultado por segurança]"
    else:
        txt_salvo = txt[:8000]
    agora = datetime.now().strftime("%d/%m %H:%M")
    ts = time.time()
    novo_titulo = None
    with _conectar() as conn:
        conn.execute(
            "INSERT INTO chat_mensagens (chat_id, role, conteudo, origem, ms, criado_em) VALUES (?, ?, ?, ?, ?, ?)",
            (cid, str(role), txt_salvo, str(origem or ""), int(ms) if ms is not None else None, agora),
        )
        row = conn.execute("SELECT titulo FROM chats WHERE id = ?", (cid,)).fetchone()
        if row and row[0] == "Novo chat" and str(role) == "user" and not contem_segredo_sensivel(txt):
            novo_titulo = _resumir_titulo_chat(txt)
            conn.execute(
                "UPDATE chats SET titulo = ?, atualizado_em = ?, atualizado_ts = ? WHERE id = ?",
                (novo_titulo, agora, ts, cid),
            )
        else:
            conn.execute(
                "UPDATE chats SET atualizado_em = ?, atualizado_ts = ? WHERE id = ?",
                (agora, ts, cid),
            )
    return {"chat_id": cid, "salvo": True, "titulo": novo_titulo, "criado_em": agora}


def renomear_chat(chat_id, novo_titulo) -> bool:
    init_db()
    tit = _resumir_titulo_chat(novo_titulo, limite=60)
    if not tit:
        return False
    with _conectar() as conn:
        cur = conn.execute("UPDATE chats SET titulo = ? WHERE id = ?", (tit, str(chat_id or "")))
        return cur.rowcount > 0


def fixar_chat(chat_id, fixado=True) -> bool:
    init_db()
    with _conectar() as conn:
        cur = conn.execute("UPDATE chats SET fixado = ? WHERE id = ?", (1 if fixado else 0, str(chat_id or "")))
        return cur.rowcount > 0


def excluir_chat(chat_id) -> bool:
    init_db()
    cid = str(chat_id or "")
    with _conectar() as conn:
        conn.execute("DELETE FROM chat_mensagens WHERE chat_id = ?", (cid,))
        cur = conn.execute("DELETE FROM chats WHERE id = ?", (cid,))
        return cur.rowcount > 0

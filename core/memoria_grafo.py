"""Memória em grafo leve com reforço de peso (SQLite, stdlib pura, 0 MB extra).

Tabelas no mesmo `jarvis_memory.db`:
  grafo_nos(id, nome, tipo, acessos, atualizado_em)
  grafo_arestas(origem_id, relacao, destino_id, peso, atualizado_em)

Cada vez que a mesma relação reaparece, o `peso` da aresta sobe (reforço de uso).
Consultas andam até `max_saltos` pelo grafo, ordenadas por peso, e incrementam
`acessos` dos nós ativados. Falhas nunca propagam: o Cerebro segue sem grafo.

Higiene (Fase 3): o peso decai suavemente com o tempo (meia-vida `MEIA_VIDA_DIAS`), tem teto
(`PESO_MAX`), o grafo tem teto de nós (`MAX_NOS`, podado pelos de menor valor) e nós genéricos/ruído
("teste", "coisa", "algo"...) nunca entram nem aparecem no contexto.
"""
from __future__ import annotations

import os
import re
import sqlite3
import time
import unicodedata


def _db_path() -> str:
    """Banco único do projeto: o mesmo `core.memory.DB_PATH` (lido na hora, então testes isolam um só ponto)."""
    import core.memory as _mem

    return _mem.DB_PATH


NO_USUARIO = "Gabriel"
_MAX_NOME = 60
MEIA_VIDA_DIAS = 60.0   # a cada 60 dias sem reforço o peso cai pela metade
PESO_MAX = 50.0         # teto: evita que um fato antigo domine para sempre
PESO_PISO = 0.25        # abaixo disso a aresta "esqueceu" e é podada
MAX_NOS = 400           # teto de nós; acima disso poda os de menor valor
_inicializados: set[str] = set()


def _conectar() -> sqlite3.Connection:
    caminho = _db_path()
    conn = sqlite3.connect(caminho, timeout=5.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    if caminho not in _inicializados:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS grafo_nos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL COLLATE NOCASE,
                tipo TEXT NOT NULL DEFAULT 'entidade',
                acessos INTEGER NOT NULL DEFAULT 0,
                atualizado_em REAL NOT NULL DEFAULT 0
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_grafo_nos_nome ON grafo_nos(nome);
            CREATE TABLE IF NOT EXISTS grafo_arestas (
                origem_id INTEGER NOT NULL,
                relacao TEXT NOT NULL,
                destino_id INTEGER NOT NULL,
                peso REAL NOT NULL DEFAULT 1,
                atualizado_em REAL NOT NULL DEFAULT 0,
                PRIMARY KEY (origem_id, relacao, destino_id)
            );
            CREATE INDEX IF NOT EXISTS idx_grafo_arestas_origem ON grafo_arestas(origem_id);
            CREATE INDEX IF NOT EXISTS idx_grafo_arestas_destino ON grafo_arestas(destino_id);
            """
        )
        conn.commit()
        _inicializados.add(caminho)
    return conn


def _limpar_nome(valor: str) -> str:
    v = re.sub(r"\s+", " ", str(valor or "")).strip(" \t\r\n.,;:!?\"'()[]")
    return v[:_MAX_NOME]


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s).lower()) if not unicodedata.combining(c))


_RUIDO = frozenset(
    {
        "teste", "testes", "testando", "coisa", "coisas", "algo", "alguma", "algum", "alguem", "nada", "tudo",
        "isso", "isto", "aquilo", "esse", "essa", "este", "esta", "aquele", "aquela", "ele", "ela", "eles", "elas",
        "aqui", "ali", "la", "ai", "qualquer", "bagulho", "negocio", "treco", "lance", "troço", "troco", "lixo",
        "xxx", "aaa", "asdf", "blabla", "ok", "sim", "nao", "talvez", "outro", "outra", "mesmo", "mesma",
    }
)
_ARTIGOS = frozenset({"o", "a", "os", "as", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das", "e", "que"})


def eh_ruido(nome) -> bool:
    """True para nós genéricos que só poluem o grafo ("teste", "uma coisa", "algo", "123")."""
    base = _sem_acento(nome)
    tokens = re.findall(r"[a-z0-9]+", base)
    if len(base.strip()) < 2 or not tokens:
        return True
    if all(t.isdigit() for t in tokens):
        return True
    return all(t in _RUIDO or t in _ARTIGOS for t in tokens)


def _peso_efetivo(peso, atualizado_em, agora) -> float:
    """Peso com decaimento exponencial suave pela idade da última atualização (<1 min: sem decaimento)."""
    idade_s = max(0.0, float(agora) - float(atualizado_em or 0.0))
    if idade_s < 60.0:
        return float(peso)
    return float(peso) * 0.5 ** (idade_s / (MEIA_VIDA_DIAS * 86400.0))


def _upsert_no(conn: sqlite3.Connection, nome: str, tipo: str, agora: float) -> int:
    row = conn.execute("SELECT id FROM grafo_nos WHERE nome = ?", (nome,)).fetchone()
    if row:
        conn.execute("UPDATE grafo_nos SET atualizado_em = ? WHERE id = ?", (agora, row[0]))
        return int(row[0])
    cur = conn.execute(
        "INSERT INTO grafo_nos (nome, tipo, acessos, atualizado_em) VALUES (?, ?, 0, ?)", (nome, tipo, agora)
    )
    return int(cur.lastrowid or 0)


def registrar_relacao(origem, relacao, destino, tipo_origem="entidade", tipo_destino="entidade") -> dict:
    """Cria/atualiza os nós e soma +1 no peso da aresta (reforço). Retorna {ok, peso}."""
    o, r, d = _limpar_nome(origem), _limpar_nome(relacao).lower().replace(" ", "_"), _limpar_nome(destino)
    if not (o and r and d) or o.lower() == d.lower():
        return {"ok": False, "peso": 0}
    if (o != NO_USUARIO and eh_ruido(o)) or (d != NO_USUARIO and eh_ruido(d)):
        return {"ok": False, "peso": 0}
    agora = time.time()
    try:
        conn = _conectar()
        try:
            oid = _upsert_no(conn, o, tipo_origem, agora)
            did = _upsert_no(conn, d, tipo_destino, agora)
            ant = conn.execute(
                "SELECT peso, atualizado_em FROM grafo_arestas WHERE origem_id=? AND relacao=? AND destino_id=?",
                (oid, r, did),
            ).fetchone()
            # Reforço sobre o peso já decaído, com teto: +1 por reaparição, nunca cresce sem limite.
            peso = 1 if not ant else round(min(PESO_MAX, _peso_efetivo(ant[0], ant[1], agora) + 1.0), 3)
            conn.execute(
                """INSERT INTO grafo_arestas (origem_id, relacao, destino_id, peso, atualizado_em)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(origem_id, relacao, destino_id)
                   DO UPDATE SET peso = excluded.peso, atualizado_em = excluded.atualizado_em""",
                (oid, r, did, peso, agora),
            )
            if conn.execute("SELECT COUNT(*) FROM grafo_nos").fetchone()[0] > MAX_NOS:
                _podar(conn, agora, MAX_NOS)
            conn.commit()
            return {"ok": True, "peso": peso}
        finally:
            conn.close()
    except Exception:
        return {"ok": False, "peso": 0}


def _podar(conn: sqlite3.Connection, agora: float, max_nos: int) -> int:
    """Remove ruído, arestas esquecidas, órfãos e, se ainda passar do teto, os nós de menor valor (nunca o usuário)."""
    removidos = 0
    nos = {r[0]: (r[1], r[2] or 0) for r in conn.execute("SELECT id, nome, acessos FROM grafo_nos")}
    protegido = {i for i, (n, _a) in nos.items() if n.lower() == NO_USUARIO.lower()}
    apagar = {i for i, (n, _a) in nos.items() if i not in protegido and eh_ruido(n)}
    arestas = conn.execute("SELECT origem_id, relacao, destino_id, peso, atualizado_em FROM grafo_arestas").fetchall()
    esquecidas = [(o, r, d) for o, r, d, p, t in arestas if _peso_efetivo(p, t, agora) < PESO_PISO]
    conn.executemany("DELETE FROM grafo_arestas WHERE origem_id=? AND relacao=? AND destino_id=?", esquecidas)
    set_esq = set(esquecidas)
    vivas = [a for a in arestas if (a[0], a[1], a[2]) not in set_esq]
    com_aresta = {a[0] for a in vivas} | {a[2] for a in vivas}
    apagar |= {i for i in nos if i not in protegido and i not in com_aresta}
    restantes = [i for i in nos if i not in apagar]
    if len(restantes) > max_nos:
        valor = {i: nos[i][1] * 0.1 for i in restantes}
        for o, _r, d, p, t in vivas:
            ef = _peso_efetivo(p, t, agora)
            for i in (o, d):
                valor[i] = max(valor.get(i, 0.0), ef) + nos.get(i, ("", 0))[1] * 0.1
        candidatos = sorted((i for i in restantes if i not in protegido), key=lambda i: valor.get(i, 0.0))
        alvo = max(1, int(max_nos * 0.9))  # histerese: poda até 90% para não podar a cada gravação
        apagar |= set(candidatos[: max(0, len(restantes) - alvo)])
    for i in apagar:
        conn.execute("DELETE FROM grafo_arestas WHERE origem_id=? OR destino_id=?", (i, i))
        conn.execute("DELETE FROM grafo_nos WHERE id=?", (i,))
        removidos += 1
    return removidos


def podar_grafo(max_nos=None) -> int:
    """Poda manual/periódica (ruído, esquecidos, excesso). Retorna quantos nós saíram; nunca propaga erro."""
    try:
        conn = _conectar()
        try:
            n = _podar(conn, time.time(), int(max_nos or MAX_NOS))
            conn.commit()
            return n
        finally:
            conn.close()
    except Exception:
        return 0


# (regex sobre texto sem acento/minúsculo, relação, tipo do destino). Valor para no primeiro conector.
_FIM = r"([a-z0-9][a-z0-9 _\-\.\+#/]{1,58}?)(?=\s+(?:e|mas|porque|pois|que|quando|desde)\s|[,;.!?\n]|$)"
_PADROES = [
    (r"\bmeu nome e " + _FIM, "se_chama", "pessoa"),
    (r"\b(?:eu )?(?:gosto|adoro|curto|amo) (?:muito )?(?:de |do |da |dos |das )?" + _FIM, "gosta_de", "preferencia"),
    (r"\b(?:eu )?prefiro " + _FIM, "prefere", "preferencia"),
    (r"\b(?:eu )?(?:odeio |nao gosto (?:de |do |da ))" + _FIM, "nao_gosta_de", "preferencia"),
    (r"\b(?:eu )?(?:moro|vivo) (?:em|na|no) " + _FIM, "mora_em", "lugar"),
    (r"\b(?:eu )?trabalho (?:com|na|no|em|para a|para o) " + _FIM, "trabalha_com", "trabalho"),
    (r"\b(?:eu )?estudo " + _FIM, "estuda", "assunto"),
    (r"\b(?:estou|to) (?:fazendo|criando|desenvolvendo|construindo) (?:o |a |um |uma )?" + _FIM, "desenvolve", "projeto"),
    (r"\bmeu projeto (?:se chama|e|chama-se) " + _FIM, "desenvolve", "projeto"),
    (r"\bminha (?:cor|comida|musica|banda|linguagem|stack) (?:favorita )?e " + _FIM, "favorito", "preferencia"),
]
_RE_POSSE = re.compile(r"\b(?:meu|minha) ([a-z]{3,20}(?: [a-z]{3,20})?) (?:se chama|e) " + _FIM)


def extrair_e_salvar_texto(texto) -> int:
    """Heurísticas leves PT-BR (sem LLM). Retorna quantas relações foram registradas."""
    bruto = str(texto or "")
    if not bruto.strip() or len(bruto) > 600:
        return 0
    try:
        from core.memory import contem_segredo_sensivel

        if contem_segredo_sensivel(bruto):
            return 0
    except Exception:
        pass
    t = _sem_acento(bruto)
    achados: set[tuple[str, str, str]] = set()
    for padrao, rel, tipo in _PADROES:
        for m in re.finditer(padrao, t):
            valor = _limpar_nome(m.group(m.lastindex or 1))
            if len(valor) >= 2 and valor not in ("muito", "um pouco") and not eh_ruido(valor):
                achados.add((rel, valor, tipo))
    for m in _RE_POSSE.finditer(t):
        coisa = _limpar_nome(m.group(1)).replace(" ", "_")
        valor = _limpar_nome(m.group(2))
        if coisa and valor and coisa not in ("nome", "projeto"):
            achados.add((f"tem_{coisa}", valor, "entidade"))
    n = 0
    for rel, valor, tipo in achados:
        if registrar_relacao(NO_USUARIO, rel, valor, "pessoa", tipo)["ok"]:
            n += 1
    return n


_STOP = {
    "para", "como", "qual", "quais", "quem", "onde", "quando", "porque", "pelo", "pela", "uma", "uns", "umas",
    "com", "sem", "que", "isso", "esse", "essa", "aquele", "meu", "minha", "voce", "tenho", "fazer", "sobre",
    "mais", "muito", "pode", "poderia", "favor", "abrir", "fechar", "jarvis", "gabriel", "estou", "esta",
}


def consultar_contexto_grafo(consulta, max_saltos=2, limite=8):
    """Retorna (resumo_curto_<=400_chars, lista_nos_ativados). Banco vazio/sem acerto -> ("", [])."""
    q = _sem_acento(consulta or "")
    tokens = {w for w in re.findall(r"[a-z0-9#+]{3,}", q) if w not in _STOP}
    if not tokens:
        return "", []
    try:
        conn = _conectar()
    except Exception:
        return "", []
    try:
        agora_q = time.time()
        nos = {
            r[0]: (r[1], r[2])
            for r in conn.execute("SELECT id, nome, tipo FROM grafo_nos")
            if r[1].lower() == NO_USUARIO.lower() or not eh_ruido(r[1])
        }
        if not nos:
            return "", []
        sementes = set()
        for nid, (nome, _tipo) in nos.items():
            n = _sem_acento(nome)
            if (len(n) >= 3 and n in q) or any(len(tk) >= 4 and (tk in n or n in tk) for tk in tokens if len(n) >= 3):
                sementes.add(nid)
        if not sementes:
            return "", []
        salto_de = {nid: 0 for nid in sementes}
        score = {nid: 0.0 for nid in sementes}
        arestas_usadas = []
        fronteira = set(sementes)
        for salto in range(1, max(1, int(max_saltos)) + 1):
            if not fronteira:
                break
            marcas = ",".join("?" * len(fronteira))
            ids = list(fronteira)
            linhas = conn.execute(
                f"""SELECT origem_id, relacao, destino_id, peso, atualizado_em FROM grafo_arestas
                    WHERE origem_id IN ({marcas}) OR destino_id IN ({marcas})
                    ORDER BY peso DESC LIMIT 40""",
                ids + ids,
            ).fetchall()
            linhas = sorted(
                ((o, rel, d, _peso_efetivo(p, t, agora_q)) for o, rel, d, p, t in linhas), key=lambda x: -x[3]
            )
            nova = set()
            for o, rel, d, peso in linhas:
                outro = d if o in fronteira else o
                if o in nos and d in nos:
                    arestas_usadas.append((salto, o, rel, d, peso))
                if outro not in salto_de and outro in nos:
                    salto_de[outro] = salto
                    nova.add(outro)
                if outro in nos:
                    score[outro] = max(score.get(outro, 0.0), peso / salto)
            fronteira = nova
        ordenados = sorted(salto_de, key=lambda i: (salto_de[i] != 0, -score.get(i, 0.0), salto_de[i]))
        ativados = ordenados[: max(1, int(limite))]
        agora = time.time()
        conn.executemany(
            "UPDATE grafo_nos SET acessos = acessos + 1, atualizado_em = ? WHERE id = ?",
            [(agora, i) for i in ativados],
        )
        conn.commit()
        permitido = set(ativados)
        trechos, vistos = [], set()
        for _s, o, rel, d, peso in sorted(arestas_usadas, key=lambda a: (-a[4], a[0])):
            if (o in permitido or d in permitido) and (o, rel, d) not in vistos:
                vistos.add((o, rel, d))
                trechos.append(f"{nos[o][0]} {rel.replace('_', ' ')} {nos[d][0]}")
        resumo = ""
        for tr in trechos:
            cand = (resumo + "; " if resumo else "") + tr
            if len(cand) > 400:
                break
            resumo = cand
        lista = [
            {"nome": nos[i][0], "tipo": nos[i][1], "salto": salto_de[i], "peso": round(score.get(i, 0.0), 2)}
            for i in ativados
        ]
        return resumo, lista
    except Exception:
        return "", []
    finally:
        conn.close()

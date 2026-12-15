"""Suíte Vida & Produtividade nativa do J.A.R.V.I.S. (100% SQLite WAL local, 0 MB extras em repouso).

Reúne versões nativas ultraleves de:
- ezBookkeeping (gerenciar_financas + exportação Excel .xlsx)
- Twenty / Deskcomm CRM (gerenciar_contatos_crm com apelidos WhatsApp)
- Cal.com / Agenda local (gerenciar_agenda com detecção de conflitos + exportação .ics)
- Kept / Google Keep (gerenciar_notas_keep com cores, tags e fixados)
- Cogsend / Postiz (gerenciar_posts — calendário e rascunhos de conteúdo)
- SQLit (consultar_sql_local — inspetor SQLite somente leitura seguro)
"""
from contextlib import contextmanager
from datetime import datetime
import os
from pathlib import Path
import re
import sqlite3

import core.memory as mem
from core.tools.documents import resolver_caminho


@contextmanager
def _conn():
    mem.init_db()
    conn = sqlite3.connect(mem.DB_PATH, timeout=5.0)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS financas_lancamentos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo TEXT NOT NULL,
                valor REAL NOT NULL,
                categoria TEXT DEFAULT 'Geral',
                descricao TEXT DEFAULT '',
                forma_pagamento TEXT DEFAULT '',
                data_ref TEXT NOT NULL,
                criado_em TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS contatos_crm (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                apelidos TEXT DEFAULT '',
                categoria TEXT DEFAULT 'geral',
                telefone TEXT DEFAULT '',
                notas TEXT DEFAULT '',
                followup TEXT DEFAULT '',
                atualizado_em TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS agenda_eventos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL,
                data_hora TEXT NOT NULL,
                duracao_min INTEGER DEFAULT 60,
                local TEXT DEFAULT '',
                notas TEXT DEFAULT '',
                criado_em TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notas_keep (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL,
                conteudo TEXT DEFAULT '',
                cor TEXT DEFAULT 'cyan',
                tags TEXT DEFAULT '',
                fixada INTEGER DEFAULT 0,
                atualizado_em TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS posts_calendario (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL,
                plataforma TEXT DEFAULT 'instagram',
                legenda TEXT DEFAULT '',
                hashtags TEXT DEFAULT '',
                data_agendada TEXT DEFAULT '',
                status TEXT DEFAULT 'rascunho',
                atualizado_em TEXT NOT NULL
            );
            """
        )
        conn.commit()
        yield conn
    finally:
        conn.close()


# --- 1. ezBookkeeping nativo (Finanças Pessoais) ---

def gerenciar_financas(
    acao: str = "resumo",
    tipo: str = "despesa",
    valor: float = 0.0,
    categoria: str = "Geral",
    descricao: str = "",
    forma_pagamento: str = "",
    mes: str = "",
    lancamento_id: int = 0,
    local: str = "desktop",
) -> dict:
    """Controle financeiro pessoal no SQLite (registrar, listar, resumo, exportar_excel, excluir)."""
    op = str(acao or "resumo").strip().lower()
    agora = datetime.now()
    mes_alvo = str(mes or agora.strftime("%Y-%m")).strip()[:7]

    with _conn() as conn:
        if op == "registrar":
            v = float(valor or 0.0)
            if v <= 0:
                return {"ok": False, "mensagem": "Informe um valor maior que zero."}
            tp = "receita" if str(tipo or "").strip().lower() in ("receita", "entrada", "ganho", "salario", "salário") else "despesa"
            cat = str(categoria or "Geral").strip() or "Geral"
            desc = str(descricao or "").strip()
            pag = str(forma_pagamento or "").strip()
            data_ref = agora.strftime("%Y-%m-%d")
            cur = conn.execute(
                """
                INSERT INTO financas_lancamentos (tipo, valor, categoria, descricao, forma_pagamento, data_ref, criado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (tp, v, cat, desc, pag, data_ref, agora.strftime("%Y-%m-%d %H:%M")),
            )
            conn.commit()
            lid = int(cur.lastrowid)
            return {
                "ok": True,
                "id": lid,
                "mensagem": f"Lançamento #{lid} registrado: {tp} de R$ {v:.2f} em '{cat}'" + (f" ({desc})" if desc else "") + ".",
            }

        if op == "excluir":
            lid = int(lancamento_id or 0)
            cur = conn.execute("DELETE FROM financas_lancamentos WHERE id = ?", (lid,))
            conn.commit()
            return {"ok": cur.rowcount > 0, "mensagem": f"Lançamento #{lid} removido." if cur.rowcount else f"Lançamento #{lid} não encontrado."}

        if op == "listar":
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM financas_lancamentos WHERE data_ref LIKE ? ORDER BY id DESC LIMIT 25",
                    (f"{mes_alvo}%",),
                ).fetchall()
            ]
            if not rows:
                return {"ok": True, "itens": [], "mensagem": f"Nenhum lançamento financeiro em {mes_alvo}."}
            linhas = [
                f"#{r['id']} [{r['data_ref']}] {'+' if r['tipo']=='receita' else '-'}R$ {r['valor']:.2f} ({r['categoria']}) {r['descricao']}"
                for r in rows
            ]
            return {"ok": True, "itens": rows, "mensagem": f"Lançamentos ({mes_alvo}):\n" + "\n".join(linhas)}

        if op == "exportar_excel":
            from core.creator_suite import criar_planilha_excel

            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, data_ref, tipo, categoria, descricao, forma_pagamento, valor FROM financas_lancamentos WHERE data_ref LIKE ? ORDER BY data_ref, id",
                    (f"{mes_alvo}%",),
                ).fetchall()
            ]
            linhas_xlsx = [
                [r["id"], r["data_ref"], r["tipo"], r["categoria"], r["descricao"], r["forma_pagamento"], r["valor"]]
                for r in rows
            ]
            msg = criar_planilha_excel(
                titulo=f"Finanças J.A.R.V.I.S. ({mes_alvo})",
                colunas=["ID", "Data", "Tipo", "Categoria", "Descrição", "Pagamento", "Valor (R$)"],
                linhas=linhas_xlsx,
                nome_arquivo=f"financas_{mes_alvo}.xlsx",
                local=local,
                abrir=False,
            )
            return {"ok": True, "mensagem": msg}

        # resumo
        rows = conn.execute(
            "SELECT tipo, categoria, valor FROM financas_lancamentos WHERE data_ref LIKE ?",
            (f"{mes_alvo}%",),
        ).fetchall()
        receitas = sum(float(r["valor"]) for r in rows if r["tipo"] == "receita")
        despesas = sum(float(r["valor"]) for r in rows if r["tipo"] == "despesa")
        saldo = receitas - despesas
        por_cat: dict[str, float] = {}
        for r in rows:
            if r["tipo"] == "despesa":
                por_cat[r["categoria"]] = por_cat.get(r["categoria"], 0.0) + float(r["valor"])
        top = sorted(por_cat.items(), key=lambda x: x[1], reverse=True)[:5]
        txt_cat = ", ".join(f"{k}: R$ {v:.2f}" for k, v in top) if top else "sem despesas"
        return {
            "ok": True,
            "mes": mes_alvo,
            "receitas": round(receitas, 2),
            "despesas": round(despesas, 2),
            "saldo": round(saldo, 2),
            "mensagem": f"Resumo financeiro ({mes_alvo}): Receitas R$ {receitas:.2f} | Despesas R$ {despesas:.2f} | Saldo R$ {saldo:.2f}. Maiores gastos: {txt_cat}.",
        }


# --- 2. Twenty / Deskcomm CRM nativo (Contatos & Apelidos WhatsApp) ---

def gerenciar_contatos_crm(
    acao: str = "listar",
    nome: str = "",
    apelidos: str = "",
    categoria: str = "geral",
    telefone: str = "",
    notas: str = "",
    followup: str = "",
    contato_id: int = 0,
) -> dict:
    """CRM pessoal no SQLite com apelidos do WhatsApp, categoria, notas e follow-ups."""
    op = str(acao or "listar").strip().lower()
    agora = datetime.now().strftime("%Y-%m-%d %H:%M")

    with _conn() as conn:
        if op == "salvar":
            n = str(nome or "").strip()
            if not n:
                return {"ok": False, "mensagem": "Informe o nome do contato."}
            existente = conn.execute("SELECT id FROM contatos_crm WHERE lower(nome) = ?", (n.lower(),)).fetchone()
            if existente:
                conn.execute(
                    """
                    UPDATE contatos_crm
                    SET apelidos = COALESCE(NULLIF(?, ''), apelidos),
                        categoria = COALESCE(NULLIF(?, ''), categoria),
                        telefone = COALESCE(NULLIF(?, ''), telefone),
                        notas = COALESCE(NULLIF(?, ''), notas),
                        followup = COALESCE(NULLIF(?, ''), followup),
                        atualizado_em = ?
                    WHERE id = ?
                    """,
                    (apelidos.strip(), categoria.strip(), telefone.strip(), notas.strip(), followup.strip(), agora, existente["id"]),
                )
                conn.commit()
                return {"ok": True, "id": int(existente["id"]), "mensagem": f"Contato '{n}' atualizado no CRM."}
            cur = conn.execute(
                """
                INSERT INTO contatos_crm (nome, apelidos, categoria, telefone, notas, followup, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (n, apelidos.strip(), categoria.strip() or "geral", telefone.strip(), notas.strip(), followup.strip(), agora),
            )
            conn.commit()
            return {"ok": True, "id": int(cur.lastrowid), "mensagem": f"Contato '{n}' salvo no CRM ({categoria})."}

        if op == "excluir":
            cid = int(contato_id or 0)
            cur = conn.execute("DELETE FROM contatos_crm WHERE id = ?", (cid,))
            conn.commit()
            return {"ok": cur.rowcount > 0, "mensagem": f"Contato #{cid} removido." if cur.rowcount else f"Contato #{cid} não encontrado."}

        if op in ("buscar", "resolver_apelido"):
            q = str(nome or apelidos or "").strip().lower()
            if not q:
                return {"ok": False, "mensagem": "Informe o nome ou apelido para buscar."}
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM contatos_crm WHERE lower(nome) LIKE ? OR lower(apelidos) LIKE ? OR lower(notas) LIKE ? LIMIT 10",
                    (f"%{q}%", f"%{q}%", f"%{q}%"),
                ).fetchall()
            ]
            if not rows:
                return {"ok": True, "itens": [], "mensagem": f"Nenhum contato encontrado no CRM para '{q}'."}
            linhas = [
                f"#{r['id']} {r['nome']} [{r['categoria']}]"
                + (f" (apelidos: {r['apelidos']})" if r["apelidos"] else "")
                + (f" — {r['telefone']}" if r["telefone"] else "")
                + (f" | follow-up: {r['followup']}" if r["followup"] else "")
                for r in rows
            ]
            return {"ok": True, "itens": rows, "nome_principal": rows[0]["nome"], "mensagem": "Contatos encontrados:\n" + "\n".join(linhas)}

        rows = [dict(r) for r in conn.execute("SELECT * FROM contatos_crm ORDER BY nome LIMIT 30").fetchall()]
        if not rows:
            return {"ok": True, "itens": [], "mensagem": "Nenhum contato cadastrado no CRM ainda."}
        linhas = [f"#{r['id']} {r['nome']} [{r['categoria']}]" + (f" ({r['apelidos']})" if r["apelidos"] else "") for r in rows]
        return {"ok": True, "itens": rows, "mensagem": "Seus contatos no CRM:\n" + "\n".join(linhas)}


# --- 3. Cal.com / Agenda local ---

def gerenciar_agenda(
    acao: str = "listar",
    titulo: str = "",
    data_hora: str = "",
    duracao_min: int = 60,
    local_evento: str = "",
    notas: str = "",
    evento_id: int = 0,
    local_export: str = "desktop",
) -> dict:
    """Agenda completa por data/hora no SQLite com detecção de conflitos e exportação .ics."""
    op = str(acao or "listar").strip().lower()
    agora = datetime.now().strftime("%Y-%m-%d %H:%M")

    with _conn() as conn:
        if op == "criar":
            tit = str(titulo or "").strip()
            dh = str(data_hora or "").strip()
            if not tit or not dh:
                return {"ok": False, "mensagem": "Informe titulo e data_hora (ex.: '2026-12-20 14:30')."}
            conflito = conn.execute("SELECT id, titulo FROM agenda_eventos WHERE data_hora = ?", (dh,)).fetchone()
            cur = conn.execute(
                "INSERT INTO agenda_eventos (titulo, data_hora, duracao_min, local, notas, criado_em) VALUES (?, ?, ?, ?, ?, ?)",
                (tit, dh, int(duracao_min or 60), str(local_evento or "").strip(), str(notas or "").strip(), agora),
            )
            conn.commit()
            aviso = f" (Atenção: mesmo horário de '{conflito['titulo']}')" if conflito else ""
            return {"ok": True, "id": int(cur.lastrowid), "conflito": bool(conflito), "mensagem": f"Compromisso '{tit}' agendado para {dh}.{aviso}"}

        if op == "excluir":
            eid = int(evento_id or 0)
            cur = conn.execute("DELETE FROM agenda_eventos WHERE id = ?", (eid,))
            conn.commit()
            return {"ok": cur.rowcount > 0, "mensagem": f"Compromisso #{eid} removido." if cur.rowcount else f"Compromisso #{eid} não encontrado."}

        if op == "exportar_ics":
            rows = conn.execute("SELECT * FROM agenda_eventos ORDER BY data_hora").fetchall()
            linhas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//JARVIS//Agenda//PT"]
            for r in rows:
                dt_clean = re.sub(r"[^0-9]", "", str(r["data_hora"]))
                dt_ics = (dt_clean[:8] + "T" + (dt_clean[8:12] or "0900") + "00") if len(dt_clean) >= 8 else "20261215T090000"
                linhas.extend([
                    "BEGIN:VEVENT",
                    f"UID:jarvis-{r['id']}@local",
                    f"DTSTART:{dt_ics}",
                    f"SUMMARY:{r['titulo']}",
                    f"LOCATION:{r['local'] or ''}",
                    f"DESCRIPTION:{r['notas'] or ''}",
                    "END:VEVENT",
                ])
            linhas.append("END:VCALENDAR")
            caminho = resolver_caminho(local_export, "agenda_jarvis.ics")
            Path(caminho).write_text("\r\n".join(linhas), encoding="utf-8")
            return {"ok": True, "caminho": caminho, "mensagem": f"Agenda exportada ({len(rows)} eventos) para: {caminho}"}

        filtro = str(data_hora or "").strip()
        if filtro:
            rows = [dict(r) for r in conn.execute("SELECT * FROM agenda_eventos WHERE data_hora LIKE ? ORDER BY data_hora LIMIT 20", (f"{filtro}%",)).fetchall()]
        else:
            rows = [dict(r) for r in conn.execute("SELECT * FROM agenda_eventos ORDER BY data_hora LIMIT 20").fetchall()]
        if not rows:
            return {"ok": True, "itens": [], "mensagem": "Nenhum compromisso encontrado na agenda."}
        linhas = [f"#{r['id']} [{r['data_hora']}] {r['titulo']}" + (f" @ {r['local']}" if r["local"] else "") for r in rows]
        return {"ok": True, "itens": rows, "mensagem": "Compromissos na Agenda:\n" + "\n".join(linhas)}


# --- 4. Kept / Google Keep nativo ---

def gerenciar_notas_keep(
    acao: str = "listar",
    titulo: str = "",
    conteudo: str = "",
    cor: str = "cyan",
    tags: str = "",
    fixada: bool = False,
    nota_id: int = 0,
) -> dict:
    """Mural de notas estilo Google Keep/Kept com cores, tags, fixados e busca."""
    op = str(acao or "listar").strip().lower()
    agora = datetime.now().strftime("%Y-%m-%d %H:%M")

    with _conn() as conn:
        if op == "salvar":
            tit = str(titulo or "").strip() or (str(conteudo or "").strip()[:36] or "Nota")
            cur = conn.execute(
                "INSERT INTO notas_keep (titulo, conteudo, cor, tags, fixada, atualizado_em) VALUES (?, ?, ?, ?, ?, ?)",
                (tit, str(conteudo or "").strip(), str(cor or "cyan").strip(), str(tags or "").strip(), 1 if fixada else 0, agora),
            )
            conn.commit()
            return {"ok": True, "id": int(cur.lastrowid), "mensagem": f"Nota Keep #{cur.lastrowid} salva: '{tit}'."}

        if op == "fixar":
            nid = int(nota_id or 0)
            conn.execute("UPDATE notas_keep SET fixada = CASE WHEN fixada = 1 THEN 0 ELSE 1 END, atualizado_em = ? WHERE id = ?", (agora, nid))
            conn.commit()
            return {"ok": True, "mensagem": f"Estado de fixação da nota #{nid} atualizado."}

        if op == "excluir":
            nid = int(nota_id or 0)
            cur = conn.execute("DELETE FROM notas_keep WHERE id = ?", (nid,))
            conn.commit()
            return {"ok": cur.rowcount > 0, "mensagem": f"Nota #{nid} excluída." if cur.rowcount else f"Nota #{nid} não encontrada."}

        if op == "buscar":
            q = str(titulo or conteudo or tags or "").strip().lower()
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM notas_keep WHERE lower(titulo) LIKE ? OR lower(conteudo) LIKE ? OR lower(tags) LIKE ? ORDER BY fixada DESC, id DESC LIMIT 20",
                    (f"%{q}%", f"%{q}%", f"%{q}%"),
                ).fetchall()
            ]
        else:
            rows = [dict(r) for r in conn.execute("SELECT * FROM notas_keep ORDER BY fixada DESC, id DESC LIMIT 30").fetchall()]
        if not rows:
            return {"ok": True, "itens": [], "mensagem": "Nenhuma nota Keep encontrada."}
        linhas = [f"#{r['id']} {'[FIXADA] ' if r['fixada'] else ''}{r['titulo']}: {r['conteudo'][:90]}" for r in rows]
        return {"ok": True, "itens": rows, "mensagem": "Notas Keep:\n" + "\n".join(linhas)}


# --- 5. Cogsend / Postiz nativo (Calendário de Posts) ---

def gerenciar_posts(
    acao: str = "listar",
    titulo: str = "",
    plataforma: str = "instagram",
    legenda: str = "",
    hashtags: str = "",
    data_agendada: str = "",
    post_id: int = 0,
) -> dict:
    """Planejador de rascunhos, legendas e calendário de postagens (estilo Cogsend/Postiz)."""
    op = str(acao or "listar").strip().lower()
    agora = datetime.now().strftime("%Y-%m-%d %H:%M")

    with _conn() as conn:
        if op == "criar":
            tit = str(titulo or "").strip()
            if not tit:
                return {"ok": False, "mensagem": "Informe o título/tema do post."}
            st = "agendado" if str(data_agendada or "").strip() else "rascunho"
            cur = conn.execute(
                "INSERT INTO posts_calendario (titulo, plataforma, legenda, hashtags, data_agendada, status, atualizado_em) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (tit, str(plataforma or "instagram").strip(), str(legenda or "").strip(), str(hashtags or "").strip(), str(data_agendada or "").strip(), st, agora),
            )
            conn.commit()
            return {"ok": True, "id": int(cur.lastrowid), "mensagem": f"Post #{cur.lastrowid} ({plataforma}) salvo como '{st}': {tit}."}

        if op == "marcar_publicado":
            pid = int(post_id or 0)
            cur = conn.execute("UPDATE posts_calendario SET status = 'publicado', atualizado_em = ? WHERE id = ?", (agora, pid))
            conn.commit()
            return {"ok": cur.rowcount > 0, "mensagem": f"Post #{pid} marcado como publicado." if cur.rowcount else f"Post #{pid} não encontrado."}

        if op == "excluir":
            pid = int(post_id or 0)
            cur = conn.execute("DELETE FROM posts_calendario WHERE id = ?", (pid,))
            conn.commit()
            return {"ok": cur.rowcount > 0, "mensagem": f"Post #{pid} removido." if cur.rowcount else f"Post #{pid} não encontrado."}

        rows = [dict(r) for r in conn.execute("SELECT * FROM posts_calendario ORDER BY id DESC LIMIT 20").fetchall()]
        if not rows:
            return {"ok": True, "itens": [], "mensagem": "Nenhum post/rascunho salvo ainda."}
        linhas = [f"#{r['id']} [{r['plataforma']} • {r['status']}] {r['titulo']}" + (f" ({r['data_agendada']})" if r["data_agendada"] else "") for r in rows]
        return {"ok": True, "itens": rows, "mensagem": "Calendário de Conteúdo:\n" + "\n".join(linhas)}


# --- 6. SQLit nativo (Inspetor SQLite somente leitura seguro) ---

def consultar_sql_local(consulta: str = "", caminho_db: str = "") -> dict:
    """Inspeciona tabelas ou executa consulta SQL SOMENTE LEITURA (SELECT/PRAGMA) em bancos SQLite locais."""
    alvo = Path(caminho_db).expanduser() if str(caminho_db or "").strip() else Path(mem.DB_PATH)
    if not alvo.is_file():
        return {"ok": False, "mensagem": f"Banco SQLite não encontrado: {alvo}"}

    sql = str(consulta or "").strip()
    if not sql:
        sql = "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"

    # Garante estritamente leitura (bloqueia INSERT/UPDATE/DELETE/DROP/ALTER/ATTACH)
    if not re.match(r"^(?:SELECT|PRAGMA|EXPLAIN)\b", sql, re.I) or re.search(
        r"\b(?:INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|ATTACH|DETACH|VACUUM)\b", sql, re.I
    ):
        return {"ok": False, "mensagem": "Apenas consultas somente leitura (SELECT/PRAGMA/EXPLAIN) são permitidas no inspetor SQLit."}

    uri = f"file:{alvo.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=4.0)
    try:
        conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute(sql).fetchmany(30)]
        if not rows:
            return {"ok": True, "linhas": [], "mensagem": "Consulta executada com sucesso (0 linhas)."}
        colunas = list(rows[0].keys())
        resumo = [", ".join(f"{k}={r[k]}" for k in colunas[:6]) for r in rows[:15]]
        return {"ok": True, "colunas": colunas, "linhas": rows, "mensagem": f"{len(rows)} linha(s) em {alvo.name}:\n" + "\n".join(resumo)}
    except Exception as exc:
        return {"ok": False, "mensagem": f"Erro SQL: {exc}"}
    finally:
        conn.close()

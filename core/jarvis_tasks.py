"""Workspace nativo J.A.R.V.I.S. — Kanban de Tarefas/Projetos (estilo Plane/Linear) + Rotinas Multi-Ação (estilo Paperclip).

100% persistido no SQLite WAL existente (jarvis_memory.db), 0 MB extras de RAM e 100% funcional offline.
"""
from contextlib import contextmanager
from datetime import datetime
import json
import sqlite3

import core.memory as mem

STATUS_VALIDOS = ("a_fazer", "fazendo", "feito")
PRIORIDADES_VALIDAS = ("alta", "media", "baixa")

ROTINAS_PADRAO = {
    "bom_dia": {
        "descricao": "Briefing matinal: saúde do PC + tarefas abertas + lembretes.",
        "passos": [
            {"tool": "diagnosticar_sistema", "args": {}},
            {"tool": "gerenciar_tarefas", "args": {"acao": "resumo"}},
            {"tool": "agendar_lembrete", "args": {"acao": "listar"}},
        ],
    },
    "modo_foco": {
        "descricao": "Mostra tarefas prioritárias e prepara ambiente de foco.",
        "passos": [
            {"tool": "gerenciar_tarefas", "args": {"acao": "listar", "status": "a_fazer"}},
            {"tool": "status_pc", "args": {}},
        ],
    },
    "backup_total": {
        "descricao": "Sincroniza memória, mente e notas com o Google Drive.",
        "passos": [
            {"tool": "sincronizar_memoria_nuvem", "args": {"acao": "enviar"}},
        ],
    },
}


@contextmanager
def _conn():
    mem.init_db()
    conn = sqlite3.connect(mem.DB_PATH, timeout=5.0)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS projetos_tarefas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL,
                descricao TEXT DEFAULT '',
                projeto TEXT DEFAULT 'Geral',
                status TEXT DEFAULT 'a_fazer',
                prioridade TEXT DEFAULT 'media',
                prazo TEXT DEFAULT '',
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS rotinas_auto (
                nome TEXT PRIMARY KEY,
                descricao TEXT DEFAULT '',
                passos_json TEXT NOT NULL,
                atualizado_em TEXT NOT NULL
            )
            """
        )
        conn.commit()
        yield conn
    finally:
        conn.close()


def _norm_status(val: str) -> str:
    s = str(val or "a_fazer").strip().lower().replace(" ", "_")
    aliases = {
        "todo": "a_fazer",
        "pendente": "a_fazer",
        "aberta": "a_fazer",
        "aberto": "a_fazer",
        "doing": "fazendo",
        "em_andamento": "fazendo",
        "andamento": "fazendo",
        "progresso": "fazendo",
        "done": "feito",
        "concluida": "feito",
        "concluido": "feito",
        "finalizada": "feito",
    }
    s = aliases.get(s, s)
    return s if s in STATUS_VALIDOS else "a_fazer"


def _norm_prioridade(val: str) -> str:
    p = str(val or "media").strip().lower()
    aliases = {"média": "media", "urgente": "alta", "high": "alta", "low": "baixa", "normal": "media"}
    p = aliases.get(p, p)
    return p if p in PRIORIDADES_VALIDAS else "media"


def gerenciar_tarefas(
    acao: str = "listar",
    titulo: str = "",
    projeto: str = "Geral",
    status: str = "",
    prioridade: str = "media",
    prazo: str = "",
    descricao: str = "",
    tarefa_id: int = 0,
) -> dict:
    """Kanban local de tarefas e projetos (criar, listar, mover, concluir, excluir, resumo)."""
    op = str(acao or "listar").strip().lower()
    agora = datetime.now().strftime("%Y-%m-%d %H:%M")

    with _conn() as conn:
        if op == "criar":
            tit = str(titulo or "").strip()
            if not tit:
                return {"ok": False, "mensagem": "Informe o título da tarefa para criar."}
            proj = str(projeto or "Geral").strip() or "Geral"
            prio = _norm_prioridade(prioridade)
            st = _norm_status(status) if status else "a_fazer"
            cur = conn.execute(
                """
                INSERT INTO projetos_tarefas (titulo, descricao, projeto, status, prioridade, prazo, criado_em, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (tit, str(descricao or "").strip(), proj, st, prio, str(prazo or "").strip(), agora, agora),
            )
            conn.commit()
            tid = int(cur.lastrowid)
            return {
                "ok": True,
                "id": tid,
                "mensagem": f"Tarefa #{tid} criada em '{proj}' [{prio.upper()}]: {tit}",
            }

        if op in ("mover", "concluir", "atualizar"):
            tid = int(tarefa_id or 0)
            if tid <= 0 and titulo:
                row = conn.execute(
                    "SELECT id FROM projetos_tarefas WHERE lower(titulo) LIKE ? ORDER BY id DESC LIMIT 1",
                    (f"%{titulo.strip().lower()}%",),
                ).fetchone()
                tid = int(row["id"]) if row else 0
            if tid <= 0:
                return {"ok": False, "mensagem": "Informe o ID ou o título da tarefa."}
            novo_st = "feito" if op == "concluir" else _norm_status(status or "fazendo")
            cur = conn.execute(
                "UPDATE projetos_tarefas SET status = ?, atualizado_em = ? WHERE id = ?",
                (novo_st, agora, tid),
            )
            conn.commit()
            if cur.rowcount == 0:
                return {"ok": False, "mensagem": f"Tarefa #{tid} não encontrada."}
            rotulo = {"a_fazer": "A Fazer", "fazendo": "Em Andamento", "feito": "Concluída"}[novo_st]
            return {"ok": True, "id": tid, "status": novo_st, "mensagem": f"Tarefa #{tid} marcada como '{rotulo}'."}

        if op == "excluir":
            tid = int(tarefa_id or 0)
            if tid <= 0:
                return {"ok": False, "mensagem": "Informe o ID da tarefa para excluir."}
            cur = conn.execute("DELETE FROM projetos_tarefas WHERE id = ?", (tid,))
            conn.commit()
            if cur.rowcount == 0:
                return {"ok": False, "mensagem": f"Tarefa #{tid} não encontrada."}
            return {"ok": True, "mensagem": f"Tarefa #{tid} removida."}

        if op == "resumo":
            rows = conn.execute(
                "SELECT id, titulo, projeto, status, prioridade, prazo FROM projetos_tarefas ORDER BY "
                "CASE prioridade WHEN 'alta' THEN 0 WHEN 'media' THEN 1 ELSE 2 END, id DESC"
            ).fetchall()
            abertas = [dict(r) for r in rows if r["status"] != "feito"]
            feitas = sum(1 for r in rows if r["status"] == "feito")
            if not abertas:
                return {"ok": True, "abertas": 0, "feitas": feitas, "mensagem": f"Nenhuma tarefa pendente ({feitas} concluídas)."}
            linhas = [
                f"#{r['id']} [{r['prioridade'].upper()} • {r['status']}] ({r['projeto']}) {r['titulo']}"
                + (f" — prazo: {r['prazo']}" if r["prazo"] else "")
                for r in abertas[:10]
            ]
            return {
                "ok": True,
                "abertas": len(abertas),
                "feitas": feitas,
                "itens": abertas[:10],
                "mensagem": f"Você tem {len(abertas)} tarefa(s) ativa(s) e {feitas} concluída(s):\n" + "\n".join(linhas),
            }

        # listar
        sql = "SELECT id, titulo, descricao, projeto, status, prioridade, prazo FROM projetos_tarefas WHERE 1=1"
        params = []
        if projeto and projeto != "Geral":
            sql += " AND lower(projeto) = ?"
            params.append(projeto.strip().lower())
        if status:
            sql += " AND status = ?"
            params.append(_norm_status(status))
        sql += " ORDER BY CASE status WHEN 'fazendo' THEN 0 WHEN 'a_fazer' THEN 1 ELSE 2 END, CASE prioridade WHEN 'alta' THEN 0 WHEN 'media' THEN 1 ELSE 2 END, id DESC LIMIT 25"
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
        if not rows:
            return {"ok": True, "itens": [], "mensagem": "Nenhuma tarefa encontrada nesse filtro."}
        linhas = [
            f"#{r['id']} [{r['status']} | {r['prioridade']}] ({r['projeto']}) {r['titulo']}"
            + (f" — prazo {r['prazo']}" if r["prazo"] else "")
            for r in rows
        ]
        return {"ok": True, "itens": rows, "mensagem": "Tarefas no seu Workspace:\n" + "\n".join(linhas)}


def gerenciar_rotinas(acao: str = "listar", nome: str = "", descricao: str = "", passos=None) -> dict:
    """Cria, lista, remove ou executa rotinas/macros multi-ação do J.A.R.V.I.S. (estilo Paperclip/n8n leve)."""
    op = str(acao or "listar").strip().lower()
    chave = str(nome or "").strip().lower().replace(" ", "_")
    agora = datetime.now().strftime("%Y-%m-%d %H:%M")

    with _conn() as conn:
        if op == "listar":
            custom = {
                r["nome"]: {"descricao": r["descricao"], "passos": json.loads(r["passos_json"] or "[]"), "custom": True}
                for r in conn.execute("SELECT nome, descricao, passos_json FROM rotinas_auto ORDER BY nome").fetchall()
            }
            todas = {**{k: {**v, "custom": False} for k, v in ROTINAS_PADRAO.items()}, **custom}
            linhas = [f"- {k}: {v['descricao']} ({len(v['passos'])} passo(s))" for k, v in todas.items()]
            return {"ok": True, "rotinas": list(todas.keys()), "mensagem": "Rotinas disponíveis:\n" + "\n".join(linhas)}

        if op == "criar":
            if not chave:
                return {"ok": False, "mensagem": "Informe o nome da rotina."}
            lista_passos = passos if isinstance(passos, list) else []
            if isinstance(passos, str) and passos.strip():
                try:
                    lista_passos = json.loads(passos)
                except ValueError:
                    lista_passos = []
            if not lista_passos:
                return {"ok": False, "mensagem": "Informe pelo menos 1 passo [{'tool': '...', 'args': {...}}]."}
            conn.execute(
                "INSERT OR REPLACE INTO rotinas_auto (nome, descricao, passos_json, atualizado_em) VALUES (?, ?, ?, ?)",
                (chave, str(descricao or f"Rotina personalizada '{chave}'").strip(), json.dumps(lista_passos, ensure_ascii=False), agora),
            )
            conn.commit()
            return {"ok": True, "mensagem": f"Rotina '{chave}' salva com {len(lista_passos)} passo(s)."}

        if op == "excluir":
            cur = conn.execute("DELETE FROM rotinas_auto WHERE nome = ?", (chave,))
            conn.commit()
            if cur.rowcount == 0:
                return {"ok": False, "mensagem": f"Rotina personalizada '{chave}' não encontrada."}
            return {"ok": True, "mensagem": f"Rotina '{chave}' removida."}

        if op == "executar":
            row = conn.execute("SELECT descricao, passos_json FROM rotinas_auto WHERE nome = ?", (chave,)).fetchone()
            if row:
                meta = {"descricao": row["descricao"], "passos": json.loads(row["passos_json"] or "[]")}
            elif chave in ROTINAS_PADRAO:
                meta = ROTINAS_PADRAO[chave]
            else:
                return {"ok": False, "mensagem": f"Rotina '{chave}' não encontrada. Use listar para ver as disponíveis."}

            from core.tools import executar_ferramenta_estruturada

            saidas = []
            for p in meta["passos"][:6]:
                fn = str((p or {}).get("tool") or "").strip()
                ar = (p or {}).get("args") if isinstance((p or {}).get("args"), dict) else {}
                if not fn or fn == "gerenciar_rotinas":
                    continue
                res = executar_ferramenta_estruturada(fn, ar)
                saidas.append(f"[{fn}] {res.get('resumo', '')}")
            return {
                "ok": True,
                "passos_executados": len(saidas),
                "mensagem": f"Rotina '{chave}' concluída:\n" + "\n".join(saidas),
            }

    return {"ok": False, "mensagem": "Ação inválida. Use: listar, criar, executar ou excluir."}

import os
import sqlite3
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "jarvis_memory.db")

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memorias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                categoria TEXT NOT NULL,
                conteudo TEXT NOT NULL,
                criado_em TEXT NOT NULL
            )
        """)

def salvar_memoria(conteudo, categoria="geral"):
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO memorias (categoria, conteudo, criado_em) VALUES (?, ?, ?)",
            (categoria, conteudo.strip(), datetime.now().strftime("%d/%m/%Y %H:%M"))
        )
    return f"Memória salva ({categoria}): {conteudo}"

def listar_memorias(limite=20):
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT categoria, conteudo, criado_em FROM memorias ORDER BY id DESC LIMIT ?",
            (limite,)
        ).fetchall()
    if not rows:
        return "Nenhuma memória salva ainda."
    return "\n".join(f"- [{cat}] {txt} ({dt})" for cat, txt, dt in rows)

def resumo_para_prompt():
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT categoria, conteudo FROM memorias ORDER BY id DESC LIMIT 15"
        ).fetchall()
    if not rows:
        return ""
    itens = "\n".join(f"- ({cat}) {txt}" for cat, txt in rows)
    return f"\nMEMÓRIAS SALVAS SOBRE O GABRIEL E TAREFAS:\n{itens}\n"

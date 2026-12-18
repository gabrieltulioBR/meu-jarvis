import sqlite3

import pytest

from core import memoria_grafo as mg
import core.memory as mem


@pytest.fixture()
def grafo(tmp_path, monkeypatch):
    monkeypatch.setattr(mem, "DB_PATH", str(tmp_path / "grafo_teste.db"))
    return mg


def _peso(db, origem, rel, destino):
    conn = sqlite3.connect(mem.DB_PATH)
    try:
        return conn.execute(
            """SELECT a.peso FROM grafo_arestas a
               JOIN grafo_nos o ON o.id=a.origem_id JOIN grafo_nos d ON d.id=a.destino_id
               WHERE o.nome=? AND a.relacao=? AND d.nome=?""",
            (origem, rel, destino),
        ).fetchone()
    finally:
        conn.close()


def test_criacao_de_nos_e_aresta(grafo):
    r = grafo.registrar_relacao("Gabriel", "gosta_de", "Python", "pessoa", "preferencia")
    assert r == {"ok": True, "peso": 1}
    conn = sqlite3.connect(mem.DB_PATH)
    assert conn.execute("SELECT COUNT(*) FROM grafo_nos").fetchone()[0] == 2
    assert conn.execute("SELECT tipo FROM grafo_nos WHERE nome='Python'").fetchone()[0] == "preferencia"
    conn.close()


def test_reforco_de_peso_repetido_nao_duplica(grafo):
    for _ in range(3):
        r = grafo.registrar_relacao("Gabriel", "gosta_de", "python")
    assert r["peso"] == 3
    assert _peso(grafo, "Gabriel", "gosta_de", "python")[0] == 3
    conn = sqlite3.connect(mem.DB_PATH)
    assert conn.execute("SELECT COUNT(*) FROM grafo_nos").fetchone()[0] == 2  # NOCASE: sem duplicar
    conn.close()


def test_relacao_invalida_e_ignorada(grafo):
    assert grafo.registrar_relacao("", "x", "y")["ok"] is False
    assert grafo.registrar_relacao("A", "r", "a")["ok"] is False


def test_busca_em_dois_saltos_e_acessos(grafo):
    grafo.registrar_relacao("Jarvis", "usa", "Python")
    grafo.registrar_relacao("Python", "roda_em", "Windows")
    grafo.registrar_relacao("Windows", "tem", "Registro")  # 3 saltos: fora
    resumo, nos = grafo.consultar_contexto_grafo("como está o Jarvis hoje?", max_saltos=2, limite=8)
    nomes = {n["nome"] for n in nos}
    assert {"Jarvis", "Python", "Windows"} <= nomes
    assert "Registro" not in nomes
    assert 0 < len(resumo) <= 400 and "Jarvis usa Python" in resumo
    conn = sqlite3.connect(mem.DB_PATH)
    assert conn.execute("SELECT acessos FROM grafo_nos WHERE nome='Jarvis'").fetchone()[0] == 1
    assert conn.execute("SELECT acessos FROM grafo_nos WHERE nome='Registro'").fetchone()[0] == 0
    conn.close()


def test_limite_e_ordem_por_peso(grafo):
    grafo.registrar_relacao("Projeto", "usa", "Leve")
    for _ in range(5):
        grafo.registrar_relacao("Projeto", "usa", "Forte")
    _, nos = grafo.consultar_contexto_grafo("projeto", max_saltos=1, limite=2)
    assert [n["nome"] for n in nos] == ["Projeto", "Forte"]


def test_banco_vazio_ou_sem_acerto(grafo):
    assert grafo.consultar_contexto_grafo("qualquer coisa aqui") == ("", [])
    grafo.registrar_relacao("A1", "r", "B1")
    assert grafo.consultar_contexto_grafo("nada relacionado") == ("", [])
    assert grafo.consultar_contexto_grafo("") == ("", [])


def test_extracao_ptbr(grafo):
    n = grafo.extrair_e_salvar_texto("Eu gosto de café forte e moro em Curitiba. Meu projeto se chama Jarvis.")
    assert n >= 3
    assert _peso(grafo, "Gabriel", "gosta_de", "cafe forte")
    assert _peso(grafo, "Gabriel", "mora_em", "curitiba")
    assert _peso(grafo, "Gabriel", "desenvolve", "jarvis")
    grafo.extrair_e_salvar_texto("eu gosto de café forte")
    assert _peso(grafo, "Gabriel", "gosta_de", "cafe forte")[0] == 2


def test_extracao_ignora_texto_sem_fato_e_longo(grafo):
    assert grafo.extrair_e_salvar_texto("abre o bloco de notas") == 0
    assert grafo.extrair_e_salvar_texto("eu gosto de x " * 100) == 0

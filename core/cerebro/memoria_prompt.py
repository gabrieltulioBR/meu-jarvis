"""Ponto ÚNICO de entrada da memória no system prompt, com orçamento fixo de caracteres (Fase 3).

Antes, 6 fontes entravam soltas e cada uma com seu teto (mente, fatos, memórias, episódios, grafo,
experiências), repetindo a mesma informação. Aqui elas viram itens, passam por uma deduplicação
global (o item de maior prioridade vence) e disputam um orçamento total que nunca é ultrapassado.
Cada fonte falha sozinha: erro numa nunca derruba as outras nem o turno.
"""
from __future__ import annotations

import re
import unicodedata

ORCAMENTO_TOTAL = 3200  # caracteres de memória no prompt, cabeçalhos incluídos

# (chave, cabeçalho, teto da seção). Ordem = PRIORIDADE (quem vem antes ganha duplicatas e orçamento).
_SECOES = (
    ("fatos", "[FATOS DO USUÁRIO]", 700),
    ("memorias", "[MEMÓRIAS RELEVANTES]", 900),
    ("grafo", "[MEMÓRIA EM GRAFO (associações reforçadas pelo uso)]", 420),
    ("experiencias", "[EXPERIÊNCIAS APRENDIDAS PELO J.A.R.V.I.S.]", 420),
    ("episodios", "[SESSÕES RECENTES]", 300),
    ("mente", "[MENTE VIVA & SENSO DE HUMOR PRÓPRIO (mente_jarvis/)]", 900),
)
# Ordem em que as seções aparecem no prompt (identidade/fatos primeiro, o mais volátil por último).
_ORDEM_EXIBICAO = ("mente", "fatos", "memorias", "grafo", "experiencias", "episodios")


def _norm(txt: str) -> str:
    base = unicodedata.normalize("NFD", str(txt).lower())
    base = "".join(c for c in base if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", base)).strip()


def _duplicado(norm: str, aceitos: list[tuple[str, set]]) -> bool:
    if not norm:
        return True
    tokens = set(norm.split())
    for outro, tok_outro in aceitos:
        if norm in outro or outro in norm:
            return True
        uniao = tokens | tok_outro
        if uniao and len(tokens & tok_outro) / len(uniao) >= 0.7:
            return True
    return False


def _coletar(consulta: str) -> tuple[dict[str, list[str]], list[dict]]:
    itens: dict[str, list[str]] = {k: [] for k, _h, _c in _SECOES}
    nos: list[dict] = []
    try:
        from core.memory import coletar_memoria_para_prompt

        fatos, memorias, episodios = coletar_memoria_para_prompt(consulta)
        itens["fatos"], itens["memorias"], itens["episodios"] = fatos, memorias, episodios
    except Exception:
        pass
    try:
        from core.memoria_grafo import consultar_contexto_grafo

        resumo, nos = consultar_contexto_grafo(consulta, max_saltos=2, limite=8)
        itens["grafo"] = [t.strip() for t in resumo.split(";") if t.strip()]
    except Exception:
        nos = []
    try:
        from core.cognitive_engine import buscar_experiencias_relevantes

        bruto = buscar_experiencias_relevantes(consulta, limite=2)
        itens["experiencias"] = [l[2:].strip() for l in bruto.splitlines() if l.startswith("- ")]
    except Exception:
        pass
    try:
        from core.persona import ler_mente_para_prompt

        itens["mente"] = [l.strip() for l in ler_mente_para_prompt(max_chars=1100).splitlines() if l.strip()]
    except Exception:
        pass
    return itens, nos


def montar_bloco_memoria(consulta: str = "", orcamento: int = ORCAMENTO_TOTAL) -> tuple[str, list[dict]]:
    """Retorna (bloco_de_texto <= orcamento, nós do grafo ativados). Sem nada útil -> ("", [])."""
    itens, nos = _coletar(consulta)
    restante = int(orcamento)
    escolhidos: dict[str, list[str]] = {}
    aceitos: list[tuple[str, set]] = []
    for chave, cabecalho, teto in _SECOES:
        gasto = len(cabecalho) + 2  # "\n" antes e depois
        livre = min(int(teto), restante) - gasto
        lista: list[str] = []
        for item in itens.get(chave, []):
            item = " ".join(str(item).split())
            norm = _norm(item)
            if not item or _duplicado(norm, aceitos):
                continue
            custo = len(item) + 1
            if custo > livre:
                if not lista and livre > 40:  # item único maior que a cota: corta em vez de descartar
                    item = item[: livre - 2].rstrip() + "…"
                    custo = len(item) + 1
                else:
                    continue
            lista.append(item)
            aceitos.append((norm, set(norm.split())))
            livre -= custo
        if lista:
            escolhidos[chave] = lista
            restante -= (min(int(teto), restante) - livre)
    partes = []
    cab = {k: h for k, h, _c in _SECOES}
    for chave in _ORDEM_EXIBICAO:
        if chave in escolhidos:
            sep = "\n" if chave == "mente" else " | "
            partes.append(cab[chave] + "\n" + sep.join(escolhidos[chave]))
    texto = ("\n" + "\n".join(partes) + "\n") if partes else ""
    return texto[:orcamento], nos

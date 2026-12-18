"""Fase 3.1 — prompt estático primeiro (cache) e só as ferramentas do turno citadas."""
import re
from datetime import datetime
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest

from core.cerebro import prompt as P
from core.tools import TOOLS_SCHEMA, selecionar_ferramentas_para_texto
from main import Cerebro


def test_regras_fixas_nao_citam_nenhuma_ferramenta_do_schema():
    nomes = {t["function"]["name"] for t in TOOLS_SCHEMA}
    citadas = sorted(n for n in nomes if re.search(rf"\b{re.escape(n)}\b", P.REGRAS_FIXAS))
    assert citadas == []


def test_prefixo_estatico_identico_entre_turnos_e_dinamico_depois():
    a = P.montar_system_prompt(["[MEMÓRIA] A"], agora=datetime(2026, 1, 2, 3, 4))
    b = P.montar_system_prompt(["[MEMÓRIA] B"], agora=datetime(2026, 5, 6, 7, 8))
    assert a.startswith(P.REGRAS_FIXAS) and b.startswith(P.REGRAS_FIXAS)
    assert "Hoje é" not in P.REGRAS_FIXAS
    assert a.index("Hoje é 02/01/2026, 03:04") > len(P.REGRAS_FIXAS)
    assert a.index("[MEMÓRIA] A") > a.index("Hoje é")


def test_main_prompt_comeca_pelas_regras_fixas():
    import main

    assert main.prompt("oi").startswith(P.REGRAS_FIXAS)


def test_lista_de_ferramentas_fica_no_fim_e_so_tem_o_schema():
    schemas = selecionar_ferramentas_para_texto("Oi, me conta uma piada")
    texto = P.com_ferramentas(P.montar_system_prompt([]), schemas)
    ultima = texto.strip().splitlines()[-1]
    assert ultima.startswith("[FERRAMENTAS DESTE TURNO]")
    esperado = {t["function"]["name"] for t in schemas}
    listadas = set(re.findall(r"\b[a-z]+(?:_[a-z0-9]+)+\b", ultima.split("]", 1)[1].split(". Use")[0]))
    assert listadas == esperado
    assert "nenhuma" in P.bloco_ferramentas([])


@pytest.fixture
def ambiente():
    with patch("main.esta_online", return_value=True), patch("main.resumo_ambiente_leve", return_value={"resumo": ""}):
        yield


def test_responder_envia_ao_modelo_exatamente_as_ferramentas_do_schema(ambiente):
    cb = Cerebro()
    registro = []

    def _create(**kw):
        registro.append(kw)
        return NS(choices=[NS(message=NS(content="Pronto.", tool_calls=None))])

    cli = NS(chat=NS(completions=NS(create=_create)))
    with patch.object(cb, "_escolher_fila", return_value=[("NVIDIA", "fake")]), patch.object(cb, "cliente", return_value=cli):
        cb.responder("Oi, me conta uma piada", lambda *_: "")
    chamada = registro[0]
    sistema = chamada["messages"][0]["content"]
    assert sistema.startswith(P.REGRAS_FIXAS)
    enviados = {t["function"]["name"] for t in chamada["tools"]}
    linha = sistema.strip().splitlines()[-1]
    assert {n for n in enviados if n in linha} == enviados
    assert "abrir_teleprompter" not in linha

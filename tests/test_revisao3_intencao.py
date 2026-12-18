"""Revisão 3 (ultrareview) — confirmação herdada e trava anti-mentira."""
import pytest

from core.cerebro.intencao import _RE_PEDIU_CONFIRMACAO, resposta_sem_tool_e_honesta


@pytest.mark.parametrize(
    "msg",
    [
        "Mensagem enviada para 'Ana' no WhatsApp (conversa confirmada).",
        "Abri o app, confirmado no Windows.",
    ],
)
def test_texto_de_sucesso_nao_conta_como_pedido_de_confirmacao(msg):
    assert not _RE_PEDIU_CONFIRMACAO.search(msg)


@pytest.mark.parametrize(
    "msg",
    ["Você confirma o envio?", "Posso enviar para a Ana? (sim/não)", "Preciso confirmar: apago o arquivo?", "Posso apagar x.txt?"],
)
def test_perguntas_reais_de_confirmacao_continuam_casando(msg):
    assert _RE_PEDIU_CONFIRMACAO.search(msg)


@pytest.mark.parametrize(
    "msg",
    ["Arquivo removido com sucesso.", "Texto digitado.", "Pasta criada.", "Excluído.", "Pausado.", "Salvo!", "Entregue.", "Ok, vou fazer isso agora"],
)
def test_texto_sem_tool_que_nao_e_pergunta_e_descartado(msg):
    assert not resposta_sem_tool_e_honesta(msg)


def test_pergunta_de_esclarecimento_passa_mas_pergunta_com_sucesso_nao():
    assert resposta_sem_tool_e_honesta("Para quem devo enviar a mensagem?")
    assert not resposta_sem_tool_e_honesta("Aberto. Precisa de mais alguma coisa?")


@pytest.mark.parametrize("msg", ["Vi Hallan Anderson na tela.", "Não encontrei o contato Ana.", "Preciso saber o nome exato."])
def test_observacao_ou_recusa_honesta_sem_tool_passa(msg):
    assert resposta_sem_tool_e_honesta(msg)

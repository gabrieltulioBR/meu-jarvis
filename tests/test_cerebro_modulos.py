"""core/cerebro/: partes extraídas de main.Cerebro mantêm a interface pública antiga."""
from core.cerebro import erros, intencao, saida
import main


def test_delegados_da_classe_apontam_para_modulos():
    C = main.Cerebro
    assert C._eh_erro_429 is erros.eh_erro_429
    assert C._reparar_json_argumentos is saida.reparar_json_argumentos
    assert C.intencao_depende_internet is intencao.intencao_depende_internet
    assert main.eh_pedido_acao_pc is intencao.eh_pedido_acao_pc


def test_comportamento_basico_preservado():
    assert main.Cerebro._reparar_json_argumentos('```json\n{"a": 1,}\n```') == {"a": 1}
    assert main.Cerebro._eh_erro_429(Exception("Rate limit"))
    assert main.Cerebro.intencao_depende_internet("qual a previsão do tempo hoje")
    assert not main.Cerebro.intencao_depende_internet("que horas são")
    assert main.Cerebro._deduplicar_texto("a\na\nb") == "a\nb"

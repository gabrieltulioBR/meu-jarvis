"""Revisão 3 (ultrareview) — salvar configurações do Studio não pode mexer no modo de aprovação."""
import json


def _api(modo):
    import main

    prefs = {}
    prefs["modo_aprovacao"] = modo
    prefs["aprovacao_sensiveis_migrada"] = True
    prefs["modo_autonomo"] = True  # valor "sujo" herdado do exemplo antigo
    main.PREFS_PATH.write_text(json.dumps(prefs), "utf-8")
    return main.JarvisAPI()


def test_autonomo_e_espelho_do_modo_ao_carregar():
    assert _api("sensiveis")._modo_autonomo is False
    assert _api("tudo")._modo_autonomo is True


def test_salvar_com_checkbox_inalterado_nao_muda_o_modo():
    for modo in ("sensiveis", "perguntar", "chat", "tudo"):
        api = _api(modo)
        marcado = modo == "tudo"  # o Studio reenvia o estado atual do checkbox
        assert api.configurar("rapida", False, False, "vivo", marcado) is not False
        assert api._modo_aprovacao == modo
        assert json.loads(api._prefs.read_text("utf-8"))["modo_aprovacao"] == modo


def test_marcar_e_desmarcar_o_checkbox_continua_funcionando():
    api = _api("sensiveis")
    api.configurar("rapida", False, False, "vivo", True)
    assert api._modo_aprovacao == "tudo" and api._modo_autonomo is True
    api.configurar("rapida", False, False, "vivo", False)
    assert api._modo_aprovacao == "sensiveis" and api._modo_autonomo is False


def test_exemplo_de_preferencias_nao_liga_autonomo():
    from pathlib import Path

    exemplo = json.loads((Path(__file__).resolve().parents[1] / "preferencias.example.json").read_text("utf-8"))
    assert exemplo["modo_aprovacao"] == "sensiveis" and exemplo["modo_autonomo"] is False

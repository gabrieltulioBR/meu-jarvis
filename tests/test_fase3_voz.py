"""Fase 3.3 — voz resiliente: backoff do mic, disjuntor do Edge TTS, fila STT cheia."""
import queue
from unittest.mock import Mock, patch

from core import speech
from core.voice import VoiceEngine, _sinalizar_fim_stt, atraso_backoff_mic, RETOMADA_MIC_MAX_S


def test_backoff_cresce_e_tem_teto():
    atrasos = [atraso_backoff_mic(n) for n in range(1, 12)]
    assert atrasos[0] == 0.6 and atrasos[1] == 1.2 and atrasos[2] == 2.4
    assert atrasos == sorted(atrasos) and max(atrasos) == RETOMADA_MIC_MAX_S
    assert sum(atrasos) > 12  # cobre troca de headset acima de 12 s


def test_reconexao_reinicia_portaudio_na_terceira_falha():
    v = VoiceEngine(Mock(), Mock(), Mock(), Mock(), lambda: False, None)
    v.mic_ativo, v.sessao = True, 4
    v._falhas_mic_seguidas = 3
    chamadas = []
    with patch.object(v, "_reiniciar_portaudio", side_effect=lambda: chamadas.append("pa") or True), \
         patch.object(v, "_loop", side_effect=lambda s: chamadas.append("loop")), \
         patch("core.voice.atraso_backoff_mic", return_value=0.05):
        v._reconectar_mic_apos_erro(4)
        import time; time.sleep(0.4)
    assert chamadas == ["pa", "loop"]


def test_fila_stt_cheia_ainda_recebe_o_sentinela():
    fila = queue.Queue(maxsize=2)
    fila.put(b"a"); fila.put(b"b")
    _sinalizar_fim_stt(fila)
    itens = [fila.get_nowait(), fila.get_nowait()]
    assert None in itens


def test_disjuntor_abre_apos_falhas_e_fecha_depois_da_pausa():
    t = {"v": 0.0}
    d = speech.DisjuntorEdge(limite=3, pausa_s=30, relogio=lambda: t["v"])
    assert d.permitir()
    d.falha(); d.falha()
    assert d.permitir()
    d.falha()
    assert not d.permitir() and d.aberto
    t["v"] = 31
    assert d.permitir()      # meio-aberto: uma nova tentativa
    d.falha()
    assert not d.permitir()  # falhou de novo: reabre
    t["v"] = 62
    d.sucesso()
    assert d.permitir()


def test_edge_com_disjuntor_aberto_nao_tenta_rede():
    s = speech.Sintese()
    cancel = __import__("threading").Event()
    d = speech.DisjuntorEdge(limite=1, pausa_s=60)
    d.falha()
    with patch.object(speech, "DISJUNTOR_EDGE", d), patch.object(speech, "esta_online", return_value=True), \
         patch.object(speech, "_edge") as m_edge, \
         patch.object(speech, "_gerar_base_offline", return_value=None), \
         patch.object(speech, "_gerar_sapi_offline", return_value=False):
        s.gerar("Frase de teste do disjuntor.", "rapida", cancel, lambda *_: None)
    m_edge.assert_not_called()

"""Verificação de locutor (biometria de voz) modular, estrita quando ativa e 0 MB de RAM quando desativada."""
from datetime import datetime
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PREFS_PATH = ROOT / "preferencias.json"
VOICEPRINT_PATH = ROOT / "vozes" / "owner_voice.json"
MENSAGEM_SEGURANCA_VOZ = "Olá, senhor, isso é um método de segurança para saber se você realmente é você."
MENSAGEM_TESTE_OK = "Teste concluído com sucesso. Olá, senhor, em que posso lhe ajudar?"
FRASES_CALIBRACAO_VOZ = (
    ("Etapa 2/4 — Fale no seu tempo em tom normal: 'Járvis, protocolo de voz autorizado para o titular.'", 7.0),
    ("Etapa 3/4 — Fale um pouco mais claro: 'Acesso restrito confirmado, liberar controle do sistema.'", 7.0),
    ("Etapa 4/4 — Fale em ritmo natural: 'Olá Járvis, verifique minha identidade agora.'", 7.0),
)

LIMIAR_NEURAL_PADRAO = 0.48
LIMIAR_NEURAL_MIN = 0.46
LIMIAR_NEURAL_MAX = 0.54
LIMIAR_NEURAL_CONFIRMAR = 0.36
LIMIAR_MFCC_PADRAO = 0.88
LIMIAR_MFCC_CONFIRMAR = 0.76
MAX_AMOSTRAS_ADAPTATIVAS = 10


def voice_auth_ativo(prefs_path=None) -> bool:
    """Retorna True somente se 'voice_auth': true estiver habilitado em preferencias.json."""
    caminho = Path(prefs_path) if prefs_path else PREFS_PATH
    try:
        dados = json.loads(caminho.read_text("utf-8"))
        return bool(dados.get("voice_auth", False))
    except (OSError, ValueError, AttributeError):
        return False


def ativar_voice_auth(ativo=True, prefs_path=None) -> bool:
    """Atualiza 'voice_auth' em preferencias.json de forma segura."""
    caminho = Path(prefs_path) if prefs_path else PREFS_PATH
    try:
        dados = json.loads(caminho.read_text("utf-8")) if caminho.is_file() else {}
        if not isinstance(dados, dict):
            dados = {}
        dados["voice_auth"] = bool(ativo)
        caminho.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        return True
    except OSError:
        return False


def voz_cadastrada(profile_path=None) -> bool:
    alvo = Path(profile_path) if profile_path else VOICEPRINT_PATH
    return alvo.is_file() and alvo.stat().st_size > 80


def _pcm16_para_float(pcm_bytes) -> np.ndarray:
    if not pcm_bytes:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0


def _mel_filterbank(sr=16000, n_fft=512, n_mels=24):
    def _hz_to_mel(hz):
        return 2595.0 * np.log10(1.0 + hz / 700.0)

    def _mel_to_hz(mel):
        return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)

    mel_pts = np.linspace(_hz_to_mel(80.0), _hz_to_mel(sr / 2.0), n_mels + 2)
    hz_pts = _mel_to_hz(mel_pts)
    bins = np.floor((n_fft + 1) * hz_pts / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        f_l, f_c, f_r = bins[m - 1], bins[m], bins[m + 1]
        if f_c > f_l:
            fb[m - 1, f_l:f_c] = (np.arange(f_l, f_c) - f_l) / float(f_c - f_l)
        if f_r > f_c:
            fb[m - 1, f_c:f_r] = (f_r - np.arange(f_c, f_r)) / float(f_r - f_c)
    return fb


def _dct_matriz(n_in=24, n_out=16):
    k = np.arange(n_out)[:, None]
    n = np.arange(n_in)[None, :]
    return np.cos(np.pi * k * (n + 0.5) / float(n_in)).astype(np.float32)


def _estimar_pitch_hz(ativos, sr=16000) -> tuple[float, float]:
    """Estima frequência fundamental média e desvio (70..380 Hz) por autocorrelação normalizada."""
    min_lag = max(1, int(sr / 380.0))
    max_lag = min(ativos.shape[1] - 1, int(sr / 70.0))
    pitches = []
    for fr in ativos[::2]:
        f = fr - float(np.mean(fr))
        e0 = float(np.dot(f, f))
        if e0 < 1e-6:
            continue
        corr = np.correlate(f, f, mode="full")[len(f) - 1 :]
        if max_lag > min_lag:
            trecho = corr[min_lag:max_lag]
            pico = int(np.argmax(trecho))
            if trecho[pico] / e0 >= 0.35:
                pitches.append(sr / float(min_lag + pico))
    if not pitches:
        return 0.0, 0.0
    arr = np.asarray(pitches, dtype=np.float32)
    return float(np.median(arr)), float(np.std(arr))


def extrair_assinatura_voz(pcm_bytes, sr=16000) -> dict:
    """Extrai assinatura acústica discriminativa (MFCC + delta + F0 pitch + centroide espectral) sem PyTorch."""
    wav = _pcm16_para_float(pcm_bytes)
    if wav.size < int(sr * 0.35):
        return {"ok": False, "motivo": "Áudio muito curto para análise de voz."}

    frame_len = max(256, int(sr * 0.025))
    hop = max(128, int(sr * 0.010))
    n_frames = 1 + (wav.size - frame_len) // hop
    if n_frames < 8:
        return {"ok": False, "motivo": "Áudio insuficiente para extrair assinatura vocal."}

    idx = np.arange(frame_len)[None, :] + np.arange(n_frames)[:, None] * hop
    frames = wav[idx]
    rms_quadros = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-10)
    rms_max = float(np.max(rms_quadros))
    rms_med = float(np.mean(rms_quadros))
    if rms_max < 0.012:
        return {"ok": False, "motivo": "Voz muito baixa ou silêncio detectado. Fale mais perto do microfone."}

    ativos = frames[rms_quadros >= max(0.008, rms_max * 0.18)]
    if ativos.shape[0] < 6:
        return {"ok": False, "motivo": "Pouca fala detectada no áudio."}

    # 1) Motor neural SOTA: 3D-Speaker CAM++ 512-D ONNX (via sherpa-onnx no worker 3.12, independente da frase)
    try:
        from core.ai_worker import extrair_embedding_voz_worker

        res_cam = extrair_embedding_voz_worker(pcm_bytes, sr=sr, timeout=8.0)
        if res_cam and res_cam.get("ok") and res_cam.get("embedding"):
            return {
                "ok": True,
                "engine": "sherpa_campplus_onnx",
                "embedding": res_cam["embedding"],
                "rms": round(rms_med, 4),
                "duracao_s": round(wav.size / float(sr), 2),
            }
    except Exception:
        pass

    janela = np.hanning(frame_len).astype(np.float32)
    n_fft = 512 if frame_len <= 512 else 1024
    mag = np.abs(np.fft.rfft(ativos * janela, n=n_fft))
    espectro = mag ** 2
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr).astype(np.float32)
    soma_mag = np.sum(mag, axis=1) + 1e-8
    centroide = np.sum(mag * freqs[None, :], axis=1) / soma_mag
    pitch_med, pitch_std = _estimar_pitch_hz(ativos, sr=sr)

    fb = _mel_filterbank(sr=sr, n_fft=n_fft, n_mels=24)
    mel_e = np.log(np.maximum(espectro @ fb.T, 1e-8))
    mfcc = mel_e @ _dct_matriz(24, 16).T
    delta = np.diff(mfcc, axis=0, prepend=mfcc[:1])
    zcr = np.mean(np.abs(np.diff(np.signbit(ativos).astype(np.float32), axis=1)), axis=1)

    vetor = np.concatenate(
        [
            np.mean(mfcc[:, 1:], axis=0),
            np.std(mfcc[:, 1:], axis=0),
            np.mean(delta[:, 1:], axis=0),
            np.std(delta[:, 1:], axis=0),
            np.array(
                [
                    float(np.mean(zcr)) * 10.0,
                    float(np.std(zcr)) * 10.0,
                    float(np.mean(centroide)) / 500.0,
                    float(np.std(centroide)) / 500.0,
                    pitch_med / 40.0,
                    pitch_std / 40.0,
                ],
                dtype=np.float32,
            ),
        ]
    ).astype(np.float32)
    norma = float(np.linalg.norm(vetor)) or 1.0
    return {
        "ok": True,
        "engine": "mfcc_pitch_numpy",
        "embedding": (vetor / norma).tolist(),
        "pitch_hz": round(pitch_med, 1),
        "centroide_hz": round(float(np.mean(centroide)), 1),
        "rms": round(rms_med, 4),
        "duracao_s": round(wav.size / float(sr), 2),
    }


def similaridade_voz(emb_a, emb_b) -> float:
    a = np.asarray(emb_a, dtype=np.float32)
    b = np.asarray(emb_b, dtype=np.float32)
    if a.size == 0 or a.shape != b.shape:
        return 0.0
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-9:
        return 0.0
    return float(np.clip(np.dot(a, b) / denom, -1.0, 1.0))


def gravar_amostra_microfone(duracao_s=3.2, sr=16000, on_nivel=None) -> bytes:
    """Grava amostra curta do microfone emitindo nível RMS [0..1] ao vivo para o medidor do modal."""
    import sounddevice as sd

    block = 800  # 50 ms em 16 kHz
    total_blocos = max(10, int(round(float(duracao_s) * sr / block)))
    chunks = []
    with sd.RawInputStream(samplerate=sr, channels=1, dtype="int16", blocksize=block) as stream:
        for _ in range(total_blocos):
            raw, _ = stream.read(block)
            data = bytes(raw)
            chunks.append(data)
            if callable(on_nivel):
                arr = np.frombuffer(data, dtype=np.int16).astype(np.float32)
                rms = float(np.sqrt(np.mean(arr ** 2))) if arr.size else 0.0
                nivel = min(1.0, math.sqrt(rms / 4500.0))
                try:
                    on_nivel(round(nivel, 2))
                except Exception:
                    pass
    if callable(on_nivel):
        try:
            on_nivel(0.0)
        except Exception:
            pass
    return b"".join(chunks)


def cadastrar_voz_dono(pcm_bytes=None, duracao_s=3.2, profile_path=None, on_nivel=None, prefs_path=None, ativar_protecao=None) -> dict:
    """Cadastra (ou recalibra) a assinatura vocal do titular em vozes/owner_voice.json e ativa voice_auth."""
    alvo = Path(profile_path) if profile_path else VOICEPRINT_PATH
    alvo.parent.mkdir(parents=True, exist_ok=True)
    try:
        pcm = pcm_bytes if pcm_bytes is not None else gravar_amostra_microfone(duracao_s=duracao_s, on_nivel=on_nivel)
    except Exception as exc:
        return {"ok": False, "mensagem": f"Microfone indisponível para cadastro de voz: {type(exc).__name__}"}

    info = extrair_assinatura_voz(pcm)
    if not info.get("ok"):
        return {"ok": False, "mensagem": info.get("motivo", "Falha ao analisar amostra vocal.")}

    payload = {
        "engine": info["engine"],
        "embedding": info["embedding"],
        "pitch_hz": info.get("pitch_hz", 0.0),
        "centroide_hz": info.get("centroide_hz", 0.0),
        "rms_ref": info["rms"],
        "atualizado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
    }
    alvo.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    deve_ativar = (profile_path is None) if ativar_protecao is None else bool(ativar_protecao)
    if deve_ativar:
        ativar_voice_auth(True, prefs_path=prefs_path)
    return {
        "ok": True,
        "engine": info["engine"],
        "caminho": str(alvo),
        "voice_auth_ativo": deve_ativar,
        "mensagem": MENSAGEM_TESTE_OK,
    }


def gravar_fala_inteligente(
    ruido_rms=0.006,
    min_fala_s=1.05,
    max_espera_s=12.0,
    max_fala_s=7.0,
    pausa_fim_s=0.85,
    sr=16000,
    on_nivel=None,
    on_status=None,
) -> bytes:
    """Grava fala com VAD inteligente: espera você começar a falar, acompanha até terminar e não corta frases."""
    from collections import deque
    import sounddevice as sd

    block = 800  # 50 ms em 16 kHz
    bloco_s = block / float(sr)
    pre_buf = deque(maxlen=6)  # 300 ms pré-buffer para não cortar o início
    frames = []
    limiar_voz = max(0.013, float(ruido_rms) * 2.15)
    min_blocos_fala = max(6, int(round(float(min_fala_s) / bloco_s)))
    pausa_blocos = max(8, int(round(float(pausa_fim_s) / bloco_s)))
    max_espera_blocos = max(40, int(round(float(max_espera_s) / bloco_s)))
    max_fala_blocos = max(30, int(round(float(max_fala_s) / bloco_s)))

    falando = False
    hits_inicio = 0
    blocos_fala = 0
    blocos_silencio = 0
    espera_blocos = 0

    def _emit_status(st, msg):
        if callable(on_status):
            try:
                on_status(st, msg)
            except Exception:
                pass

    with sd.RawInputStream(samplerate=sr, channels=1, dtype="int16", blocksize=block) as stream:
        while True:
            raw, _ = stream.read(block)
            data = bytes(raw)
            arr = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
            rms = float(np.sqrt(np.mean(arr * arr))) if arr.size else 0.0
            if callable(on_nivel):
                nivel = min(1.0, math.sqrt(max(0.0, rms) / 0.14))
                try:
                    on_nivel(round(nivel, 2))
                except Exception:
                    pass

            if not falando:
                pre_buf.append(data)
                espera_blocos += 1
                if rms >= limiar_voz:
                    hits_inicio += 1
                    if hits_inicio >= 2:
                        falando = True
                        frames.extend(pre_buf)
                        pre_buf.clear()
                        blocos_fala = hits_inicio
                        blocos_silencio = 0
                        _emit_status("ouvindo", "Captando sua voz… fale normalmente até terminar a frase.")
                else:
                    hits_inicio = 0
                    if espera_blocos >= max_espera_blocos:
                        break
            else:
                frames.append(data)
                if rms >= limiar_voz * 0.65:
                    blocos_fala += 1
                    blocos_silencio = 0
                else:
                    blocos_silencio += 1
                if (blocos_fala >= min_blocos_fala and blocos_silencio >= pausa_blocos) or len(frames) >= max_fala_blocos:
                    break

    if callable(on_nivel):
        try:
            on_nivel(0.0)
        except Exception:
            pass
    return b"".join(frames)


def status_perfil_voz(profile_path=None, prefs_path=None) -> dict:
    """Retorna resumo leve do perfil vocal persistido em disco para exibir na UI."""
    alvo = Path(profile_path) if profile_path else VOICEPRINT_PATH
    ativo = voice_auth_ativo(prefs_path=prefs_path)
    if not voz_cadastrada(alvo):
        return {"cadastrado": False, "ativo": ativo, "engine": "", "amostras": 0, "atualizado_em": ""}
    try:
        salvo = json.loads(alvo.read_text("utf-8"))
        amostras = salvo.get("amostras") or ([salvo.get("embedding")] if salvo.get("embedding") else [])
        return {
            "cadastrado": True,
            "ativo": ativo,
            "engine": str(salvo.get("engine") or ""),
            "amostras": len(amostras),
            "limiar": float(salvo.get("limiar_calibrado") or LIMIAR_NEURAL_PADRAO),
            "atualizado_em": str(salvo.get("atualizado_em") or ""),
        }
    except (OSError, ValueError):
        return {"cadastrado": False, "ativo": ativo, "engine": "", "amostras": 0, "atualizado_em": ""}


def atualizar_perfil_adaptativo(novo_embedding, profile_path=None) -> bool:
    """Incorpora suavemente uma amostra confirmada do titular ao perfil salvo (até 10 amostras diversas)."""
    alvo = Path(profile_path) if profile_path else VOICEPRINT_PATH
    if not voz_cadastrada(alvo) or not novo_embedding:
        return False
    try:
        salvo = json.loads(alvo.read_text("utf-8"))
        emb_ref = salvo.get("embedding") or []
        if len(emb_ref) != len(novo_embedding):
            return False
        amostras = [a for a in (salvo.get("amostras") or [emb_ref]) if isinstance(a, list) and len(a) == len(emb_ref)]
        # Evita salvar cópias quase idênticas; prioriza variações naturais do titular
        if amostras and max(similaridade_voz(a, novo_embedding) for a in amostras) >= 0.94:
            return False
        amostras.append([round(float(x), 6) for x in novo_embedding])
        if len(amostras) > MAX_AMOSTRAS_ADAPTATIVAS:
            amostras = amostras[-MAX_AMOSTRAS_ADAPTATIVAS:]
        vetores = [np.asarray(a, dtype=np.float32) for a in amostras]
        centro = np.mean(vetores, axis=0)
        norma = float(np.linalg.norm(centro)) or 1.0
        salvo["embedding"] = (centro / norma).tolist()
        salvo["amostras"] = amostras
        salvo["atualizado_em"] = datetime.now().strftime("%d/%m/%Y %H:%M")
        if salvo.get("engine") == "sherpa_campplus_onnx":
            salvo["limiar_calibrado"] = round(
                min(LIMIAR_NEURAL_MAX, max(LIMIAR_NEURAL_MIN, float(salvo.get("limiar_calibrado") or LIMIAR_NEURAL_PADRAO))),
                3,
            )
        alvo.write_text(json.dumps(salvo, ensure_ascii=False), encoding="utf-8")
        return True
    except (OSError, ValueError):
        return False


def confirmar_e_adaptar_voz(pcm_bytes=None, profile_path=None, on_nivel=None, on_status=None) -> dict:
    """Confirma uma variação vocal do titular (zona amarela) e atualiza o perfil salvo automaticamente."""
    alvo = Path(profile_path) if profile_path else VOICEPRINT_PATH
    if not voz_cadastrada(alvo):
        return {"ok": False, "mensagem": "Perfil vocal ainda não cadastrado. Faça a calibração inicial."}
    try:
        pcm = pcm_bytes if pcm_bytes is not None else gravar_fala_inteligente(on_nivel=on_nivel, on_status=on_status)
    except Exception as exc:
        return {"ok": False, "mensagem": f"Microfone indisponível na confirmação ({type(exc).__name__})."}
    if not pcm:
        return {"ok": False, "mensagem": "Não captei fala na confirmação. Tente falar mais perto do microfone."}
    info = extrair_assinatura_voz(pcm)
    if not info.get("ok"):
        return {"ok": False, "mensagem": info.get("motivo", "Áudio insuficiente.")}
    chk = verificar_pcm_dono(pcm, profile_path=alvo, forcar=True, adaptar=False)
    if chk.get("autorizado") or chk.get("diferenca_detectada"):
        atualizar_perfil_adaptativo(info["embedding"], profile_path=alvo)
        return {
            "ok": True,
            "score": chk.get("score", 0.0),
            "mensagem": "Identidade vocal confirmada e perfil atualizado com sua variação de hoje, senhor.",
        }
    return {
        "ok": False,
        "score": chk.get("score", 0.0),
        "mensagem": chk.get("motivo", "Voz incompatível com o titular."),
    }


def verificar_pcm_dono(pcm_bytes, limiar=None, prefs_path=None, profile_path=None, forcar=False, adaptar=True) -> dict:
    """Verifica PCM em 3 zonas: Verde (autorizado + auto-adapta), Amarela (diferença -> pedir confirmação), Vermelha (bloqueio)."""
    ativo = voice_auth_ativo(prefs_path=prefs_path)
    if not forcar and not ativo:
        return {"autorizado": True, "ativo": False, "status": "desativado", "score": 1.0, "motivo": "voice_auth desativado."}

    alvo = Path(profile_path) if profile_path else VOICEPRINT_PATH
    if not voz_cadastrada(alvo):
        return {
            "autorizado": False if forcar else True,
            "ativo": ativo,
            "status": "sem_perfil",
            "fallback": not forcar,
            "score": 0.0,
            "motivo": "Perfil vocal ainda não cadastrado. Cadastre sua voz em Biometria & Voz.",
        }

    try:
        salvo = json.loads(alvo.read_text("utf-8"))
        emb_ref = salvo.get("embedding") or []
    except (OSError, ValueError):
        return {"autorizado": False, "ativo": True, "status": "erro", "score": 0.0, "motivo": "Perfil vocal corrompido. Recadastre sua voz."}

    atual = extrair_assinatura_voz(pcm_bytes)
    if not atual.get("ok"):
        return {
            "autorizado": False,
            "ativo": True,
            "status": "curto",
            "diferenca_detectada": False,
            "score": 0.0,
            "motivo": f"Acesso vocal negado: {atual.get('motivo', 'áudio insuficiente para validar identidade.')}",
        }

    if len(emb_ref) != len(atual["embedding"]):
        return {
            "autorizado": False,
            "ativo": True,
            "status": "desatualizado",
            "score": 0.0,
            "motivo": "Perfil vocal desatualizado. Abra Biometria & Voz e clique em Calibrar Voz.",
        }

    eh_neural = (atual.get("engine") == "sherpa_campplus_onnx")
    if eh_neural:
        limiar_salvo = float(salvo.get("limiar_calibrado") or LIMIAR_NEURAL_PADRAO)
        # Corrige automaticamente perfis antigos salvos com 0.72 que bloqueavam o próprio titular
        limiar_base = min(LIMIAR_NEURAL_MAX, max(LIMIAR_NEURAL_MIN, limiar_salvo))
        limiar_efetivo = float(limiar) if limiar is not None else limiar_base
        limiar_confirm = min(limiar_efetivo - 0.08, LIMIAR_NEURAL_CONFIRMAR)
    else:
        limiar_salvo = float(salvo.get("limiar_calibrado") or LIMIAR_MFCC_PADRAO)
        limiar_base = min(0.88, max(LIMIAR_MFCC_PADRAO, limiar_salvo))
        limiar_efetivo = float(limiar) if limiar is not None else limiar_base
        limiar_confirm = min(limiar_efetivo - 0.08, LIMIAR_MFCC_CONFIRMAR)

    score_centro = similaridade_voz(emb_ref, atual["embedding"])
    amostras_ref = salvo.get("amostras") or []
    melhor_amostra = max(
        (similaridade_voz(a, atual["embedding"]) for a in amostras_ref if isinstance(a, list) and len(a) == len(atual["embedding"])),
        default=score_centro,
    )
    score = max(score_centro, (score_centro * 0.45 + melhor_amostra * 0.55))

    pitch_divergente = False
    centroide_divergente = False
    if not eh_neural:
        pitch_ref = float(salvo.get("pitch_hz") or 0.0)
        pitch_cur = float(atual.get("pitch_hz") or 0.0)
        if pitch_ref >= 65.0 and pitch_cur >= 65.0:
            diff_pitch = abs(pitch_cur - pitch_ref) / max(pitch_ref, 80.0)
            if diff_pitch > 0.28:
                pitch_divergente = True
        cent_ref = float(salvo.get("centroide_hz") or 0.0)
        cent_cur = float(atual.get("centroide_hz") or 0.0)
        if cent_ref >= 200.0 and cent_cur >= 200.0:
            diff_cent = abs(cent_cur - cent_ref) / max(cent_ref, 300.0)
            if diff_cent > 0.45:
                centroide_divergente = True

    if score >= limiar_efetivo and not pitch_divergente and not centroide_divergente:
        # Auto-aprendizado adaptativo em alta confiança (mantém perfil sempre atualizado sem recalibrar)
        if adaptar and score >= (limiar_efetivo + 0.06):
            atualizar_perfil_adaptativo(atual["embedding"], profile_path=alvo)
        return {
            "autorizado": True,
            "ativo": True,
            "status": "aprovado",
            "diferenca_detectada": False,
            "precisa_confirmacao": False,
            "score": round(score, 3),
            "engine": atual["engine"],
            "motivo": MENSAGEM_TESTE_OK,
        }

    # Zona Amarela: parece o titular com voz diferente (rouco, distante, ruído) -> pede confirmação para adaptar
    if score >= limiar_confirm and not (pitch_divergente and centroide_divergente):
        pct = int(round(max(0.0, min(1.0, score)) * 100))
        return {
            "autorizado": False,
            "ativo": True,
            "status": "confirmar",
            "diferenca_detectada": True,
            "precisa_confirmacao": True,
            "score": round(score, 3),
            "engine": atual["engine"],
            "motivo": (
                f"Percebi sua voz um pouco diferente agora ({pct}%). "
                "Confirme no teste rápido de voz ou pelo rosto para liberar e atualizar seu perfil automaticamente."
            ),
        }

    # Zona Vermelha: voz de terceiro -> bloqueio estrito
    if pitch_divergente or centroide_divergente:
        motivo = f"Acesso vocal negado: timbre/frequência vocal incompatível com o titular ({score:.2f})."
    else:
        motivo = f"Acesso vocal negado: voz não reconhecida como a do titular ({score:.2f})."
    return {
        "autorizado": False,
        "ativo": True,
        "status": "negado",
        "diferenca_detectada": False,
        "precisa_confirmacao": False,
        "score": round(score, 3),
        "engine": atual["engine"],
        "motivo": motivo,
    }


def calibrar_voz_guiada(
    on_passo=None,
    on_nivel=None,
    amostras_pcm=None,
    ruido_pcm=None,
    profile_path=None,
    prefs_path=None,
    ativar_protecao=None,
) -> dict:
    """Calibração vocal inteligente em 4 etapas: mede ruído ambiente e aguarda você falar cada frase no seu ritmo (VAD)."""
    alvo = Path(profile_path) if profile_path else VOICEPRINT_PATH
    alvo.parent.mkdir(parents=True, exist_ok=True)

    def _notificar(estado, msg):
        if callable(on_passo):
            try:
                on_passo(estado, msg)
            except Exception:
                pass

    # Etapa 1/4: medição rápida de silêncio ambiente
    _notificar("calibrando", "Etapa 1/4 — Fique em silêncio por 1,3 segundo para medir o ruído do ambiente…")
    try:
        pcm_ruido = ruido_pcm if ruido_pcm is not None else gravar_amostra_microfone(duracao_s=1.3, on_nivel=on_nivel)
        wav_r = _pcm16_para_float(pcm_ruido)
        ruido_rms = float(np.sqrt(np.mean(wav_r ** 2))) if wav_r.size else 0.005
    except Exception:
        ruido_rms = 0.005

    infos = []
    if amostras_pcm is not None:
        lista_pcm = list(amostras_pcm)
        for idx, pcm in enumerate(lista_pcm, start=1):
            _notificar("ouvindo", f"Analisando amostra vocal {idx}/{len(lista_pcm)}…")
            info = extrair_assinatura_voz(pcm)
            if not info.get("ok"):
                return {"ok": False, "mensagem": f"Amostra {idx} inválida: {info.get('motivo', 'fale mais alto.')}"}
            infos.append(info)
    else:
        for instrucao, max_dur in FRASES_CALIBRACAO_VOZ:
            capturado = None
            for tentativa in range(2):
                aviso_extra = "" if tentativa == 0 else " (Fale um pouco mais perto do microfone!) "
                _notificar("ouvindo", f"{instrucao}{aviso_extra} — Pode falar quando estiver pronto…")
                try:
                    pcm = gravar_fala_inteligente(
                        ruido_rms=ruido_rms,
                        min_fala_s=1.05,
                        max_espera_s=12.0,
                        max_fala_s=max_dur,
                        pausa_fim_s=0.85,
                        on_nivel=on_nivel,
                        on_status=lambda st, m, inst=instrucao: _notificar(st, f"{inst} • {m}"),
                    )
                except Exception as exc:
                    return {"ok": False, "mensagem": f"Microfone indisponível na calibração: {type(exc).__name__}"}
                if not pcm:
                    continue
                _notificar("calibrando", "Processando amostra captada…")
                info = extrair_assinatura_voz(pcm)
                if info.get("ok") and float(info.get("rms", 0.0)) >= max(0.011, ruido_rms * 1.35):
                    capturado = info
                    break
            if not capturado:
                return {
                    "ok": False,
                    "mensagem": "Não consegui captar sua voz com clareza nessa etapa. Fale no seu ritmo, perto do microfone, e tente novamente.",
                }
            infos.append(capturado)

    if len(infos) < 2:
        return {"ok": False, "mensagem": "Calibração exige pelo menos 2 amostras válidas de voz."}

    vetores = [np.asarray(i["embedding"], dtype=np.float32) for i in infos]
    centroide_vec = np.mean(vetores, axis=0)
    norma = float(np.linalg.norm(centroide_vec)) or 1.0
    centroide_norm = (centroide_vec / norma).tolist()

    sims_internas = [similaridade_voz(centroide_norm, v) for v in vetores]
    if infos[0]["engine"] == "sherpa_campplus_onnx":
        # Faixa realista CAM++ 512-D: aceita comandos curtos do titular (0.48..0.54) e bloqueia terceiros (<0.36)
        limiar_calibrado = round(max(LIMIAR_NEURAL_MIN, min(LIMIAR_NEURAL_MAX, float(min(sims_internas)) - 0.18)), 3)
    else:
        limiar_calibrado = round(max(LIMIAR_MFCC_PADRAO, min(0.88, float(min(sims_internas)) - 0.05)), 3)
    pitches = [float(i.get("pitch_hz") or 0.0) for i in infos if float(i.get("pitch_hz") or 0.0) >= 65.0]
    centroides_hz = [float(i.get("centroide_hz") or 0.0) for i in infos if float(i.get("centroide_hz") or 0.0) >= 200.0]

    payload = {
        "engine": infos[0]["engine"],
        "embedding": centroide_norm,
        "amostras": [i["embedding"] for i in infos],
        "pitch_hz": round(float(np.median(pitches)), 1) if pitches else 0.0,
        "centroide_hz": round(float(np.median(centroides_hz)), 1) if centroides_hz else 0.0,
        "ruido_ambiente_rms": round(ruido_rms, 4),
        "limiar_calibrado": limiar_calibrado,
        "etapas": len(infos),
        "rms_ref": round(float(np.mean([i["rms"] for i in infos])), 4),
        "atualizado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
    }
    alvo.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    deve_ativar = (profile_path is None) if ativar_protecao is None else bool(ativar_protecao)
    if deve_ativar:
        ativar_voice_auth(True, prefs_path=prefs_path)
    return {
        "ok": True,
        "engine": payload["engine"],
        "etapas": len(infos),
        "limiar_calibrado": limiar_calibrado,
        "pitch_hz": payload["pitch_hz"],
        "caminho": str(alvo),
        "voice_auth_ativo": deve_ativar,
        "mensagem": f"Calibração vocal concluída e salva permanentemente ({len(infos)} amostras • limiar {limiar_calibrado:.2f}). O J.A.R.V.I.S. agora aprende sua voz continuamente, senhor.",
    }


def executar_teste_voz(pcm_bytes=None, duracao_s=3.2, profile_path=None, limiar=None, on_nivel=None, on_status=None) -> dict:
    """Teste inteligente de voz: aguarda você falar, valida em 3 zonas e adapta o perfil se confirmado."""
    alvo = Path(profile_path) if profile_path else VOICEPRINT_PATH
    try:
        if pcm_bytes is not None:
            pcm = pcm_bytes
        else:
            pcm = gravar_fala_inteligente(
                ruido_rms=0.006,
                min_fala_s=0.95,
                max_espera_s=10.0,
                max_fala_s=max(4.5, float(duracao_s)),
                pausa_fim_s=0.8,
                on_nivel=on_nivel,
                on_status=on_status,
            )
    except Exception as exc:
        return {"ok": False, "mensagem": f"Não consegui acessar o microfone para o teste de voz ({type(exc).__name__})."}

    if not pcm:
        return {"ok": False, "mensagem": "Nenhuma fala detectada durante o teste. Fale normalmente perto do microfone."}

    if not voz_cadastrada(alvo):
        return cadastrar_voz_dono(pcm_bytes=pcm, profile_path=alvo)

    res = verificar_pcm_dono(pcm, limiar=limiar, profile_path=alvo, forcar=True, adaptar=True)
    if res.get("autorizado"):
        return {"ok": True, "status": "aprovado", "score": res.get("score", 1.0), "mensagem": MENSAGEM_TESTE_OK}
    if res.get("diferenca_detectada"):
        return {
            "ok": False,
            "status": "confirmar",
            "diferenca_detectada": True,
            "precisa_confirmacao": True,
            "score": res.get("score", 0.0),
            "mensagem": res.get("motivo"),
        }
    return {
        "ok": False,
        "status": "negado",
        "score": res.get("score", 0.0),
        "mensagem": f"{res.get('motivo')} Se mudou de microfone, clique em 'Calibrar Voz (4 Etapas)'.",
    }

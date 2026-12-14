"""Verificação de locutor (biometria de voz) modular e sob demanda (0 MB de RAM quando desativada)."""
from datetime import datetime
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PREFS_PATH = ROOT / "preferencias.json"
VOICEPRINT_PATH = ROOT / "vozes" / "owner_voice.json"
MENSAGEM_TESTE_OK = "Teste concluído com sucesso. Olá, senhor, em que posso lhe ajudar?"


def voice_auth_ativo(prefs_path=None) -> bool:
    """Retorna True somente se 'voice_auth': true estiver habilitado em preferencias.json."""
    caminho = Path(prefs_path) if prefs_path else PREFS_PATH
    try:
        dados = json.loads(caminho.read_text("utf-8"))
        return bool(dados.get("voice_auth", False))
    except (OSError, ValueError, AttributeError):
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


def extrair_assinatura_voz(pcm_bytes, sr=16000) -> dict:
    """Extrai embedding acústico L2-normalizado (MFCC + delta + estatísticas espectrais) sem PyTorch."""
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

    # Tenta Resemblyzer se instalado opcionalmente; caso contrário usa MFCC+Delta puro NumPy
    try:
        from resemblyzer import VoiceEncoder  # type: ignore

        enc = VoiceEncoder(device="cpu")
        emb = enc.embed_utterance(wav).astype(np.float32)
        norma = float(np.linalg.norm(emb)) or 1.0
        return {
            "ok": True,
            "engine": "resemblyzer",
            "embedding": (emb / norma).tolist(),
            "rms": round(rms_med, 4),
            "duracao_s": round(wav.size / float(sr), 2),
        }
    except Exception:
        pass

    janela = np.hanning(frame_len).astype(np.float32)
    n_fft = 512 if frame_len <= 512 else 1024
    espectro = np.abs(np.fft.rfft(ativos * janela, n=n_fft)) ** 2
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
            np.array([float(np.mean(zcr)), float(np.std(zcr)), math.log1p(rms_med * 100.0)], dtype=np.float32),
        ]
    ).astype(np.float32)
    norma = float(np.linalg.norm(vetor)) or 1.0
    emb = (vetor / norma).tolist()
    return {
        "ok": True,
        "engine": "mfcc_numpy",
        "embedding": emb,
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


def gravar_amostra_microfone(duracao_s=3.0, sr=16000) -> bytes:
    """Grava uma amostra curta sob demanda do microfone padrão (fecha o stream ao terminar)."""
    import sounddevice as sd

    n_samples = max(sr, int(sr * float(duracao_s)))
    grav = sd.rec(n_samples, samplerate=sr, channels=1, dtype="int16")
    sd.wait()
    return grav.tobytes()


def cadastrar_voz_dono(pcm_bytes=None, duracao_s=3.2, profile_path=None) -> dict:
    """Cadastra (ou atualiza) a assinatura vocal do usuário em vozes/owner_voice.json."""
    alvo = Path(profile_path) if profile_path else VOICEPRINT_PATH
    alvo.parent.mkdir(parents=True, exist_ok=True)
    try:
        pcm = pcm_bytes if pcm_bytes is not None else gravar_amostra_microfone(duracao_s=duracao_s)
    except Exception as exc:
        return {"ok": False, "mensagem": f"Microfone indisponível para cadastro de voz: {type(exc).__name__}"}

    info = extrair_assinatura_voz(pcm)
    if not info.get("ok"):
        return {"ok": False, "mensagem": info.get("motivo", "Falha ao analisar amostra vocal.")}

    payload = {
        "engine": info["engine"],
        "embedding": info["embedding"],
        "rms_ref": info["rms"],
        "atualizado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
    }
    alvo.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return {
        "ok": True,
        "engine": info["engine"],
        "caminho": str(alvo),
        "mensagem": MENSAGEM_TESTE_OK,
    }


def verificar_pcm_dono(pcm_bytes, limiar=0.76, prefs_path=None, profile_path=None, forcar=False) -> dict:
    """Compara PCM recebido contra vozes/owner_voice.json com fallback seguro se áudio for ruidoso/curto."""
    ativo = voice_auth_ativo(prefs_path=prefs_path)
    if not forcar and not ativo:
        return {"autorizado": True, "ativo": False, "score": 1.0, "motivo": "voice_auth desativado."}

    alvo = Path(profile_path) if profile_path else VOICEPRINT_PATH
    if not voz_cadastrada(alvo):
        return {
            "autorizado": True,
            "ativo": ativo,
            "fallback": True,
            "score": 0.0,
            "motivo": "Perfil vocal ainda não cadastrado (fallback seguro ativo).",
        }

    try:
        salvo = json.loads(alvo.read_text("utf-8"))
        emb_ref = salvo.get("embedding") or []
    except (OSError, ValueError):
        return {"autorizado": True, "ativo": ativo, "fallback": True, "score": 0.0, "motivo": "Perfil vocal ilegível."}

    atual = extrair_assinatura_voz(pcm_bytes)
    if not atual.get("ok"):
        return {
            "autorizado": not forcar,
            "ativo": ativo,
            "fallback": True,
            "score": 0.0,
            "motivo": atual.get("motivo", "Áudio insuficiente para verificação."),
        }

    score = similaridade_voz(emb_ref, atual["embedding"])
    autorizado = score >= float(limiar)
    return {
        "autorizado": autorizado,
        "ativo": True,
        "score": round(score, 3),
        "engine": atual["engine"],
        "motivo": MENSAGEM_TESTE_OK if autorizado else "Voz não reconhecida como a do titular.",
    }


def executar_teste_voz(pcm_bytes=None, duracao_s=3.0, profile_path=None, limiar=0.76) -> dict:
    """Fluxo guiado de teste de voz: valida contra o perfil existente ou realiza primeiro cadastro."""
    alvo = Path(profile_path) if profile_path else VOICEPRINT_PATH
    try:
        pcm = pcm_bytes if pcm_bytes is not None else gravar_amostra_microfone(duracao_s=duracao_s)
    except Exception as exc:
        return {"ok": False, "mensagem": f"Não consegui acessar o microfone para o teste de voz ({type(exc).__name__})."}

    if not voz_cadastrada(alvo):
        return cadastrar_voz_dono(pcm_bytes=pcm, profile_path=alvo)

    res = verificar_pcm_dono(pcm, limiar=limiar, profile_path=alvo, forcar=True)
    if res.get("autorizado"):
        return {"ok": True, "score": res.get("score", 1.0), "mensagem": MENSAGEM_TESTE_OK}
    return {
        "ok": False,
        "score": res.get("score", 0.0),
        "mensagem": f"{res.get('motivo')} (similaridade {res.get('score', 0.0):.2f}). Diga 'cadastrar minha voz' para recalibrar.",
    }

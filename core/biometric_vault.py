"""Cofre biométrico criptografado (PBKDF2 + SHA-256 CTR + HMAC-SHA256) protegido por Senha + Voz (0 MB RAM ocioso)."""
import base64
from datetime import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parents[1]
VAULT_PATH = ROOT / "vozes" / "biometric_vault.json"
_PBKDF2_ITERS = 200_000


def _chave_maquina() -> bytes:
    """Chave determinística vinculada ao host local usada apenas quando senha mestra ainda não foi definida."""
    semente = f"jarvis-vault|{os.getenv('COMPUTERNAME', 'local')}|{os.getenv('USERNAME', 'user')}|{ROOT}".encode("utf-8")
    return hashlib.sha256(semente).digest()


def _derivar_chaves(segredo: str | bytes, salt: bytes) -> tuple[bytes, bytes, bytes]:
    """Deriva (verificador, chave_cifra, chave_mac) com PBKDF2-HMAC-SHA256."""
    raw = segredo.encode("utf-8") if isinstance(segredo, str) else bytes(segredo)
    material = hashlib.pbkdf2_hmac("sha256", raw, salt, _PBKDF2_ITERS, dklen=96)
    return material[:32], material[32:64], material[64:96]


def _keystream_sha256(enc_key: bytes, nonce: bytes, tamanho: int) -> bytes:
    blocos = []
    contador = 0
    gerados = 0
    while gerados < tamanho:
        bloco = hashlib.sha256(enc_key + nonce + contador.to_bytes(4, "big")).digest()
        blocos.append(bloco)
        gerados += len(bloco)
        contador += 1
    return b"".join(blocos)[:tamanho]


def _cifrar_payload(dados: dict, enc_key: bytes, mac_key: bytes) -> dict:
    plano = json.dumps(dados, ensure_ascii=False).encode("utf-8")
    nonce = secrets.token_bytes(16)
    stream = _keystream_sha256(enc_key, nonce, len(plano))
    cifrado = bytes(a ^ b for a, b in zip(plano, stream))
    tag = hmac.new(mac_key, nonce + cifrado, hashlib.sha256).digest()
    return {
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ct": base64.b64encode(cifrado).decode("ascii"),
        "tag": base64.b64encode(tag).decode("ascii"),
    }


def _decifrar_payload(pacote: dict, enc_key: bytes, mac_key: bytes) -> dict | None:
    try:
        nonce = base64.b64decode(pacote["nonce"])
        cifrado = base64.b64decode(pacote["ct"])
        tag = base64.b64decode(pacote["tag"])
    except Exception:
        return None
    esperado = hmac.new(mac_key, nonce + cifrado, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, esperado):
        return None
    stream = _keystream_sha256(enc_key, nonce, len(cifrado))
    plano = bytes(a ^ b for a, b in zip(cifrado, stream))
    try:
        obj = json.loads(plano.decode("utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _ler_cofre_bruto(vault_path=None) -> dict:
    alvo = Path(vault_path) if vault_path else VAULT_PATH
    if not alvo.is_file():
        return {}
    try:
        dados = json.loads(alvo.read_text("utf-8"))
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError):
        return {}


def cofre_tem_senha(vault_path=None) -> bool:
    bruto = _ler_cofre_bruto(vault_path)
    return bool(bruto.get("protegido_por_senha") and bruto.get("senha_hash") and bruto.get("salt"))


def definir_senha_cofre(senha: str, senha_atual: str = "", vault_path=None) -> dict:
    """Define ou altera a senha mestra do cofre biométrico, re-cifrando embeddings faciais existentes."""
    s = str(senha or "").strip()
    if len(s) < 4:
        return {"ok": False, "mensagem": "A senha do cofre biométrico precisa ter pelo menos 4 caracteres."}

    alvo = Path(vault_path) if vault_path else VAULT_PATH
    alvo.parent.mkdir(parents=True, exist_ok=True)
    bruto = _ler_cofre_bruto(alvo)

    payload_existente = {}
    if bruto.get("payload"):
        if cofre_tem_senha(alvo):
            if not verificar_senha_cofre(senha_atual, vault_path=alvo):
                return {"ok": False, "mensagem": "Senha atual incorreta. Não foi possível alterar a senha do cofre."}
            dec = carregar_perfil_facial_cofre(senha=senha_atual, vault_path=alvo)
            if dec.get("ok"):
                payload_existente = dec.get("dados") or {}
        else:
            dec = carregar_perfil_facial_cofre(senha=None, vault_path=alvo)
            if dec.get("ok"):
                payload_existente = dec.get("dados") or {}

    salt = secrets.token_bytes(16)
    verif, enc_key, mac_key = _derivar_chaves(s, salt)
    novo = {
        "versao": 1,
        "protegido_por_senha": True,
        "salt": base64.b64encode(salt).decode("ascii"),
        "senha_hash": base64.b64encode(verif).decode("ascii"),
        "atualizado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "payload": _cifrar_payload(payload_existente or {"poses": {}, "arquivos": []}, enc_key, mac_key),
    }
    alvo.write_text(json.dumps(novo, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "mensagem": "Senha do cofre biométrico configurada e criptografia aplicada."}


def verificar_senha_cofre(senha: str, vault_path=None) -> bool:
    """Valida a senha mestra em tempo constante (PBKDF2-HMAC-SHA256)."""
    bruto = _ler_cofre_bruto(vault_path)
    if not bruto.get("protegido_por_senha"):
        return True
    s = str(senha or "").strip()
    if not s:
        return False
    try:
        salt = base64.b64decode(bruto["salt"])
        esperado = base64.b64decode(bruto["senha_hash"])
    except Exception:
        return False
    verif, _, _ = _derivar_chaves(s, salt)
    return hmac.compare_digest(verif, esperado)


def salvar_perfil_facial_cofre(embeddings_poses: dict, senha: str = "", arquivos=None, vault_path=None) -> dict:
    """Grava embeddings multi-ângulo (frontal, esquerda, direita, cima) cifrados no cofre biométrico."""
    alvo = Path(vault_path) if vault_path else VAULT_PATH
    alvo.parent.mkdir(parents=True, exist_ok=True)
    bruto = _ler_cofre_bruto(alvo)
    tem_senha = bool(bruto.get("protegido_por_senha") and bruto.get("salt") and bruto.get("senha_hash"))

    if tem_senha:
        if not verificar_senha_cofre(senha, vault_path=alvo):
            return {"ok": False, "mensagem": "Senha do cofre biométrico incorreta."}
        salt = base64.b64decode(bruto["salt"])
        _, enc_key, mac_key = _derivar_chaves(str(senha).strip(), salt)
        senha_hash = bruto["senha_hash"]
    else:
        salt = base64.b64decode(bruto["salt"]) if bruto.get("salt") else secrets.token_bytes(16)
        segredo = str(senha).strip() if str(senha or "").strip() else _chave_maquina()
        verif, enc_key, mac_key = _derivar_chaves(segredo, salt)
        tem_senha = bool(str(senha or "").strip())
        senha_hash = base64.b64encode(verif).decode("ascii") if tem_senha else ""

    dados = {
        "poses": {str(k): [float(x) for x in v] for k, v in (embeddings_poses or {}).items() if v},
        "arquivos": [str(a) for a in (arquivos or [])],
        "atualizado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
    }
    pacote = {
        "versao": 1,
        "protegido_por_senha": tem_senha,
        "salt": base64.b64encode(salt).decode("ascii"),
        "senha_hash": senha_hash,
        "atualizado_em": dados["atualizado_em"],
        "payload": _cifrar_payload(dados, enc_key, mac_key),
    }
    alvo.write_text(json.dumps(pacote, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "poses": list(dados["poses"].keys()),
        "protegido_por_senha": tem_senha,
        "caminho": str(alvo),
    }


def carregar_perfil_facial_cofre(senha: str = "", vault_path=None) -> dict:
    """Decifra e retorna os embeddings faciais multi-ângulo do cofre biométrico."""
    alvo = Path(vault_path) if vault_path else VAULT_PATH
    bruto = _ler_cofre_bruto(alvo)
    if not bruto or not bruto.get("payload"):
        return {"ok": False, "poses": {}, "mensagem": "Cofre biométrico ainda não possui cadastro facial."}

    tem_senha = bool(bruto.get("protegido_por_senha"))
    try:
        salt = base64.b64decode(bruto["salt"])
    except Exception:
        return {"ok": False, "poses": {}, "mensagem": "Cofre biométrico corrompido."}

    if tem_senha:
        if not verificar_senha_cofre(senha, vault_path=alvo):
            return {"ok": False, "poses": {}, "mensagem": "Senha do cofre biométrico inválida."}
        _, enc_key, mac_key = _derivar_chaves(str(senha).strip(), salt)
    else:
        _, enc_key, mac_key = _derivar_chaves(_chave_maquina(), salt)

    dados = _decifrar_payload(bruto["payload"], enc_key, mac_key)
    if not dados:
        return {"ok": False, "poses": {}, "mensagem": "Falha de integridade ao decifrar cofre biométrico."}
    return {"ok": True, "dados": dados, "poses": dados.get("poses") or {}, "protegido_por_senha": tem_senha}


def autorizar_acesso_cofre(
    senha: str = "",
    pcm_voz: bytes | None = None,
    exigir_voz: bool = True,
    exigir_senha: bool = True,
    vault_path=None,
    prefs_path=None,
    voice_profile_path=None,
) -> dict:
    """Gate duplo obrigatório: valida VOZ primeiro e SENHA do cofre em seguida antes de liberar dados faciais."""
    if exigir_voz:
        from core.voice_auth import verificar_pcm_dono, voz_cadastrada

        if voz_cadastrada(voice_profile_path):
            if pcm_voz is None:
                return {
                    "autorizado": False,
                    "etapa_falha": "voz",
                    "mensagem": "Validação de voz obrigatória primeiro para acessar o cofre biométrico.",
                }
            res_voz = verificar_pcm_dono(
                pcm_voz,
                prefs_path=prefs_path,
                profile_path=voice_profile_path,
                forcar=True,
            )
            if not res_voz.get("autorizado"):
                return {
                    "autorizado": False,
                    "etapa_falha": "voz",
                    "score_voz": res_voz.get("score", 0.0),
                    "mensagem": res_voz.get("motivo") or "Acesso ao cofre negado na verificação de voz.",
                }

    if exigir_senha and cofre_tem_senha(vault_path):
        if not verificar_senha_cofre(senha, vault_path=vault_path):
            return {
                "autorizado": False,
                "etapa_falha": "senha",
                "mensagem": "Senha do cofre biométrico inválida.",
            }

    return {"autorizado": True, "etapa_falha": "", "mensagem": "Acesso ao cofre biométrico autorizado."}

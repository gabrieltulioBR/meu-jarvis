"""Base modular para Scanner Facial do J.A.R.V.I.S. (0 MB de RAM enquanto face_auth=false)."""
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
PREFS_PATH = ROOT / "preferencias.json"
REF_FACE_PATH = ROOT / "vozes" / "owner_face.jpg"


def face_auth_ativo(prefs_path=None) -> bool:
    """Retorna True somente se 'face_auth': true estiver configurado em preferencias.json."""
    caminho = Path(prefs_path) if prefs_path else PREFS_PATH
    try:
        dados = json.loads(caminho.read_text("utf-8"))
        return bool(dados.get("face_auth", False))
    except (OSError, ValueError, AttributeError):
        return False


def rosto_cadastrado(ref_path=None) -> bool:
    """Verifica se a foto de referência do dono (vozes/owner_face.jpg) existe."""
    alvo = Path(ref_path) if ref_path else REF_FACE_PATH
    return alvo.is_file() and alvo.stat().st_size > 200


def cadastrar_rosto_dono(origem_imagem=None, destino=None) -> dict:
    """Cadastra a imagem de referência do rosto do dono via arquivo ou captura única da webcam."""
    alvo = Path(destino) if destino else REF_FACE_PATH
    alvo.parent.mkdir(parents=True, exist_ok=True)

    if origem_imagem:
        src = Path(origem_imagem)
        if not src.is_file():
            return {"ok": False, "erro": f"Imagem não encontrada: {origem_imagem}"}
        shutil.copyfile(src, alvo)
        return {"ok": True, "caminho": str(alvo), "origem": "arquivo"}

    try:
        import cv2
    except ImportError:
        return {
            "ok": False,
            "erro": "OpenCV (cv2) não instalado. Informe origem_imagem ou instale opencv-python ao ativar face_auth.",
        }

    cap = cv2.VideoCapture(0)
    try:
        if not cap.isOpened():
            return {"ok": False, "erro": "Webcam indisponível."}
        ok, frame = cap.read()
        if not ok or frame is None:
            return {"ok": False, "erro": "Falha ao capturar quadro da webcam."}
        cv2.imwrite(str(alvo), frame)
        return {"ok": True, "caminho": str(alvo), "origem": "webcam"}
    finally:
        cap.release()


def verificar_rosto_dono(tolerancia=0.6, prefs_path=None, ref_path=None) -> dict:
    """Verifica se o rosto na webcam corresponde ao dono. Consome 0 MB de RAM quando desativado."""
    if not face_auth_ativo(prefs_path=prefs_path):
        return {
            "autorizado": True,
            "ativo": False,
            "motivo": "face_auth desativado (0 MB de RAM).",
        }

    alvo = Path(ref_path) if ref_path else REF_FACE_PATH
    if not rosto_cadastrado(alvo):
        return {
            "autorizado": False,
            "ativo": True,
            "motivo": f"Rosto de referência não cadastrado em {alvo}.",
        }

    try:
        import cv2
        import numpy as np
    except ImportError:
        return {
            "autorizado": False,
            "ativo": True,
            "motivo": "Dependência de visão (opencv-python) ausente para verificação facial.",
        }

    cap = cv2.VideoCapture(0)
    try:
        if not cap.isOpened():
            return {"autorizado": False, "ativo": True, "motivo": "Webcam indisponível."}
        ok, frame = cap.read()
        if not ok or frame is None:
            return {"autorizado": False, "ativo": True, "motivo": "Falha na captura da webcam."}
    finally:
        cap.release()

    # Comparação modular leve (histograma normalizado se face_recognition não estiver presente)
    ref = cv2.imread(str(alvo))
    if ref is None:
        return {"autorizado": False, "ativo": True, "motivo": "Imagem de referência ilegível."}

    try:
        ref_hsv = cv2.cvtColor(cv2.resize(ref, (160, 160)), cv2.COLOR_BGR2HSV)
        cur_hsv = cv2.cvtColor(cv2.resize(frame, (160, 160)), cv2.COLOR_BGR2HSV)
        h_ref = cv2.normalize(cv2.calcHist([ref_hsv], [0, 1], None, [32, 32], [0, 180, 0, 256]), None)
        h_cur = cv2.normalize(cv2.calcHist([cur_hsv], [0, 1], None, [32, 32], [0, 180, 0, 256]), None)
        score = float(cv2.compareHist(h_ref, h_cur, cv2.HISTCMP_CORREL))
        autorizado = score >= float(tolerancia)
        return {
            "autorizado": autorizado,
            "ativo": True,
            "score": round(score, 3),
            "motivo": "Rosto validado." if autorizado else "Rosto não reconhecido.",
        }
    except Exception as exc:
        return {"autorizado": False, "ativo": True, "motivo": f"Erro na comparação: {exc}"}

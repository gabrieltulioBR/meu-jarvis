"""Scanner Facial e Protocolo de Segurança sob demanda (0 MB de RAM e câmera 100% desligada quando ocioso)."""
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


def cadastrar_rosto_dono(origem_imagem=None, destino=None, camera_index=0) -> dict:
    """Cadastra o rosto do dono via arquivo ou captura única sob demanda da webcam (fecha câmera ao terminar)."""
    alvo = Path(destino) if destino else REF_FACE_PATH
    alvo.parent.mkdir(parents=True, exist_ok=True)

    if origem_imagem:
        src = Path(origem_imagem)
        if not src.is_file():
            return {"ok": False, "erro": f"Imagem não encontrada: {origem_imagem}"}
        shutil.copyfile(src, alvo)
        return {"ok": True, "caminho": str(alvo), "origem": "arquivo", "mensagem": "Rosto de referência cadastrado com sucesso."}

    # 1) Usa OpenCV 5.1 já presente no worker Python 3.12 (.piper) sem carregar nada no .venv
    try:
        from core.ai_worker import capturar_rosto_worker, garantir_modelos_faciais_worker, worker_disponivel
        from core.connectivity import esta_online

        if worker_disponivel():
            if esta_online():
                garantir_modelos_faciais_worker(baixar=True)
            res = capturar_rosto_worker(alvo, camera_index=camera_index)
            if res.get("ok"):
                return {
                    "ok": True,
                    "caminho": str(alvo),
                    "origem": "webcam_worker",
                    "mensagem": "Rosto cadastrado com sucesso pela webcam, senhor. Câmera encerrada.",
                }
            if res.get("erro"):
                return {"ok": False, "erro": res["erro"], "mensagem": f"Não consegui capturar seu rosto: {res['erro']}"}
    except Exception:
        pass

    # 2) Fallback local caso cv2 esteja no .venv
    try:
        import cv2
    except ImportError:
        return {
            "ok": False,
            "erro": "OpenCV (cv2) indisponível.",
            "mensagem": "Não encontrei o módulo de câmera (OpenCV) para cadastrar seu rosto.",
        }

    cap = cv2.VideoCapture(int(camera_index))
    try:
        if not cap.isOpened():
            return {"ok": False, "erro": "Webcam indisponível.", "mensagem": "A webcam está indisponível ou em uso por outro app."}
        ok, frame = cap.read()
        if not ok or frame is None:
            return {"ok": False, "erro": "Falha ao capturar quadro da webcam.", "mensagem": "Falha ao capturar imagem da webcam."}
        cv2.imwrite(str(alvo), frame)
        return {"ok": True, "caminho": str(alvo), "origem": "webcam", "mensagem": "Rosto cadastrado com sucesso, senhor. Câmera encerrada."}
    finally:
        cap.release()


def verificar_rosto_dono(tolerancia=0.62, prefs_path=None, ref_path=None, probe_path="", probe_paths=None, forcar=False, camera_index=0, baixar_modelos=True) -> dict:
    """Verifica o rosto na webcam sob demanda. Consome 0 MB de RAM quando desativado (salvo se forcar=True)."""
    ativo = face_auth_ativo(prefs_path=prefs_path)
    if not forcar and not ativo:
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
            "motivo": "Rosto de referência ainda não cadastrado. Diga 'cadastrar meu rosto' olhando para a câmera.",
        }

    # 1) Delega ao worker Python 3.12 (.piper) com OpenCV 5.1 (câmera abre e fecha apenas durante a checagem)
    try:
        from core.ai_worker import garantir_modelos_faciais_worker, verificar_rosto_worker, worker_disponivel
        from core.connectivity import esta_online

        if worker_disponivel():
            if baixar_modelos and not probe_path and not probe_paths and esta_online():
                garantir_modelos_faciais_worker(baixar=True)
            res = verificar_rosto_worker(
                alvo, probe_path=probe_path, probe_paths=probe_paths, tolerancia=tolerancia, camera_index=camera_index
            )
            return {
                "autorizado": bool(res.get("autorizado")),
                "ativo": True,
                "score": res.get("score", 0.0),
                "engine": res.get("engine", "opencv_worker"),
                "motivo": res.get("motivo") or ("Rosto validado." if res.get("autorizado") else "Rosto não reconhecido."),
            }
    except Exception:
        pass

    return {
        "autorizado": False,
        "ativo": True,
        "motivo": "Worker de visão facial indisponível no momento.",
    }


def executar_protocolo_seguranca(on_status=None, tolerancia=0.62, prefs_path=None, ref_path=None, probe_path="", probe_paths=None) -> dict:
    """Protocolo de segurança sob demanda: anuncia, abre webcam apenas para checagem, fecha e libera/bloqueia."""
    if callable(on_status):
        try:
            on_status("Protocolo de segurança ativo • Verificando câmera…")
        except Exception:
            pass

    res = verificar_rosto_dono(
        tolerancia=tolerancia,
        prefs_path=prefs_path,
        ref_path=ref_path,
        probe_path=probe_path,
        probe_paths=probe_paths,
        forcar=True,
    )

    if callable(on_status):
        try:
            on_status("")
        except Exception:
            pass

    if res.get("autorizado"):
        return {
            "ok": True,
            "autorizado": True,
            "score": res.get("score", 1.0),
            "engine": res.get("engine", ""),
            "mensagem": "Protocolo de segurança concluído. Identidade confirmada, senhor. Comandos liberados.",
        }
    return {
        "ok": False,
        "autorizado": False,
        "score": res.get("score", 0.0),
        "engine": res.get("engine", ""),
        "mensagem": f"Protocolo de segurança bloqueado: {res.get('motivo', 'rosto não reconhecido.')}",
    }

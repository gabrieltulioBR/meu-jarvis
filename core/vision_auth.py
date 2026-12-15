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


def status_perfil_facial(ref_path=None, prefs_path=None, vault_path=None) -> dict:
    """Retorna resumo leve do perfil facial persistido em disco (0 MB extra)."""
    from datetime import datetime
    from core.biometric_vault import cofre_tem_senha

    alvo = Path(ref_path) if ref_path else REF_FACE_PATH
    cad = rosto_cadastrado(alvo)
    atualizado = ""
    if cad:
        try:
            atualizado = datetime.fromtimestamp(alvo.stat().st_mtime).strftime("%d/%m/%Y %H:%M")
        except OSError:
            atualizado = ""
    return {
        "cadastrado": cad,
        "ativo": face_auth_ativo(prefs_path=prefs_path),
        "protegido_por_senha": bool(cofre_tem_senha(vault_path)),
        "atualizado_em": atualizado,
    }


def cadastrar_rosto_dono(
    origem_imagem=None,
    destino=None,
    camera_index=0,
    senha_cofre="",
    pcm_voz=None,
    exigir_voz=False,
    vault_path=None,
) -> dict:
    """Cadastra Face ID multi-ângulo (frente/esquerda/direita/cima) protegido por voz + senha no cofre criptografado."""
    alvo = Path(destino) if destino else REF_FACE_PATH
    alvo.parent.mkdir(parents=True, exist_ok=True)

    if origem_imagem:
        src = Path(origem_imagem)
        if not src.is_file():
            return {"ok": False, "erro": f"Imagem não encontrada: {origem_imagem}"}
        shutil.copyfile(src, alvo)
        return {"ok": True, "caminho": str(alvo), "origem": "arquivo", "mensagem": "Rosto de referência cadastrado com sucesso."}

    from core.biometric_vault import autorizar_acesso_cofre, cofre_tem_senha, salvar_perfil_facial_cofre

    if exigir_voz or cofre_tem_senha(vault_path):
        auth = autorizar_acesso_cofre(
            senha=senha_cofre,
            pcm_voz=pcm_voz,
            exigir_voz=bool(exigir_voz),
            exigir_senha=True,
            vault_path=vault_path,
        )
        if not auth.get("autorizado"):
            return {"ok": False, "erro": auth["mensagem"], "mensagem": auth["mensagem"]}

    # 1) Abre pop-up Face ID multi-ângulo (4 poses) no worker Python 3.12 (.piper) e fecha a câmera ao concluir
    try:
        from core.ai_worker import garantir_modelos_faciais_worker, scanner_facial_vivo_worker, worker_disponivel
        from core.connectivity import esta_online

        if worker_disponivel():
            if esta_online():
                garantir_modelos_faciais_worker(baixar=True)
            res = scanner_facial_vivo_worker(
                modo="cadastrar",
                output_path=alvo,
                camera_index=camera_index,
                multi_angulo=True,
            )
            if res.get("ok"):
                emb_poses = res.get("embeddings_poses") or {}
                if emb_poses:
                    salvar_perfil_facial_cofre(
                        emb_poses,
                        senha=senha_cofre,
                        arquivos=[str(alvo)],
                        vault_path=vault_path,
                    )
                qtd_poses = len(emb_poses) or len(res.get("poses_concluidas") or [])
                return {
                    "ok": True,
                    "caminho": str(alvo),
                    "poses": list(emb_poses.keys()),
                    "origem": "webcam_hud_worker",
                    "mensagem": f"Face ID cadastrado com sucesso ({qtd_poses} ângulos salvos no cofre protegido), senhor. Câmera encerrada.",
                }
            if res.get("motivo"):
                return {"ok": False, "erro": res["motivo"], "mensagem": f"Não consegui cadastrar seu rosto: {res['motivo']}"}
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


def verificar_rosto_dono(
    tolerancia=0.62,
    prefs_path=None,
    ref_path=None,
    probe_path="",
    probe_paths=None,
    forcar=False,
    camera_index=0,
    baixar_modelos=True,
    senha_cofre="",
    pcm_voz=None,
    exigir_voz_cofre=False,
    vault_path=None,
) -> dict:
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
            if not probe_path and not probe_paths:
                from core.biometric_vault import autorizar_acesso_cofre, carregar_perfil_facial_cofre, cofre_tem_senha

                poses_ref = {}
                if exigir_voz_cofre:
                    auth = autorizar_acesso_cofre(
                        senha=senha_cofre,
                        pcm_voz=pcm_voz,
                        exigir_voz=True,
                        exigir_senha=True,
                        vault_path=vault_path,
                    )
                    if not auth.get("autorizado"):
                        return {"autorizado": False, "ativo": True, "score": 0.0, "motivo": auth["mensagem"]}
                    cofre = carregar_perfil_facial_cofre(senha=senha_cofre, vault_path=vault_path)
                    poses_ref = cofre.get("poses") if cofre.get("ok") else {}
                elif cofre_tem_senha(vault_path):
                    if senha_cofre:
                        auth = autorizar_acesso_cofre(
                            senha=senha_cofre,
                            pcm_voz=pcm_voz,
                            exigir_voz=False,
                            exigir_senha=True,
                            vault_path=vault_path,
                        )
                        if not auth.get("autorizado"):
                            return {"autorizado": False, "ativo": True, "score": 0.0, "motivo": auth["mensagem"]}
                        cofre = carregar_perfil_facial_cofre(senha=senha_cofre, vault_path=vault_path)
                        poses_ref = cofre.get("poses") if cofre.get("ok") else {}
                    # Sem senha digitada durante verificação rápida: ainda compara via YuNet+SFace contra owner_face.jpg salvo
                else:
                    cofre = carregar_perfil_facial_cofre(senha="", vault_path=vault_path)
                    poses_ref = cofre.get("poses") if cofre.get("ok") else {}
                if baixar_modelos and esta_online():
                    garantir_modelos_faciais_worker(baixar=True)
                from core.ai_worker import scanner_facial_vivo_worker

                res = scanner_facial_vivo_worker(
                    modo="verificar",
                    ref_path=alvo,
                    camera_index=camera_index,
                    embeddings_ref_poses=poses_ref,
                )
                # Aprendizado adaptativo facial: quando aprovado com alta confiança e cofre acessível, guarda nova variação
                if res.get("autorizado") and float(res.get("score") or 0.0) >= 0.42 and res.get("embedding_capturado"):
                    if not cofre_tem_senha(vault_path) or senha_cofre:
                        try:
                            from core.biometric_vault import salvar_perfil_facial_cofre

                            novas = dict(poses_ref)
                            novas[f"adapt_{len(novas) % 4}"] = res["embedding_capturado"]
                            salvar_perfil_facial_cofre(novas, senha=senha_cofre, arquivos=[str(alvo)], vault_path=vault_path)
                        except Exception:
                            pass
            else:
                res = verificar_rosto_worker(
                    alvo, probe_path=probe_path, probe_paths=probe_paths, tolerancia=tolerancia, camera_index=camera_index
                )
            return {
                "autorizado": bool(res.get("autorizado")),
                "ativo": True,
                "diferenca_detectada": bool(res.get("diferenca_detectada")),
                "precisa_confirmacao": bool(res.get("precisa_confirmacao")),
                "status": res.get("status", "aprovado" if res.get("autorizado") else "negado"),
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


def executar_protocolo_seguranca(on_status=None, tolerancia=0.62, prefs_path=None, ref_path=None, probe_path="", probe_paths=None, senha_cofre="") -> dict:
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
        senha_cofre=senha_cofre,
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
            "diferenca_detectada": False,
            "score": res.get("score", 1.0),
            "engine": res.get("engine", ""),
            "mensagem": "Protocolo de segurança concluído. Identidade confirmada, senhor. Comandos liberados.",
        }
    if res.get("diferenca_detectada"):
        return {
            "ok": False,
            "autorizado": False,
            "diferenca_detectada": True,
            "precisa_confirmacao": True,
            "score": res.get("score", 0.0),
            "engine": res.get("engine", ""),
            "mensagem": res.get("motivo"),
        }
    return {
        "ok": False,
        "autorizado": False,
        "diferenca_detectada": False,
        "score": res.get("score", 0.0),
        "engine": res.get("engine", ""),
        "mensagem": f"Protocolo de segurança bloqueado: {res.get('motivo', 'rosto não reconhecido.')}",
    }

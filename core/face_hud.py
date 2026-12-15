"""Pop-up visual ao vivo da câmera com HUD holográfico J.A.R.V.I.S. (YuNet 5-landmarks + SFace ONNX)."""
import math
import os
from pathlib import Path
import time

POSES_CADASTRO_FACE_ID = (
    ("frontal", "1/4 OLHE RETO E FIQUE PARADO"),
    ("esquerda", "2/4 VIRE A CABECA PARA A ESQUERDA"),
    ("direita", "3/4 VIRE A CABECA PARA A DIREITA"),
    ("cima", "4/4 INCLINE A CABECA PARA CIMA"),
)


def estimar_pose_cabeca(face_row) -> dict:
    """Estima pose 3D aproximada (yaw/pitch) a partir dos 5 landmarks do YuNet (olhos, nariz, boca)."""
    if face_row is None or len(face_row) < 14:
        return {"pose": "desconhecida", "yaw": 0.0, "pitch": 0.5}
    ox_d, oy_d = float(face_row[4]), float(face_row[5])
    ox_e, oy_e = float(face_row[6]), float(face_row[7])
    nx, ny = float(face_row[8]), float(face_row[9])
    by_d, by_e = float(face_row[11]), float(face_row[13])

    dist_olhos = max(abs(ox_e - ox_d), 1.0)
    olhos_x = (ox_d + ox_e) * 0.5
    olhos_y = (oy_d + oy_e) * 0.5
    boca_y = (by_d + by_e) * 0.5

    yaw = (nx - olhos_x) / dist_olhos
    pitch = (ny - olhos_y) / max(boca_y - olhos_y, 1.0)

    if yaw < -0.15:
        pose = "esquerda"
    elif yaw > 0.15:
        pose = "direita"
    elif pitch < 0.43:
        pose = "cima"
    else:
        pose = "frontal"
    return {"pose": pose, "yaw": round(yaw, 3), "pitch": round(pitch, 3)}


def desenhar_hud_holograma(frame_bgr, face_row=None, progresso=0.0, score=None, status="ESCANEANDO...", aprovado=None, poses_concluidas=None):
    """Desenha overlay holográfico ciano/azul/esmeralda/carmesim (cantos, laser de varredura, bbox e 5 landmarks)."""
    import cv2
    import numpy as np

    canvas = frame_bgr.copy()
    h, w = canvas.shape[:2]

    # Paleta BGR do J.A.R.V.I.S.
    ciano = (238, 211, 34)      # #22d3ee
    azul = (255, 140, 99)       # #638cff
    verde = (153, 211, 52)      # #34d399
    vermelho = (133, 113, 251)  # #fb7185
    cor_principal = verde if aprovado is True else (vermelho if aprovado is False else ciano)

    # Leve tonalidade azulada translúcida para efeito HUD
    tinta = np.zeros_like(canvas)
    tinta[:] = (45, 22, 10)
    cv2.addWeighted(tinta, 0.16, canvas, 0.84, 0, canvas)

    # Faixa superior e inferior translúcidas
    overlay = canvas.copy()
    cv2.rectangle(overlay, (0, 0), (w, 42), (24, 15, 10), -1)
    cv2.rectangle(overlay, (0, h - 54), (w, h), (24, 15, 10), -1)
    cv2.addWeighted(overlay, 0.72, canvas, 0.28, 0, canvas)

    # Cantoneiras holográficas na moldura
    m, tam = 14, 26
    for (x, y, dx, dy) in (
        (m, 50, 1, 1),
        (w - m, 50, -1, 1),
        (m, h - 62, 1, -1),
        (w - m, h - 62, -1, -1),
    ):
        cv2.line(canvas, (x, y), (x + dx * tam, y), cor_principal, 2, cv2.LINE_AA)
        cv2.line(canvas, (x, y), (x, y + dy * tam), cor_principal, 2, cv2.LINE_AA)

    # Linha de varredura animada (laser holográfico)
    if aprovado is None:
        scan_y = int(54 + (h - 120) * (float(progresso) % 1.0))
        cv2.line(canvas, (20, scan_y), (w - 20, scan_y), azul, 2, cv2.LINE_AA)

    # Caixa de detecção facial + 5 landmarks YuNet + malha biométrica
    if face_row is not None and len(face_row) >= 4:
        fx, fy, fw, fh = [int(v) for v in face_row[:4]]
        x1, y1 = max(6, fx), max(46, fy)
        x2, y2 = min(w - 6, fx + fw), min(h - 58, fy + fh)
        c_len = max(14, min(fw, fh) // 5)
        for (px, py, dx, dy) in (
            (x1, y1, 1, 1),
            (x2, y1, -1, 1),
            (x1, y2, 1, -1),
            (x2, y2, -1, -1),
        ):
            cv2.line(canvas, (px, py), (px + dx * c_len, py), cor_principal, 2, cv2.LINE_AA)
            cv2.line(canvas, (px, py), (px, py + dy * c_len), cor_principal, 2, cv2.LINE_AA)

        # 5 landmarks YuNet: olho dir, olho esq, nariz, boca dir, boca esq
        if len(face_row) >= 14:
            pts = [(int(face_row[4 + i * 2]), int(face_row[5 + i * 2])) for i in range(5)]
            # Malha holográfica ligando os pontos biométricos
            pares = ((0, 1), (0, 2), (1, 2), (2, 3), (2, 4), (3, 4))
            for a, b in pares:
                cv2.line(canvas, pts[a], pts[b], azul, 1, cv2.LINE_AA)
            for pt in pts:
                cv2.circle(canvas, pt, 3, cor_principal, -1, cv2.LINE_AA)
                cv2.circle(canvas, pt, 6, azul, 1, cv2.LINE_AA)

    # Anel radial estilo Apple Face ID / Roblox ao redor do rosto (36 segmentos)
    cx, cy = w // 2, h // 2 - 4
    raio = min(w, h) // 3
    if face_row is not None and len(face_row) >= 4:
        fx, fy, fw, fh = [int(v) for v in face_row[:4]]
        cx = max(raio + 10, min(w - raio - 10, fx + fw // 2))
        cy = max(raio + 48, min(h - raio - 58, fy + fh // 2))
        raio = max(58, min(min(w, h) // 2 - 58, int(max(fw, fh) * 0.68)))
    total_ticks = 36
    frac_anel = (len(poses_concluidas) / 4.0) if poses_concluidas is not None else max(0.0, min(1.0, float(progresso)))
    ativos_ticks = int(round(total_ticks * frac_anel))
    for i in range(total_ticks):
        ang = -math.pi / 2.0 + (2.0 * math.pi * i / total_ticks)
        r_in = raio - 8
        r_out = raio + (4 if i < ativos_ticks else 0)
        p1 = (int(cx + r_in * math.cos(ang)), int(cy + r_in * math.sin(ang)))
        p2 = (int(cx + r_out * math.cos(ang)), int(cy + r_out * math.sin(ang)))
        cor_tick = verde if (i < ativos_ticks and aprovado is not False) else (vermelho if aprovado is False else (85, 75, 65))
        cv2.line(canvas, p1, p2, cor_tick, 2, cv2.LINE_AA)

    # Cabeçalho superior
    cv2.putText(canvas, "J.A.R.V.I.S. // FACE ID BIOMETRICO", (16, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.56, cor_principal, 1, cv2.LINE_AA)

    # Barra de progresso / correspondência no rodapé
    barra_x1, barra_x2 = 16, w - 16
    barra_y = h - 18
    cv2.rectangle(canvas, (barra_x1, barra_y - 6), (barra_x2, barra_y + 4), (70, 60, 50), 1)
    frac = max(0.0, min(1.0, float(score if score is not None else progresso)))
    fill_x = barra_x1 + int((barra_x2 - barra_x1) * frac)
    cv2.rectangle(canvas, (barra_x1 + 1, barra_y - 5), (max(barra_x1 + 2, fill_x), barra_y + 3), cor_principal, -1)

    rotulo_status = str(status or "ESCANEANDO...")
    if score is not None:
        rotulo_status = f"{rotulo_status}  |  MATCH {int(round(max(0.0, min(1.0, float(score))) * 100))}%"
    cv2.putText(canvas, rotulo_status[:58], (16, h - 32), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (240, 245, 255), 1, cv2.LINE_AA)
    return canvas


def _carregar_modelos_cv2(yunet_path, sface_path):
    import cv2

    det = None
    rec = None
    if yunet_path and Path(yunet_path).is_file() and hasattr(cv2, "FaceDetectorYN"):
        try:
            det = cv2.FaceDetectorYN.create(str(yunet_path), "", (320, 320), 0.6, 0.3, 5000)
        except Exception:
            det = None
    if sface_path and Path(sface_path).is_file() and hasattr(cv2, "FaceRecognizerSF"):
        try:
            rec = cv2.FaceRecognizerSF.create(str(sface_path), "")
        except Exception:
            rec = None
    return det, rec


def _detectar_melhor_rosto(det, frame_bgr):
    if det is None or frame_bgr is None:
        return None
    try:
        h, w = frame_bgr.shape[:2]
        det.setInputSize((w, h))
        _, faces = det.detect(frame_bgr)
        if faces is None or len(faces) == 0:
            return None
        # Seleciona o rosto de maior área
        return max(faces, key=lambda r: float(r[2]) * float(r[3]))
    except Exception:
        return None


def executar_scanner_visual_webcam(
    modo="verificar",
    ref_path="",
    output_path="",
    yunet_path="",
    sface_path="",
    duracao_s=7.5,
    tolerancia_sface=0.363,
    tolerancia_sface_confirmar=0.26,
    tolerancia_portrait=0.65,
    camera_index=0,
    headless=False,
    comparador_fallback=None,
    multi_angulo=True,
    embeddings_ref_poses=None,
) -> dict:
    """Abre pop-up estilo Apple Face ID / Roblox com captura multi-ângulo e prova de vida, fechando câmera no finally."""
    import cv2
    import numpy as np

    sem_janela = bool(headless) or os.getenv("JARVIS_NO_CAMERA_UI") == "1"
    det, rec = _carregar_modelos_cv2(yunet_path, sface_path)

    ref_bgr = None
    refs_sface = []
    if isinstance(embeddings_ref_poses, dict):
        for vec in embeddings_ref_poses.values():
            if isinstance(vec, list) and len(vec) >= 64:
                refs_sface.append(np.asarray(vec, dtype=np.float32).reshape(1, -1))
    if modo == "verificar":
        if ref_path and os.path.isfile(ref_path):
            ref_bgr = cv2.imread(ref_path)
            if ref_bgr is not None and det is not None and rec is not None:
                ref_face = _detectar_melhor_rosto(det, ref_bgr)
                if ref_face is not None:
                    try:
                        refs_sface.append(rec.feature(rec.alignCrop(ref_bgr, ref_face)))
                    except Exception:
                        pass
        if ref_bgr is None and not refs_sface:
            return {"ok": False, "autorizado": False, "motivo": "Rosto de referência não cadastrado."}

    backend = getattr(cv2, "CAP_DSHOW", 0)
    cap = cv2.VideoCapture(int(camera_index), backend)
    if not cap.isOpened():
        cap.release()
        cap = cv2.VideoCapture(int(camera_index))

    win_name = "J.A.R.V.I.S. - Scanner Facial"
    try:
        if not cap.isOpened():
            return {"ok": False, "autorizado": False, "motivo": "Webcam indisponível ou em uso por outro aplicativo."}

        if not sem_janela:
            cv2.namedWindow(win_name, cv2.WINDOW_NORMAL)
            cv2.resizeWindow(win_name, 560, 400)
            try:
                cv2.setWindowProperty(win_name, cv2.WND_PROP_TOPMOST, 1)
            except Exception:
                pass

        usar_multi = (modo == "cadastrar") and bool(multi_angulo) and (not sem_janela) and (det is not None)
        dur_efetiva = max(float(duracao_s), 30.0) if usar_multi else max(float(duracao_s), 6.5)
        # Descarta primeiros quadros de auto-exposição escura da webcam (aquecimento rápido)
        for _ in range(4):
            cap.read()
        inicio = time.monotonic()
        melhor_frame = None
        melhor_face = None
        melhor_nitidez = -1.0
        melhor_score = 0.0
        melhor_emb_capturado = None
        engine_usada = "opencv_portrait"
        aprovado_final = False
        diferenca_detectada = False
        ultimo_frame = None
        embeddings_poses = {}
        poses_concluidas = []
        pose_idx = 0
        pose_hits = 0
        yaws_vistos = []
        pitches_vistos = []

        while (time.monotonic() - inicio) < dur_efetiva:
            ok, frame = cap.read()
            if not ok or frame is None:
                time.sleep(0.03)
                continue
            frame = cv2.flip(frame, 1)
            ultimo_frame = frame
            progresso = min(1.0, (time.monotonic() - inicio) / max(0.5, dur_efetiva))
            face_row = _detectar_melhor_rosto(det, frame)
            pose_info = estimar_pose_cabeca(face_row) if face_row is not None else {"pose": "desconhecida", "yaw": 0.0, "pitch": 0.5}

            g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            nitidez = float(cv2.Laplacian(g, cv2.CV_64F).var())
            brilho = float(np.mean(g))

            score_frame = None
            if usar_multi and pose_idx < len(POSES_CADASTRO_FACE_ID):
                alvo_pose, status_txt = POSES_CADASTRO_FACE_ID[pose_idx]
            else:
                alvo_pose = "frontal"
                status_txt = "CADASTRO FACIAL - OLHE PARA A CAMERA" if modo == "cadastrar" else "MOVA LEVEMENTE A CABECA PARA VALIDAR..."

            if brilho < 18.0:
                status_txt = "CAMERA ESCURA OU TAMPADA"
                pose_hits = 0
            elif face_row is not None or det is None:
                if face_row is not None:
                    yaws_vistos.append(pose_info["yaw"])
                    pitches_vistos.append(pose_info["pitch"])
                if nitidez > melhor_nitidez:
                    melhor_nitidez = nitidez
                    melhor_frame = frame.copy()
                    melhor_face = face_row

                if modo == "verificar":
                    liveness_ok = sem_janela or (
                        len(yaws_vistos) >= 5
                        and (
                            (max(yaws_vistos) - min(yaws_vistos)) >= 0.055
                            or (max(pitches_vistos) - min(pitches_vistos)) >= 0.045
                        )
                    )
                    if refs_sface and face_row is not None and rec is not None:
                        try:
                            emb_cur = rec.feature(rec.alignCrop(frame, face_row))
                            sc = max(
                                float(rec.match(ref_e, emb_cur, cv2.FaceRecognizerSF_FR_COSINE))
                                for ref_e in refs_sface
                            )
                            score_frame = sc
                            engine_usada = "opencv_sface_multi" if len(refs_sface) > 1 else "opencv_sface"
                            if sc > melhor_score:
                                melhor_score = sc
                                melhor_emb_capturado = [round(float(x), 6) for x in emb_cur.flatten().tolist()]
                            if sc >= float(tolerancia_sface) and liveness_ok and progresso >= 0.16:
                                aprovado_final = True
                                break
                        except Exception:
                            pass
                    elif callable(comparador_fallback) and ref_bgr is not None:
                        fb = comparador_fallback(ref_bgr, frame, tolerancia=tolerancia_portrait)
                        sc = float(fb.get("score", 0.0))
                        score_frame = sc
                        engine_usada = fb.get("engine", "opencv_portrait")
                        if sc > melhor_score:
                            melhor_score = sc
                        if fb.get("autorizado") and liveness_ok and progresso >= 0.45:
                            aprovado_final = True
                            break
                elif modo == "cadastrar":
                    if usar_multi and face_row is not None:
                        if pose_info["pose"] == alvo_pose and nitidez >= 10.0:
                            pose_hits += 1
                            if pose_hits >= 3:
                                if rec is not None:
                                    try:
                                        emb = rec.feature(rec.alignCrop(frame, face_row)).flatten().tolist()
                                        embeddings_poses[alvo_pose] = [round(float(x), 6) for x in emb]
                                    except Exception:
                                        pass
                                if alvo_pose == "frontal":
                                    melhor_frame = frame.copy()
                                    melhor_face = face_row
                                poses_concluidas.append(alvo_pose)
                                pose_idx += 1
                                pose_hits = 0
                                if pose_idx >= len(POSES_CADASTRO_FACE_ID):
                                    aprovado_final = True
                                    break
                        else:
                            pose_hits = max(0, pose_hits - 1)
                    elif progresso >= 0.65 and melhor_frame is not None:
                        if rec is not None and melhor_face is not None:
                            try:
                                emb = rec.feature(rec.alignCrop(melhor_frame, melhor_face)).flatten().tolist()
                                embeddings_poses["frontal"] = [round(float(x), 6) for x in emb]
                            except Exception:
                                pass
                        aprovado_final = True
                        break

            if not sem_janela:
                hud = desenhar_hud_holograma(
                    frame,
                    face_row=face_row,
                    progresso=progresso,
                    score=score_frame,
                    status=status_txt,
                    aprovado=None,
                    poses_concluidas=poses_concluidas if usar_multi else None,
                )
                cv2.imshow(win_name, hud)
                if (cv2.waitKey(25) & 0xFF) == 27:
                    return {"ok": False, "autorizado": False, "motivo": "Scanner cancelado pelo usuário."}

        frame_final = melhor_frame if melhor_frame is not None else ultimo_frame
        if frame_final is None:
            return {"ok": False, "autorizado": False, "motivo": "Nenhum quadro válido capturado da webcam."}

        if modo == "cadastrar":
            if not output_path:
                return {"ok": False, "autorizado": False, "motivo": "Caminho de saída não informado."}
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(output_path, frame_final)
            aprovado_final = os.path.isfile(output_path) and (not usar_multi or len(poses_concluidas) >= 2)
            status_fim = f"FACE ID CADASTRADO ({len(poses_concluidas)}/4 ANGULOS)" if aprovado_final else "CADASTRO INCOMPLETO - TENTE NOVAMENTE"
        else:
            liveness_final = sem_janela or (
                len(yaws_vistos) >= 4
                and (
                    (max(yaws_vistos) - min(yaws_vistos)) >= 0.055
                    or (max(pitches_vistos) - min(pitches_vistos)) >= 0.045
                )
            )
            if not aprovado_final and engine_usada.startswith("opencv_sface"):
                aprovado_final = (melhor_score >= float(tolerancia_sface)) and liveness_final
            elif not aprovado_final and callable(comparador_fallback) and ref_bgr is not None:
                fb = comparador_fallback(ref_bgr, frame_final, tolerancia=tolerancia_portrait)
                melhor_score = max(melhor_score, float(fb.get("score", 0.0)))
                aprovado_final = bool(fb.get("autorizado")) and liveness_final
            if not aprovado_final and not liveness_final and melhor_score >= float(tolerancia_sface):
                status_fim = "PROVA DE VIDA FALHOU - MOVA A CABECA"
            elif not aprovado_final and engine_usada.startswith("opencv_sface") and melhor_score >= float(tolerancia_sface_confirmar):
                diferenca_detectada = True
                status_fim = "ROSTO DIFERENTE DO HABITUAL - CONFIRMAR"
            else:
                status_fim = "IDENTIDADE CONFIRMADA - APROVADO" if aprovado_final else "ROSTO NAO RECONHECIDO - NEGADO"

        if not sem_janela:
            hud_fim = desenhar_hud_holograma(
                frame_final,
                face_row=melhor_face,
                progresso=1.0,
                score=melhor_score if modo == "verificar" else 1.0,
                status=status_fim,
                aprovado=aprovado_final,
                poses_concluidas=poses_concluidas if usar_multi else None,
            )
            cv2.imshow(win_name, hud_fim)
            cv2.waitKey(900)

        if modo == "cadastrar" and aprovado_final:
            motivo_fim = f"Face ID cadastrado com {len(embeddings_poses)} ângulo(s) no cofre biométrico."
        elif aprovado_final:
            motivo_fim = "Rosto validado com prova de vida."
        elif diferenca_detectada:
            pct = int(round(max(0.0, min(1.0, melhor_score)) * 100))
            motivo_fim = (
                f"Percebi uma diferença no seu rosto agora (match {pct}%, iluminação, óculos ou ângulo). "
                "Confirme por voz ou clique em Cadastrar Meu Rosto para atualizar seu perfil facial."
            )
        else:
            motivo_fim = "Rosto não reconhecido ou prova de vida insuficiente."
        return {
            "ok": bool(aprovado_final),
            "autorizado": bool(aprovado_final),
            "diferenca_detectada": bool(diferenca_detectada),
            "precisa_confirmacao": bool(diferenca_detectada),
            "status": "aprovado" if aprovado_final else ("confirmar" if diferenca_detectada else "negado"),
            "score": round(melhor_score, 3),
            "engine": engine_usada,
            "caminho": output_path if modo == "cadastrar" else "",
            "embeddings_poses": embeddings_poses,
            "embedding_capturado": melhor_emb_capturado if aprovado_final else None,
            "poses_concluidas": poses_concluidas,
            "motivo": motivo_fim,
        }
    finally:
        cap.release()
        if not sem_janela:
            try:
                cv2.destroyAllWindows()
            except Exception:
                pass

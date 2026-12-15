"""Visão HD com Zoom Inteligente e Varredura em Quadrantes (lupa em segundo plano do J.A.R.V.I.S.).

Permite que o J.A.R.V.I.S. amplie qualquer região da tela, janela ativa ou texto específico
com captura nativa 1:1 + upscale LANCZOS + UnsharpMask + RapidOCR, eliminando o erro de
'texto muito pequeno para ler'.
"""
import io
import base64
import unicodedata

from PIL import Image, ImageFilter

from core.tools.vision_uia import (
    _capturar_imagem,
    extrair_texto_ocr,
    obter_janela_real_usuario,
)


def _norm(txt: str) -> str:
    nfd = unicodedata.normalize("NFD", str(txt or "").lower())
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn").strip()


def _img_hd_b64(img: Image.Image, largura_max: int = 1600, quality: int = 90) -> str:
    """Codifica recorte em JPEG de alta nitidez para texto (subsampling=0 evita borrão em letras pequenas)."""
    copia = img.convert("RGB")
    if copia.width > largura_max:
        esc = largura_max / float(copia.width)
        copia = copia.resize((largura_max, max(1, int(copia.height * esc))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    copia.save(buf, format="JPEG", quality=quality, subsampling=0, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _ampliar_nitido(img: Image.Image, fator: float = 2.0, largura_max: int = 1600) -> Image.Image:
    f = max(1.0, min(3.0, float(fator or 2.0)))
    novo_w = min(largura_max, max(1, int(img.width * f)))
    esc = novo_w / float(max(1, img.width))
    novo_h = max(1, int(img.height * esc))
    ampliada = img.resize((novo_w, novo_h), Image.Resampling.LANCZOS)
    return ampliada.filter(ImageFilter.UnsharpMask(radius=1.1, percent=125, threshold=2))


def _calcular_bbox_regiao(w: int, h: int, regiao: str, x=None, y=None, largura=None, altura=None) -> tuple[int, int, int, int]:
    if x is not None and y is not None and largura and altura:
        l = max(0, min(w - 10, int(x)))
        t = max(0, min(h - 10, int(y)))
        r = max(l + 10, min(w, l + int(largura)))
        b = max(t + 10, min(h, t + int(altura)))
        return l, t, r, b

    r_norm = _norm(regiao or "janela_ativa")
    if r_norm in ("janela", "janela_ativa", "ativa"):
        info = obter_janela_real_usuario()
        rect = info.get("retangulo") if isinstance(info, dict) else None
        if rect and len(rect) == 4:
            l = max(0, min(w - 20, int(rect[0])))
            t = max(0, min(h - 20, int(rect[1])))
            r = max(l + 20, min(w, int(rect[2])))
            b = max(t + 20, min(h, int(rect[3])))
            return l, t, r, b
    if r_norm == "esquerda":
        return 0, 0, w // 2, h
    if r_norm == "direita":
        return w // 2, 0, w, h
    if r_norm in ("topo", "cima", "superior"):
        return 0, 0, w, h // 2
    if r_norm in ("baixo", "inferior"):
        return 0, h // 2, w, h
    if r_norm in ("quadrante_1", "q1", "topo_esquerda"):
        return 0, 0, int(w * 0.55), int(h * 0.55)
    if r_norm in ("quadrante_2", "q2", "topo_direita"):
        return int(w * 0.45), 0, w, int(h * 0.55)
    if r_norm in ("quadrante_3", "q3", "baixo_esquerda"):
        return 0, int(h * 0.45), int(w * 0.55), h
    if r_norm in ("quadrante_4", "q4", "baixo_direita"):
        return int(w * 0.45), int(h * 0.45), w, h
    # Centro (recorte 60% central)
    return int(w * 0.2), int(h * 0.2), int(w * 0.8), int(h * 0.8)


def dar_zoom_regiao_tela(
    regiao: str = "janela_ativa",
    busca_texto: str = "",
    x=None,
    y=None,
    largura=None,
    altura=None,
    fator: float = 2.0,
) -> dict:
    """Recorta e amplia em HD uma região da tela (ou localiza e amplia ao redor de um texto específico via OCR)."""
    img_full = _capturar_imagem(regiao=None)
    w, h = img_full.size
    alvo_txt = _norm(busca_texto)
    alvo_encontrado = None

    if alvo_txt:
        itens_full = extrair_texto_ocr(img_full, offset_x=0, offset_y=0, largura_max=1600)
        for it in itens_full:
            if alvo_txt in _norm(it.get("nome", "")):
                alvo_encontrado = it
                break
        if alvo_encontrado:
            cx, cy = int(alvo_encontrado["x"]), int(alvo_encontrado["y"])
            l = max(0, cx - 360)
            t = max(0, cy - 220)
            r = min(w, l + 720)
            b = min(h, t + 440)
        else:
            l, t, r, b = _calcular_bbox_regiao(w, h, regiao, x=x, y=y, largura=largura, altura=altura)
    else:
        l, t, r, b = _calcular_bbox_regiao(w, h, regiao, x=x, y=y, largura=largura, altura=altura)

    recorte = img_full.crop((l, t, r, b))
    ampliada = _ampliar_nitido(recorte, fator=fator, largura_max=1600)

    # Roda OCR direto no recorte ampliado para ler textos minúsculos com precisão
    itens_zoom = extrair_texto_ocr(recorte, offset_x=l, offset_y=t, largura_max=1600)
    textos_lidos = [str(it.get("nome", "")).strip() for it in itens_zoom if str(it.get("nome", "")).strip()]

    cabecalho = (
        f"Zoom HD ({fator:.1f}x) na região [{l},{t},{r},{b}] ({r - l}x{b - t}px -> {ampliada.width}x{ampliada.height}px)."
    )
    if alvo_txt:
        if alvo_encontrado:
            cabecalho += f" Texto '{busca_texto}' localizado em ({alvo_encontrado['x']}, {alvo_encontrado['y']})."
        else:
            cabecalho += f" Texto '{busca_texto}' não apareceu no OCR global; inspecione o recorte ampliado anexado."
    corpo_ocr = (
        "\nTextos lidos em alta nitidez no recorte:\n" + " | ".join(textos_lidos[:45])
        if textos_lidos
        else "\n(OCR não extraiu texto plano; analise a imagem ampliada em anexo.)"
    )
    return {
        "ok": True,
        "bbox": [l, t, r, b],
        "encontrado": bool(alvo_encontrado) if alvo_txt else True,
        "coordenada": (alvo_encontrado["x"], alvo_encontrado["y"]) if alvo_encontrado else ((l + r) // 2, (t + b) // 2),
        "textos": textos_lidos[:45],
        "texto": cabecalho + corpo_ocr,
        "screenshot_b64": _img_hd_b64(ampliada, largura_max=1600, quality=90),
    }


def verificar_texto_na_tela(texto_alvo: str) -> dict:
    """Verifica em segundo plano se um texto realmente está na tela (tela cheia + varredura 2x2 com zoom)."""
    alvo = str(texto_alvo or "").strip()
    if not alvo:
        return {"ok": False, "encontrado": False, "texto": "Informe o texto que deseja verificar na tela."}

    alvo_norm = _norm(alvo)
    img_full = _capturar_imagem(regiao=None)
    w, h = img_full.size

    # 1) Passada rápida na tela inteira
    itens = extrair_texto_ocr(img_full, offset_x=0, offset_y=0, largura_max=1600)
    for it in itens:
        if alvo_norm in _norm(it.get("nome", "")):
            zoom = dar_zoom_regiao_tela(
                x=max(0, int(it["x"]) - 320),
                y=max(0, int(it["y"]) - 180),
                largura=640,
                altura=360,
                fator=2.0,
            )
            zoom["encontrado"] = True
            zoom["coordenada"] = (int(it["x"]), int(it["y"]))
            zoom["texto"] = f"Confirmado na tela: '{it['nome']}' encontrado em ({it['x']}, {it['y']}).\n" + zoom["texto"]
            return zoom

    # 2) Varredura em 4 quadrantes (para textos muito pequenos que passam despercebidos no frame inteiro)
    quadrantes = [
        (0, 0, int(w * 0.55), int(h * 0.55)),
        (int(w * 0.45), 0, w, int(h * 0.55)),
        (0, int(h * 0.45), int(w * 0.55), h),
        (int(w * 0.45), int(h * 0.45), w, h),
    ]
    for l, t, r, b in quadrantes:
        tile = img_full.crop((l, t, r, b))
        itens_tile = extrair_texto_ocr(tile, offset_x=l, offset_y=t, largura_max=1600)
        for it in itens_tile:
            if alvo_norm in _norm(it.get("nome", "")):
                ampliada = _ampliar_nitido(tile, fator=1.8, largura_max=1600)
                return {
                    "ok": True,
                    "encontrado": True,
                    "bbox": [l, t, r, b],
                    "coordenada": (int(it["x"]), int(it["y"])),
                    "texto": f"Confirmado após zoom de quadrante: '{it['nome']}' localizado em ({it['x']}, {it['y']}).",
                    "screenshot_b64": _img_hd_b64(ampliada, largura_max=1600, quality=90),
                }

    return {
        "ok": True,
        "encontrado": False,
        "bbox": [0, 0, w, h],
        "texto": f"Varri a tela inteira e os 4 quadrantes ampliados, mas o texto '{alvo}' não foi detectado pelo OCR. Veja o print HD anexado para inspeção visual.",
        "screenshot_b64": _img_hd_b64(img_full, largura_max=1600, quality=88),
    }

"""Facade de compatibilidade: delega para os módulos especializados em core/tools/."""
from core.tools.desktop import (
    _focar_ou_abrir_whatsapp,
    enviar_whatsapp_inteligente,
)
from core.tools.vision_uia import (
    _capturar_imagem,
    _hash_tela,
    anotar_set_of_mark,
    capturar_screenshot_b64,
    clicar_elemento_id,
    extrair_texto_ocr,
    formatar_inspecao_texto,
    inspecionar_janela_ativa,
    interagir_elemento_ui,
    mover_mouse_real,
    obter_janela_real_usuario,
    obter_print_tela,
    resumo_ambiente_leve,
    similaridade_contato,
)

__all__ = [
    "_capturar_imagem",
    "_focar_ou_abrir_whatsapp",
    "_hash_tela",
    "anotar_set_of_mark",
    "capturar_screenshot_b64",
    "clicar_elemento_id",
    "enviar_whatsapp_inteligente",
    "extrair_texto_ocr",
    "formatar_inspecao_texto",
    "inspecionar_janela_ativa",
    "interagir_elemento_ui",
    "mover_mouse_real",
    "obter_janela_real_usuario",
    "obter_print_tela",
    "resumo_ambiente_leve",
    "similaridade_contato",
]

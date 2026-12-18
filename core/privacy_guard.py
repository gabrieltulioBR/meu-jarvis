"""Escudo de privacidade reversível (inspirado no sgasser/pasteguard — 0 dependências, 0 MB extra).

Mascara CPF, CNPJ, cartões de crédito, senhas explícitas e chaves de API antes de qualquer texto
sair para provedores de IA na nuvem, mantendo tokens/senhas sempre redigidos e permitindo restaurar
identificadores locais seguros na volta se necessário.
"""
import re

from core.segredos import PADRAO_SEGREDO

_PADROES_REVERSIVEIS = (
    ("CPF", re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")),
    ("CNPJ", re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")),
    ("CARTAO", re.compile(r"\b(?:\d{4}[\s\-]?){3}\d{4}\b")),
)

_PADROES_NUNCA_RESTAURAR = (
    PADRAO_SEGREDO,
    re.compile(r"(?i)(?:minha\s+senha\s+(?:é|e)|password\s*[:=]|senha\s*[:=])\s*([^\s,;\"']{4,})"),
)


def mascarar_para_nuvem(texto: str) -> tuple[str, dict[str, str]]:
    """Mascara dados sensíveis antes do envio para APIs externas. Retorna (texto_seguro, mapa_reversivel)."""
    s = str(texto or "")
    mapa: dict[str, str] = {}

    for pat in _PADROES_NUNCA_RESTAURAR:
        if pat.groups:
            s = pat.sub(lambda m: m.group(0).replace(m.group(1), "[SENHA_OCULTA]"), s)
        else:
            s = pat.sub("[CHAVE_OCULTA]", s)

    for rotulo, pat in _PADROES_REVERSIVEIS:
        idx = 0

        def _sub(match):
            nonlocal idx
            val = match.group(0)
            for k, v in mapa.items():
                if v == val:
                    return k
            idx += 1
            marcador = f"[{rotulo}_{idx}]"
            mapa[marcador] = val
            return marcador

        s = pat.sub(_sub, s)

    return s, mapa


def restaurar_do_escudo(texto: str, mapa: dict[str, str] | None) -> str:
    """Restaura apenas marcadores reversíveis autorizados (nunca chaves ou senhas)."""
    s = str(texto or "")
    if not mapa:
        return s
    for marcador, original in mapa.items():
        if marcador in s:
            s = s.replace(marcador, original)
    return s

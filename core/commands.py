"""Comandos com intenção inequívoca rodam sem uma viagem ao modelo."""
import re
import unicodedata
from datetime import datetime

from core.speech import HELLO
from core.voice import WAKE

MIDIA = {
    "volume_up": ("aumentar o volume", "aumente o volume", "aumenta o volume", "subir volume", "mais volume"),
    "volume_down": ("diminuir o volume", "diminua o volume", "diminui o volume", "abaixa o volume", "menos volume"),
    "play_pause": ("pausar", "pausa", "play", "play pause", "pausar musica", "pausa a musica", "continuar musica"),
    "next": ("proxima musica", "pula a musica", "proxima faixa"),
    "prev": ("musica anterior", "volta a musica", "faixa anterior"),
    "mute": ("mute", "mudo", "alternar mudo"),
}


def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if not unicodedata.combining(c))


def direto(texto, executar):
    if not texto.strip(" ,.!?"):
        return None
    cmd = WAKE.sub("", texto).strip(" ,.!?")
    cmd = re.sub(r"(?i)(?:^por favor[ ,]+|[ ,]+por favor$)", "", cmd)
    t = normalizar(cmd)
    if not t or t in ("oi", "ola", "ta ai", "esta ai", "voce esta ai", "bom dia", "boa tarde", "boa noite"):
        return HELLO
    if t in ("que horas sao", "me diga as horas", "que horas sao agora", "horas", "hora", "qual a hora"):
        agora = datetime.now()
        return f"Agora são {agora:%H:%M}, senhor." if agora.hour != 1 else f"Agora é {agora:%H:%M}, senhor."
    if t in ("que dia e hoje", "data de hoje", "qual a data de hoje", "qual e a data de hoje"):
        agora = datetime.now()
        dia = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo")[agora.weekday()]
        return f"Hoje é {dia}, {agora:%d/%m/%Y}."
    if t in ("status", "status do pc", "status pc", "como esta o pc", "status do sistema", "como ta o computador", "uso de ram", "uso de cpu"):
        return executar("status_pc", {})
    if t in (
        "tirar print", "tire um print", "tira um print", "tirar um print", "capturar tela",
        "tire print da minha tela", "tira print da minha tela", "tirar print da minha tela",
        "tire um print da minha tela", "tira um print da minha tela", "tirar um print da minha tela",
        "tire uma print da minha tela", "tira uma print da minha tela", "print da minha tela", "capturar minha tela",
    ):
        return executar("tirar_print", {})
    if t in ("abrir teclado virtual", "abra o teclado virtual", "teclado virtual", "teclado na tela"):
        return executar("abrir_teclado_virtual", {})
    if t in ("abrir chat", "abra o chat", "abrir janela de chat", "abrir workspace", "abrir studio", "abrir interface", "novo chat"):
        return executar("abrir_interface_chat", {"novo": t == "novo chat"})
    if t in ("flutuar no topo", "ir para o topo", "modo flutuante", "minimizar chat"):
        return executar("flutuar_no_topo", {})
    if t in ("teste de voz", "testar voz", "testar minha voz", "testar reconhecimento de voz", "verificar minha voz"):
        return executar("gerenciar_biometria_voz", {"acao": "testar"})
    if t in ("cadastrar minha voz", "registrar minha voz", "gravar minha voz"):
        return executar("gerenciar_biometria_voz", {"acao": "cadastrar"})
    if t in ("protocolo de seguranca", "iniciar protocolo de seguranca", "ativar protocolo de seguranca", "verificacao facial", "verificar meu rosto"):
        return executar("protocolo_seguranca_facial", {"acao": "verificar"})
    if t in ("cadastrar meu rosto", "registrar meu rosto", "salvar meu rosto"):
        return executar("protocolo_seguranca_facial", {"acao": "cadastrar"})
    if t in ("desligar jarvis", "fechar jarvis", "encerrar jarvis", "desligue jarvis", "encerrar assistente"):
        executar("desligar_jarvis", {})
        return "Desligando."
    for acao, termos in MIDIA.items():
        if t in termos:
            return executar("controlar_midia", {"acao": acao})
    busca = re.fullmatch(r"(?:procure|pesquise|pesquisa|busque|buscar) (?:no )?(youtube|google) (.+)", cmd, re.I)
    if busca:
        return executar("abrir_app", {"tipo": busca[1].lower(), "alvo": busca[2]})
    app = re.fullmatch(r"(?:abre|abra|abrir|iniciar|inicie) (?:(?:a|o) )?([\w +.-]{2,45})", cmd, re.I)
    if app and not re.search(r"\b(e|depois|com|para|pra|no|na|em)\b", app[1], re.I):
        return executar("abrir_app", {"alvo": app[1]})
    return None

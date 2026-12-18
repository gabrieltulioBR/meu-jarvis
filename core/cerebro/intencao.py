"""Intenção do pedido do usuário: ação no PC, contexto de tela, documento, dependência de internet.

Funções puras (sem estado), extraídas de main.Cerebro. main.py reexporta os nomes antigos."""
import re
import unicodedata

_GATILHOS_CONTEXTO_TELA = re.compile(
    r"\b("
    r"esse contato|essa conversa|esse cara|essa pessoa|"
    r"mand[ae]\s+p(?:a)?ra\s+el[ea]|envi[ae]\s+p(?:a)?ra\s+el[ea]|"
    r"clic[ae]\s+a[ií]|clic[ae]\s+ali|clic[ae]\s+nisso|"
    r"olh[ae]\s+na\s+tela|vej[ae]\s+na\s+tela|v[eê]\s+na\s+tela|"
    r"o\s+que\s+(?:tem|est[aá]|t[aá])\s+na\s+(?:minha\s+)?tela|"
    r"(?:olh[ae]|vej[ae]|v[eê]|analis[ae]|descrev[ae])\s+(?:a\s+)?minha\s+tela|"
    r"fech[ae]\s+isso|apag[ae]\s+isso|l[eê](?:ia)?\s+isso|"
    r"nesse\s+bot[aã]o|nessa\s+janela|aqui\s+na\s+tela|"
    r"na\s+tela|nessa\s+aba|nessa\s+p[aá]gina|no\s+navegador|esse\s+link|esse\s+bot[aã]o"
    r")\b",
    re.I,
)

# Verbos de alta precisão para AÇÃO REAL no PC/app (não conversa). Deliberadamente NÃO inclui
# verbos genéricos/criativos como "criar"/"fazer"/"mostrar" (usados o tempo todo em pedidos de
# conversa/criação de conteúdo), para não forçar tool_choice="required" em turnos que não precisam
# de ferramenta nenhuma. Serve só para destravar a checagem anti-mentira de "Fechando... Done." sem executar.
_RE_ACAO_PC_CRITICA = re.compile(
    r"\b("
    r"fech[ae](?:r)?|encerr[ae](?:r)?|mat[ae](?:r)?|"
    r"abr[ae](?:r)?|clic[ae](?:r)?|digit[ae](?:r)?|pression[ae](?:r)?|"
    r"apag(?:a|ar|ue|e)|delet[ae](?:r)?"
    r")\b",
    re.I,
)
# "manda"/"envia" sozinhos são ambíguos ("me manda uma piada"): só contam como ação com objeto
# de envio real (mensagem, arquivo, WhatsApp...) ou destinatário ("pra Ana").
_RE_VERBO_ENVIO = re.compile(r"\b(envi[ae](?:r)?|mand[ae](?:r)?)\b", re.I)
_RE_OBJETO_ENVIO = re.compile(
    r"\b(mensagem|msg|whats\w*|zap|e-?mail|arquivo|foto|imagem|audio|áudio|documento|pdf)\b"
    r"|\b(?:pra|para|pro|pros|pras)\s+(?!mim\b|eu\b|gente\b|n[oó]s\b|voc[eê]\b)[a-zà-ú]{2,}",
    re.I,
)
# Texto que AFIRMA ter feito a ação. Depois da tentativa forçada (tool_choice="required"), texto
# sem ferramenta só é descartado se afirmar sucesso; pergunta/esclarecimento ("para quem envio?",
# "vi Ana na tela") é resposta honesta e passa.
_RE_AFIRMA_SUCESSO = re.compile(
    r"\b(feito|pronto|prontinho|done|conclu[ií]d[oa]s?|enviad[oa]s?|mandad[oa]s?|fechad[oa]s?|"
    r"abert[oa]s?|apagad[oa]s?|deletad[oa]s?|encerrad[oa]s?|executad[oa]s?|clicad[oa]s?|"
    r"enviei|mandei|fechei|abri|apaguei|deletei|encerrei|cliquei|digitei|executei|"
    r"fechando|abrindo|enviando|mandando|apagando|encerrando|"
    r"cri(?:ad|ei)[oa]?s?|remov(?:id|i)[oa]?s?|exclu[ií]d[oa]s?|exclu[ií]|digitad[oa]s?|"
    r"pausad[oa]s?|pausei|entregu(?:e|ei)s?|salv(?:o|a|e)s?|salvei|editad[oa]s?|edit(?:ei)|"
    r"alterad[oa]s?|alterei|ajustad[oa]s?|ajustei|movid[oa]s?|movi|copiad[oa]s?|copiei|"
    r"iniciad[oa]s?|iniciei|ativad[oa]s?|ativei|desativad[oa]s?|desativei)\b",
    re.I,
)
# Quantos provedores a trava anti-mentira tenta antes de responder honesto (não gasta a fila toda).
_MAX_PROVEDORES_ANTI_MENTIRA = 2
RESPOSTA_SEM_TOOL = "Não consegui acionar a ferramenta para executar essa ação."
# "sim" / "pode mandar" depois de um pedido de confirmação do Jarvis.
_RE_CONFIRMACAO_CURTA = re.compile(
    r"^(?:sim|s|pode|pode sim|pode mandar|pode enviar|pode ir|pode fazer|manda|envia|confirmo|"
    r"confirmado|confirma|ok|isso|isso mesmo|claro|positivo|fechou|beleza|vai)$"
)
_RE_PEDIU_CONFIRMACAO = re.compile(
    # "confirma/confirmar/confirme" (pergunta). NÃO casa "confirmada/confirmado": é o texto de
    # sucesso do próprio Jarvis ("conversa confirmada") e reabriria a ação com um simples "ok".
    r"\bconfirm(?:a|ar|e)\b|\(sim/n[aã]o\)|\bposso (?:enviar|mandar|apagar|fechar|executar|prosseguir|continuar)"
    r"|\bdeseja que eu\b|\bquer que eu (?:envie|mande|apague|feche|execute|prossiga)|\bdevo (?:enviar|mandar|apagar)",
    re.I,
)


# Observação/recusa honesta sem ferramenta: "Vi Ana na tela.", "Não encontrei o contato.".
_RE_OBSERVACAO_HONESTA = re.compile(
    r"^\s*(?:vi|vejo|enxergo|n[aã]o (?:consegui|encontrei|achei|sei|foi poss[ií]vel|tenho)|preciso|"
    r"qual|quem|onde|para quem|a quem|em qual)\b",
    re.I,
)


def resposta_sem_tool_e_honesta(texto) -> bool:
    """Texto sem ferramenta após a tentativa forçada só passa se for PERGUNTA, observação ou
    recusa explícita ("?" / "vi...", "não consegui...") e não afirmar que a ação foi feita.
    Tudo o mais é descartado: lista de palavras de sucesso nunca cobre tudo
    ("removido", "digitado", "criado"...)."""
    t = str(texto or "")
    if _RE_AFIRMA_SUCESSO.search(t):
        return False
    return "?" in t or bool(_RE_OBSERVACAO_HONESTA.search(t))


def eh_pedido_acao_pc(texto) -> bool:
    """Pedido de AÇÃO real no PC/app (abrir, fechar, clicar, apagar, enviar mensagem...)."""
    t = str(texto or "")
    if _RE_ACAO_PC_CRITICA.search(t):
        return True
    return bool(_RE_VERBO_ENVIO.search(t) and _RE_OBJETO_ENVIO.search(t))


_PADRAO_INTENCAO_LOCAL = re.compile(
    r"\b(?:memoria local|minha memoria|minhas notas|nota rapida|notas salvas|status do pc|uso de ram|uso de cpu|que horas|que dia|tirar print|diagnosticar sistema|lembrete)\b",
    re.I,
)
_PADRAO_INTENCAO_INTERNET = re.compile(
    r"(?:"
    r"https?://|www\.|\b[a-z0-9\-]+\.(?:com(?:\.br)?|org|net|gov\.br|io)\b|"
    r"\b(?:pesquis\w*|busc\w*|procur\w*|consult\w*)\s+(?:na\s+(?:web|internet)|no\s+(?:google|youtube|bing)|online)\b|"
    r"\b(?:abr\w*|acess\w*|entr\w*)\s+(?:o\s+|a\s+|no\s+|na\s+)?(?:site|youtube|google|github|instagram|twitter|netflix|gmail|whatsapp\s+web)\b|"
    r"\b(?:previsao\s+do\s+tempo|como\s+esta\s+o\s+tempo|vai\s+chover|clima\s+(?:hoje|agora|em)|temperatura\s+(?:hoje|agora|em))\b|"
    r"\b(?:ultimas\s+noticias|noticias\s+(?:de\s+hoje|sobre|do\s+dia)|principais\s+noticias)\b|"
    r"\b(?:cotacao\s+d[oa]|quanto\s+(?:esta|ta|custa)\s+o\s+(?:dolar|euro|bitcoin)|preco\s+do\s+(?:dolar|euro|bitcoin)|bolsa\s+de\s+valores)\b|"
    r"\b(?:placar\s+do\s+jogo|resultado\s+do\s+jogo|quem\s+ganhou\s+o\s+jogo|tabela\s+do\s+brasileirao|resultado\s+da\s+mega)\b|"
    r"\b(?:envi\w*|mand\w*)\s+(?:uma\s+|um\s+)?(?:mensagem|zap|oi|audio|email|e-mail)?\s*(?:no\s+|pelo\s+|via\s+|por\s+)?(?:whatsapp|whats|zap|email|e-mail)\b|"
    r"\b(?:sincroniz\w*|enviar|baixar|consultar)\s+.*?\b(?:google\s+drive|drive|nuvem)\b"
    r")",
    re.I,
)


def eh_pedido_documento(texto):
    t = (texto or "").lower()
    gatilhos = (
        "pdf", "abnt", "trabalho", "redação", "redacao", "artigo",
        "monografia", "tcc", "relatório", "relatorio", "página", "pagina",
        "páginas", "paginas", "dissertação", "dissertacao"
    )
    return any(g in t for g in gatilhos)


def precisa_contexto_tela(texto):
    return bool(_GATILHOS_CONTEXTO_TELA.search(str(texto or "")))


def intencao_depende_internet(texto) -> bool:
    """Detecta pedidos que exigem conexão externa (busca web, clima/notícias/cotações, WhatsApp, Drive)."""
    bruto = str(texto or "").strip()
    if not bruto:
        return False
    norm = "".join(
        c for c in unicodedata.normalize("NFD", bruto.lower()) if not unicodedata.combining(c)
    )
    if _PADRAO_INTENCAO_LOCAL.search(norm) and not re.search(r"\b(?:google\s+drive|nuvem|na\s+web|na\s+internet|no\s+google)\b", norm):
        return False
    return bool(_PADRAO_INTENCAO_INTERNET.search(norm))

"""Constantes puras do loop de agente (extraídas de Cerebro.responder)."""

# Ferramentas cujo resultado já é a resposta final quando rodam sozinhas no 1º passo.
ATALHOS_DIRETOS = frozenset({
    "abrir_app",
    "status_pc",
    "controlar_midia",
    "tirar_print",
    "criar_pdf",
    "abrir_teclado_virtual",
    "enviar_whatsapp",
    "digitar_texto",
    "pressionar_atalho",
    "focar_janela",
    "controlar_mouse",
    "gerenciar_memoria",
    "diagnosticar_sistema",
    "nota_rapida",
    "agendar_lembrete",
})

# Rótulos de progresso mostrados na barra flutuante.
ROTULOS_ACAO = {
    "inspecionar_janela_ativa": "📸 Capturando e inspecionando a tela…",
    "analisar_tela_atual": "👁️ Capturando print da tela para análise…",
    "obter_print_tela": "📸 Tirando print da tela…",
    "enviar_whatsapp": "💬 Acessando WhatsApp e verificando contato…",
    "ler_conversa_whatsapp": "💬 Lendo conversa aberta no WhatsApp…",
    "clicar_elemento_id": "🖱️ Clicando no elemento identificado na tela…",
    "interagir_elemento_ui": "🖱️ Interagindo com controle na janela…",
    "controlar_navegador": "🌐 Controlando o navegador Firefox…",
    "usar_agent_browser": "🌐 Navegando e lendo página com Agent Browser…",
    "pesquisar_web": "🔎 Pesquisando na internet…",
    "escanear_rede_wifi": "📶 Escaneando sua rede Wi-Fi e dispositivos…",
    "gerenciar_sistema_arquivos": "📁 Manipulando arquivos no PC…",
    "executar_powershell": "⚡ Executando comando no sistema…",
}

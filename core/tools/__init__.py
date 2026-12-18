"""Pacote modular de ferramentas do J.A.R.V.I.S. com contrato estruturado e descoberta compacta."""
import re
import unicodedata

from core.cloud_memory import reconciliar_memoria_nuvem, sincronizar_memoria_nuvem
from core.overlay import controle_visual
from core.tools.desktop import (
    _abrir_via_startapps,
    _procurar_atalho_windows,
    abrir_app,
    abrir_teclado_virtual,
    controlar_midia,
    controlar_mouse,
    controlar_navegador,
    digitar_texto,
    enviar_whatsapp,
    enviar_whatsapp_inteligente,
    fechar_app,
    focar_janela,
    ler_conversa_whatsapp,
    pressionar_atalho,
    separar_contato_e_mensagem,
)
from core.tools.documents import (
    criar_apresentacao,
    criar_diagrama,
    criar_docx,
    criar_pdf,
    gerar_qrcode,
    gerenciar_clipboard,
    nota_rapida,
    gerar_pdf_fpdf as _gerar_pdf_fpdf,
    ler_arquivo_markitdown as _ler_arquivo_markitdown,
    resolver_caminho as _resolver_caminho,
)
from core.tools.vision_uia import (
    analisar_tela_atual,
    anotar_set_of_mark,
    apontar_na_tela,
    capturar_screenshot_b64,
    clicar_elemento_id,
    definir_mapa_som,
    formatar_inspecao_texto,
    inspecionar_janela_ativa,
    interagir_elemento_ui,
    localizar_janela_app,
    mover_mouse_real,
    obter_janela_real_usuario,
    obter_mapa_som_atual,
    obter_print_tela,
    resumo_ambiente_leve,
    similaridade_contato,
)
from core.tools.web_system import (
    agendar_lembrete,
    buscar_no_pc,
    buscar_texto_arquivos,
    diagnosticar_sistema,
    buscar_web_ddg as _buscar_web_ddg,
    executar_git_gh,
    executar_powershell,
    gerenciar_memoria,
    gerenciar_sistema_arquivos,
    status_pc,
)

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "inspecionar_janela_ativa",
            "description": "Inspeciona a janela REAL do usuário (ignorando Jarvis e YasbBar; aceita app_alvo como 'WhatsApp' ou 'Firefox') com UIA/DOM e Set-of-Mark [1]..[N].",
            "parameters": {
                "type": "object",
                "properties": {
                    "incluir_screenshot": {"type": "boolean", "default": True},
                    "set_of_mark": {"type": "boolean", "default": True},
                    "use_dom": {"type": "boolean", "default": False},
                    "app_alvo": {"type": "string", "description": "Opcional: foca diretamente o app mencionado (ex: 'WhatsApp', 'Firefox').", "default": ""},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clicar_elemento_id",
            "description": "Clica ou digita no elemento exato [id] do último mapa Set-of-Mark gerado por inspecionar_janela_ativa.",
            "parameters": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer", "description": "Número [id] visto na caixa Set-of-Mark da screenshot."},
                    "acao": {"type": "string", "enum": ["clicar", "duplo_clique", "clique_direito", "focar", "digitar"], "default": "clicar"},
                    "texto": {"type": "string", "default": ""},
                    "pressionar_enter": {"type": "boolean", "default": False},
                },
                "required": ["id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "interagir_elemento_ui",
            "description": "Localiza controle real na janela do usuário pelo nome/tipo via UIA, move o mouse real e interage.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nome_ou_tipo": {"type": "string"},
                    "acao": {"type": "string", "enum": ["clicar", "duplo_clique", "clique_direito", "focar", "digitar"], "default": "clicar"},
                    "texto": {"type": "string", "default": ""},
                    "pressionar_enter": {"type": "boolean", "default": False},
                },
                "required": ["nome_ou_tipo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "apontar_na_tela",
            "description": "Desenha uma retícula luminosa click-through com etiqueta em (x, y) sobre a tela para mostrar visualmente ao usuário onde clicar, sem mover o mouse (estilo Skydive).",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                    "rotulo": {"type": "string", "default": "Clique aqui"},
                    "duracao_s": {"type": "number", "default": 2.0},
                },
                "required": ["x", "y"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obter_print_tela",
            "description": "Captura print real da tela (vendo através do HUD), opcionalmente anota caixas Set-of-Mark e salva PNG na Área de Trabalho.",
            "parameters": {
                "type": "object",
                "properties": {
                    "salvar_arquivo": {"type": "boolean", "default": True},
                    "anotar_elementos": {"type": "boolean", "default": False},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "controlar_navegador",
            "description": "Controla o Mozilla Firefox do usuário (UIA Accessibility + Set-of-Mark ou Marionette 2828): ler página, abrir URL, pesquisar na página, clicar links, preencher ou alternar abas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["ler_pagina", "abrir_url", "pesquisar_pagina", "clicar_link", "preencher", "proxima_aba", "aba_anterior", "ir_aba", "listar_abas"], "default": "ler_pagina"},
                    "alvo": {"type": "string", "default": ""},
                    "texto": {"type": "string", "default": ""},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ler_conversa_whatsapp",
            "description": "Lê o contato aberto e as últimas mensagens recebidas na conversa do WhatsApp para formular uma resposta ou reação inteligente.",
            "parameters": {
                "type": "object",
                "properties": {
                    "contato": {"type": "string", "default": "", "description": "Opcional: nome do contato caso a conversa ainda não esteja aberta."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "enviar_whatsapp",
            "description": "Envia mensagem no WhatsApp usando Set-of-Mark (elemento_id ou conversa já aberta) ou busca fonética por contato.",
            "parameters": {
                "type": "object",
                "properties": {
                    "contato": {"type": "string", "default": ""},
                    "mensagem": {"type": "string"},
                    "elemento_id": {"type": "integer", "description": "ID Set-of-Mark opcional do contato já visível na tela."},
                },
                "required": ["mensagem"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "digitar_texto",
            "description": "Digita texto na janela ativa preservando acentos PT-BR (Ctrl+V) com Enter opcional.",
            "parameters": {
                "type": "object",
                "properties": {
                    "texto": {"type": "string"},
                    "pressionar_enter": {"type": "boolean", "default": False},
                },
                "required": ["texto"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pressionar_atalho",
            "description": "Executa atalho de teclado ou tecla única (ex: ['ctrl', 'f'], ['alt', 'tab'], ['enter']).",
            "parameters": {
                "type": "object",
                "properties": {
                    "teclas": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["teclas"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "controlar_mouse",
            "description": "Move, clica, dá duplo clique, clique direito ou rola o mouse real.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["mover", "clicar", "duplo_clique", "clique_direito", "rolar"]},
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                    "cliques": {"type": "integer", "default": 1},
                    "scroll": {"type": "integer", "default": 0},
                },
                "required": ["acao"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "focar_janela",
            "description": "Traz a janela correspondente ao título para o primeiro plano.",
            "parameters": {
                "type": "object",
                "properties": {"titulo": {"type": "string"}},
                "required": ["titulo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "abrir_teclado_virtual",
            "description": "Abre o teclado virtual do Windows (osk.exe).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "criar_pdf",
            "description": "Gera PDF formatado (ABNT NBR 14724 por padrão) com conteúdo completo e abre na tela.",
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string"},
                    "conteudo": {"type": "string"},
                    "nome_arquivo": {"type": "string"},
                    "local": {"type": "string", "default": "desktop"},
                    "abnt": {"type": "boolean", "default": True},
                },
                "required": ["titulo", "conteudo", "nome_arquivo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ler_arquivo",
            "description": "Lê PDF, DOCX, XLSX, PPTX, CSV, TXT ou código via MarkItDown.",
            "parameters": {
                "type": "object",
                "properties": {"caminho": {"type": "string"}},
                "required": ["caminho"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pesquisar_web",
            "description": "Busca web via DDGS e opcionalmente extrai Markdown da página principal.",
            "parameters": {
                "type": "object",
                "properties": {
                    "consulta": {"type": "string"},
                    "extrair_conteudo": {"type": "boolean", "default": False},
                },
                "required": ["consulta"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "executar_git_gh",
            "description": "Executa comandos git ou gh CLI sem shell.",
            "parameters": {
                "type": "object",
                "properties": {"comando": {"type": "string"}},
                "required": ["comando"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_memoria",
            "description": "Salva, busca (SQLite FTS5 BM25) ou gerencia fatos permanentes do usuário (contatos, pastas, regras).",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["salvar", "listar", "buscar", "salvar_fato", "listar_fatos"]},
                    "chave": {"type": "string", "description": "Nome do fato (ex: contato Hallan Anderson, pasta Projetos) para salvar_fato."},
                    "conteudo": {"type": "string", "description": "Valor, texto da memória ou termos de busca FTS5."},
                    "categoria": {"type": "string", "default": "geral"},
                },
                "required": ["acao"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "evoluir_mente_jarvis",
            "description": "Registra novas piadas internas, traços do senso de humor próprio, pessoas/relacionamentos, memórias pessoais ou objetivos na pasta mente_jarvis/ (salvo offline e sincronizado no Google Drive).",
            "parameters": {
                "type": "object",
                "properties": {
                    "secao": {
                        "type": "string",
                        "enum": ["senso_de_humor", "relacionamentos", "memorias_pessoais", "rotina_e_objetivos", "identidade"],
                    },
                    "conteudo": {"type": "string", "description": "Piada interna, tirada de onda, traço de humor, pessoa ou aprendizado a guardar."},
                },
                "required": ["secao", "conteudo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "diagnosticar_sistema",
            "description": "Retorna diagnóstico completo do PC em linguagem natural: CPU, RAM (total/usada/livre + top 5 processos), disco C, rede, bateria e status do worker 3.12.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_clipboard",
            "description": "Lê o texto da área de transferência (sanitizando chaves/tokens) ou copia texto para o clipboard.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["ler", "copiar"], "default": "ler"},
                    "texto": {"type": "string", "default": ""},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "nota_rapida",
            "description": "Salva ou lista notas rápidas em notas_jarvis.md.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["salvar", "listar"], "default": "salvar"},
                    "titulo": {"type": "string", "default": ""},
                    "texto": {"type": "string", "default": ""},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "agendar_lembrete",
            "description": "Cria ou lista lembretes/timers locais persistidos no SQLite (ex: minutos=20 ou horario='19:00').",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["criar", "listar"], "default": "criar"},
                    "texto": {"type": "string", "default": ""},
                    "minutos": {"type": "number", "default": 0},
                    "horario": {"type": "string", "default": ""},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "status_pc",
            "description": "Retorna CPU, RAM, disco C e bateria.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "controlar_midia",
            "description": "Controla volume ou mídia no Windows.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["volume_up", "volume_down", "mute", "play_pause", "next", "prev"]},
                },
                "required": ["acao"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "abrir_app",
            "description": "Abre aplicativos Windows, URLs ou pesquisas no YouTube/Google.",
            "parameters": {
                "type": "object",
                "properties": {
                    "alvo": {"type": "string"},
                    "tipo": {"type": "string", "enum": ["app", "youtube", "google", "whatsapp_ligar"], "default": "app"},
                },
                "required": ["alvo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fechar_app",
            "description": "Fecha um aplicativo Windows pelo nome (ex.: calculadora, bloco de notas, whatsapp, discord) como o botão X e confirma no sistema que fechou. Funciona com apps da Microsoft Store. Se o app perguntar se quer salvar, NÃO força: informe o usuário.",
            "parameters": {
                "type": "object",
                "properties": {
                    "alvo": {"type": "string"},
                    "forcar": {
                        "type": "boolean",
                        "description": "Só true se o usuário pedir explicitamente para forçar (perde o que não foi salvo).",
                    },
                },
                "required": ["alvo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_no_pc",
            "description": "Busca arquivos/pastas nas pastas do usuário.",
            "parameters": {
                "type": "object",
                "properties": {"termo": {"type": "string"}},
                "required": ["termo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_sistema_arquivos",
            "description": "Cria pastas/arquivos, lê, lista, edita ou apaga itens. local = desktop/documentos/downloads ou caminho absoluto. apagar e sobrescrever arquivo existente com criar_arquivo exigem confirmar='SIM' (só após o usuário confirmar).",
            "parameters": {
                "type": "object",
                "properties": {
                    "operacao": {"type": "string", "enum": ["criar_pasta", "criar_arquivo", "editar_arquivo", "ler_arquivo", "listar_pasta", "apagar"]},
                    "local": {"type": "string"},
                    "nome": {"type": "string"},
                    "conteudo": {"type": "string"},
                    "confirmar": {"type": "string", "description": "'SIM' somente se o usuário confirmou a ação destrutiva."},
                },
                "required": ["operacao", "local"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "executar_powershell",
            "description": "Executa comando PowerShell e retorna stdout, stderr e exit_code. Comandos destrutivos exigem confirmar='SIM'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "comando": {"type": "string"},
                    "confirmar": {
                        "type": "string",
                        "description": "Confirme com 'SIM' para executar comandos destrutivos (ex.: del, rmdir, format, shutdown, remove-item).",
                    },
                },
                "required": ["comando"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "enviar_email",
            "description": "Envia um e-mail via SMTP (exige EMAIL_SMTP_HOST, EMAIL_SMTP_USER e EMAIL_SMTP_PASS no ambiente).",
            "parameters": {
                "type": "object",
                "properties": {
                    "destino": {"type": "string"},
                    "assunto": {"type": "string"},
                    "corpo": {"type": "string"},
                    "anexo": {"type": "string"},
                },
                "required": ["destino", "assunto", "corpo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tirar_print",
            "description": "Atalho para tirar um print da tela e salvar na Área de Trabalho.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analisar_tela_atual",
            "description": "Captura e analisa diretamente o que está na tela do usuário (vendo através do HUD) com visão multimodal e OCR.",
            "parameters": {
                "type": "object",
                "properties": {
                    "foco": {"type": "string", "enum": ["tela", "janela"], "default": "tela"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_biometria_voz",
            "description": "Executa teste de voz, cadastro da voz do titular ou consulta status da verificação vocal.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["testar", "cadastrar", "status"], "default": "testar"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "protocolo_seguranca_facial",
            "description": "Executa o protocolo de segurança sob demanda via webcam (abre câmera apenas para checar o rosto, fecha em seguida e libera/bloqueia) ou cadastra o rosto do titular.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["verificar", "cadastrar", "status"], "default": "verificar"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sincronizar_memoria_nuvem",
            "description": "Verifica status, envia backup (fatos/resumos/notas) ou consulta registros na pasta JARVIS_Memory do Google Drive (sob demanda).",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["status", "enviar", "consultar"], "default": "status"},
                    "termo": {"type": "string", "default": ""},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_colecao",
            "description": "Indexa ou pesquisa arquivos locais (TXT, MD, PDF, DOCX, código) em coleções offline SQLite FTS5 (estilo Grok Collections).",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["buscar", "indexar", "listar"], "default": "buscar"},
                    "colecao": {"type": "string", "default": "geral"},
                    "caminho": {"type": "string", "description": "Caminho do arquivo local para indexar."},
                    "consulta": {"type": "string", "description": "Termos para buscar nos arquivos indexados."},
                },
                "required": ["acao"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_skills",
            "description": "Lista ou cria skills sob demanda em skills_jarvis/<nome>/SKILL.md (padrão Claude/Codex).",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["listar", "criar"], "default": "listar"},
                    "nome": {"type": "string"},
                    "descricao": {"type": "string"},
                    "instrucoes": {"type": "string"},
                    "gatilhos": {"type": "string"},
                },
                "required": ["acao"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "traduzir_texto",
            "description": "Traduz textos entre idiomas usando LibreTranslate local ou fallback gratuito (inspirado em LibreTranslate).",
            "parameters": {
                "type": "object",
                "properties": {
                    "texto": {"type": "string"},
                    "destino": {"type": "string", "default": "en", "description": "Código ISO do idioma de destino (ex: en, pt, es, fr)."},
                    "origem": {"type": "string", "default": "auto"},
                },
                "required": ["texto"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pesquisa_profunda",
            "description": "Pesquisa profunda multi-fonte na web com citações numeradas [1]..[N] (inspirado em Vane/Perplexity).",
            "parameters": {
                "type": "object",
                "properties": {
                    "consulta": {"type": "string"},
                    "max_fontes": {"type": "integer", "default": 3},
                },
                "required": ["consulta"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "transcrever_arquivo_audio",
            "description": "Transcreve arquivo de áudio local (.wav/.mp3/.m4a/.ogg) offline via faster-whisper (inspirado em Buzz/Anarlog).",
            "parameters": {
                "type": "object",
                "properties": {
                    "caminho_arquivo": {"type": "string"},
                    "salvar_em_notas": {"type": "boolean", "default": False},
                },
                "required": ["caminho_arquivo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerar_podcast_resumo",
            "description": "Transforma um texto ou resumo longo em arquivo de áudio WAV narrado na Área de Trabalho (inspirado em Podcastfy).",
            "parameters": {
                "type": "object",
                "properties": {
                    "texto": {"type": "string"},
                    "nome_arquivo": {"type": "string", "default": ""},
                },
                "required": ["texto"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "auditar_codigo_seguranca",
            "description": "Escaneia arquivo ou pasta local contra vulnerabilidades e vazamento de chaves (inspirado em Cloudflare Security Audit).",
            "parameters": {
                "type": "object",
                "properties": {"caminho": {"type": "string"}},
                "required": ["caminho"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_alternativa_opensource",
            "description": "Consulta catálogo offline dos 20 apps open-source grátis do GitHub que substituem softwares pagos (Figma, Notion, Loom, etc.).",
            "parameters": {
                "type": "object",
                "properties": {"termo": {"type": "string", "default": ""}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "executar_google_workspace_cli",
            "description": "Executa subcomandos seguros do Google Workspace CLI (gws) para Calendar, Gmail, Drive, Sheets ou Docs quando instalado.",
            "parameters": {
                "type": "object",
                "properties": {"comando": {"type": "string"}},
                "required": ["comando"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "melhorar_imagem_upscale",
            "description": "Amplia e melhora a nitidez de uma imagem 2x ou 4x offline (estilo Upscayl).",
            "parameters": {
                "type": "object",
                "properties": {
                    "caminho_imagem": {"type": "string"},
                    "escala": {"type": "integer", "default": 2},
                },
                "required": ["caminho_imagem"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gravar_tela_video",
            "description": "Grava vídeo da tela do Windows em MP4 na Área de Trabalho por N segundos (estilo Cap/Loom, 0 MB RAM ocioso).",
            "parameters": {
                "type": "object",
                "properties": {
                    "duracao_s": {"type": "integer", "default": 10},
                    "fps": {"type": "integer", "default": 15},
                    "nome_arquivo": {"type": "string", "default": ""},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "criar_apresentacao",
            "description": "Cria apresentação de slides moderna em HTML interativo (setas, tela cheia, impressão PDF — estilo Presenton offline) e abre no navegador.",
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string"},
                    "slides": {"type": "string", "description": "Slides em Markdown separados por '---' (primeira linha = título do slide, linhas seguintes = tópicos)."},
                    "nome_arquivo": {"type": "string", "default": "apresentacao.html"},
                    "local": {"type": "string", "default": "desktop"},
                },
                "required": ["titulo", "slides"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "editar_video_ffmpeg",
            "description": "Edita vídeo/áudio local via FFmpeg (cortar trecho, extrair_audio MP3, comprimir_whatsapp ou reels_shorts 9:16).",
            "parameters": {
                "type": "object",
                "properties": {
                    "caminho_video": {"type": "string"},
                    "acao": {"type": "string", "enum": ["cortar", "extrair_audio", "comprimir_whatsapp", "reels_shorts"], "default": "cortar"},
                    "inicio": {"type": "string", "default": "00:00:00"},
                    "fim": {"type": "string", "default": ""},
                },
                "required": ["caminho_video", "acao"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_mcp_plugins",
            "description": "Conecta/consulta servidores MCP configurados, instala/remove plugins do catálogo ou baixa plugin por URL HTTPS e consulta endereços de acesso remoto (LAN/Tailscale).",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {
                        "type": "string",
                        "enum": ["listar_mcp", "descobrir_mcp", "chamar_mcp", "listar_plugins", "instalar_plugin", "baixar_plugin", "status_remoto"],
                    },
                    "servidor": {"type": "string", "default": ""},
                    "ferramenta": {"type": "string", "default": ""},
                    "argumentos": {"type": "object", "default": {}},
                    "plugin_id": {"type": "string", "default": ""},
                    "url": {"type": "string", "default": ""},
                },
                "required": ["acao"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "usar_agent_browser",
            "description": "Navegador headless oficial vercel-labs/agent-browser (motor Mozilla Firefox): lê páginas limpas (ler_url) ou navega interativamente com @refs (abrir, snapshot, clicar, preencher, fechar).",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["ler_url", "abrir", "snapshot", "clicar", "preencher", "fechar"], "default": "ler_url"},
                    "alvo": {"type": "string", "default": "", "description": "URL ou referência @e1 do snapshot."},
                    "texto": {"type": "string", "default": ""},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "usar_agent_reach",
            "description": "CLI oficial Panniantong/Agent-Reach para pesquisar e ler YouTube (com legendas), repositórios/issues do GitHub, Reddit e páginas web em JSON limpo.",
            "parameters": {
                "type": "object",
                "properties": {
                    "canal": {"type": "string", "enum": ["youtube", "github", "web", "read", "channels", "reddit", "v2ex", "bilibili"], "default": "youtube"},
                    "acao": {"type": "string", "default": "search", "description": "Ex: search, read, subtitle."},
                    "alvo": {"type": "string", "default": ""},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_tarefas",
            "description": "Workspace Kanban local de tarefas e projetos no SQLite (estilo Plane/Linear offline): criar, listar, mover (a_fazer/fazendo/feito), concluir, excluir ou resumo.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["criar", "listar", "mover", "concluir", "excluir", "resumo"], "default": "listar"},
                    "titulo": {"type": "string", "default": ""},
                    "projeto": {"type": "string", "default": "Geral"},
                    "status": {"type": "string", "enum": ["", "a_fazer", "fazendo", "feito"], "default": ""},
                    "prioridade": {"type": "string", "enum": ["alta", "media", "baixa"], "default": "media"},
                    "prazo": {"type": "string", "default": ""},
                    "descricao": {"type": "string", "default": ""},
                    "tarefa_id": {"type": "integer", "default": 0},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_rotinas",
            "description": "Orquestrador de rotinas/macros multi-ação do J.A.R.V.I.S. (estilo Paperclip/n8n leve): listar, criar, executar (ex: bom_dia, modo_foco, backup_total) ou excluir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["listar", "criar", "executar", "excluir"], "default": "listar"},
                    "nome": {"type": "string", "default": ""},
                    "descricao": {"type": "string", "default": ""},
                    "passos": {"type": "array", "items": {"type": "object"}, "default": []},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "abrir_teleprompter",
            "description": "Abre teleprompter flutuante translúcido (invisível em gravações de tela, estilo Textream) com rolagem suave para gravar vídeos ou apresentações.",
            "parameters": {
                "type": "object",
                "properties": {
                    "texto": {"type": "string"},
                    "velocidade": {"type": "number", "default": 1.0},
                    "tamanho_fonte": {"type": "integer", "default": 24},
                },
                "required": ["texto"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "criar_docx",
            "description": "Cria documento Word (.docx) real formatado nas normas ABNT NBR 14724 via python-docx e abre na tela.",
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string"},
                    "conteudo": {"type": "string"},
                    "nome_arquivo": {"type": "string", "default": "documento.docx"},
                    "local": {"type": "string", "default": "desktop"},
                    "abnt": {"type": "boolean", "default": True},
                },
                "required": ["titulo", "conteudo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "criar_diagrama",
            "description": "Cria diagrama vetorial SVG interativo 100% offline (fluxograma, arquitetura ou mapa_mental — estilo Excalidraw/Penpot leve com botão Exportar SVG) e abre na tela.",
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string"},
                    "nos": {"type": "string", "description": "Etapas separadas por quebra de linha ou '->' (ex: Ideia -> Protótipo -> Lançamento)."},
                    "tipo": {"type": "string", "enum": ["fluxograma", "arquitetura", "mapa_mental"], "default": "fluxograma"},
                    "nome_arquivo": {"type": "string", "default": "diagrama.html"},
                    "local": {"type": "string", "default": "desktop"},
                },
                "required": ["titulo", "nos"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerar_qrcode",
            "description": "Gera QR Code PNG (links, Wi-Fi, Painel Remoto do J.A.R.V.I.S.) na Área de Trabalho e abre na tela.",
            "parameters": {
                "type": "object",
                "properties": {
                    "conteudo": {"type": "string"},
                    "nome_arquivo": {"type": "string", "default": "qrcode_jarvis.png"},
                    "local": {"type": "string", "default": "desktop"},
                },
                "required": ["conteudo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_texto_arquivos",
            "description": "Busca texto ou código dentro de arquivos do projeto/pasta em milissegundos usando ripgrep (rg).",
            "parameters": {
                "type": "object",
                "properties": {
                    "termo": {"type": "string"},
                    "pasta": {"type": "string", "default": "."},
                },
                "required": ["termo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "escanear_rede_wifi",
            "description": "Mostra sua rede Wi-Fi, roteador/gateway, IP local e lista todos os dispositivos/IPs conectados na LAN.",
            "parameters": {
                "type": "object",
                "properties": {"resolver_nomes": {"type": "boolean", "default": True}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "acordar_pc_wol",
            "description": "Envia pacote Wake-on-LAN (UDP) para ligar um PC/servidor na rede local pelo endereço MAC.",
            "parameters": {
                "type": "object",
                "properties": {
                    "mac": {"type": "string"},
                    "broadcast": {"type": "string", "default": "255.255.255.255"},
                    "porta": {"type": "integer", "default": 9},
                },
                "required": ["mac"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "executar_ssh_remoto",
            "description": "Executa comando em VPS/servidor Linux via OpenSSH nativo do Windows (estilo WebSSH, seguro sem shell).",
            "parameters": {
                "type": "object",
                "properties": {
                    "host": {"type": "string"},
                    "usuario": {"type": "string"},
                    "comando": {"type": "string"},
                    "porta": {"type": "integer", "default": 22},
                },
                "required": ["host", "usuario", "comando"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_financas",
            "description": "Controle financeiro pessoal offline no SQLite (estilo ezBookkeeping): registrar despesa/receita, listar, resumo do mês, exportar_excel (.xlsx) ou excluir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["registrar", "listar", "resumo", "exportar_excel", "excluir"], "default": "resumo"},
                    "tipo": {"type": "string", "enum": ["despesa", "receita"], "default": "despesa"},
                    "valor": {"type": "number", "default": 0},
                    "categoria": {"type": "string", "default": "Geral"},
                    "descricao": {"type": "string", "default": ""},
                    "forma_pagamento": {"type": "string", "default": ""},
                    "mes": {"type": "string", "default": ""},
                    "lancamento_id": {"type": "integer", "default": 0},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_contatos_crm",
            "description": "CRM pessoal no SQLite (estilo Twenty/Deskcomm): salva/busca contatos, apelidos do WhatsApp, categoria, notas e follow-ups.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["salvar", "buscar", "listar", "resolver_apelido", "excluir"], "default": "listar"},
                    "nome": {"type": "string", "default": ""},
                    "apelidos": {"type": "string", "default": ""},
                    "categoria": {"type": "string", "default": "geral"},
                    "telefone": {"type": "string", "default": ""},
                    "notas": {"type": "string", "default": ""},
                    "followup": {"type": "string", "default": ""},
                    "contato_id": {"type": "integer", "default": 0},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_agenda",
            "description": "Agenda completa por data/hora no SQLite (estilo Cal.com/Calendar): criar com alerta de conflito, listar, excluir ou exportar_ics.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["criar", "listar", "excluir", "exportar_ics"], "default": "listar"},
                    "titulo": {"type": "string", "default": ""},
                    "data_hora": {"type": "string", "default": ""},
                    "duracao_min": {"type": "integer", "default": 60},
                    "local_evento": {"type": "string", "default": ""},
                    "notas": {"type": "string", "default": ""},
                    "evento_id": {"type": "integer", "default": 0},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_notas_keep",
            "description": "Mural visual de notas estilo Google Keep/Kept com cores, tags, fixados e busca.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["salvar", "listar", "buscar", "fixar", "excluir"], "default": "listar"},
                    "titulo": {"type": "string", "default": ""},
                    "conteudo": {"type": "string", "default": ""},
                    "cor": {"type": "string", "default": "cyan"},
                    "tags": {"type": "string", "default": ""},
                    "fixada": {"type": "boolean", "default": False},
                    "nota_id": {"type": "integer", "default": 0},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerenciar_posts",
            "description": "Calendário e rascunhos de postagens sociais (estilo Cogsend/Postiz): criar, listar, marcar_publicado ou excluir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["criar", "listar", "marcar_publicado", "excluir"], "default": "listar"},
                    "titulo": {"type": "string", "default": ""},
                    "plataforma": {"type": "string", "default": "instagram"},
                    "legenda": {"type": "string", "default": ""},
                    "hashtags": {"type": "string", "default": ""},
                    "data_agendada": {"type": "string", "default": ""},
                    "post_id": {"type": "integer", "default": 0},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_sql_local",
            "description": "Inspetor SQLite somente leitura (estilo SQLit): lista tabelas ou executa SELECT/PRAGMA em bancos .db locais.",
            "parameters": {
                "type": "object",
                "properties": {
                    "consulta": {"type": "string", "default": ""},
                    "caminho_db": {"type": "string", "default": ""},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manipular_pdf",
            "description": "Manipula e assina PDFs offline via pypdf (estilo Documenso/iLovePDF): info, juntar, extrair páginas, girar ou assinar com carimbo/data.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "enum": ["info", "juntar", "extrair", "girar", "assinar"], "default": "info"},
                    "arquivos": {"type": "string", "description": "Caminho do PDF (ou vários separados por ';')."},
                    "paginas": {"type": "string", "default": ""},
                    "angulo": {"type": "integer", "default": 90},
                    "assinatura": {"type": "string", "default": ""},
                    "nome_saida": {"type": "string", "default": ""},
                    "local": {"type": "string", "default": "desktop"},
                },
                "required": ["arquivos"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "criar_planilha_excel",
            "description": "Cria planilha Excel (.xlsx) formatada com cabeçalho e largura automática via openpyxl.",
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string"},
                    "colunas": {"type": "array", "items": {"type": "string"}},
                    "linhas": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
                    "nome_arquivo": {"type": "string", "default": "planilha_jarvis.xlsx"},
                    "local": {"type": "string", "default": "desktop"},
                },
                "required": ["titulo", "colunas", "linhas"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cortar_clipes_video",
            "description": "Divide vídeo longo em clipes verticais 9:16 prontos para Reels/Shorts (estilo BridgeClip via FFmpeg).",
            "parameters": {
                "type": "object",
                "properties": {
                    "caminho_video": {"type": "string"},
                    "duracao_clipe_s": {"type": "integer", "default": 30},
                    "max_clipes": {"type": "integer", "default": 3},
                    "vertical_9x16": {"type": "boolean", "default": True},
                },
                "required": ["caminho_video"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gravar_tela_zoom",
            "description": "Grava vídeo MP4 da tela acompanhando o cursor do mouse com zoom suave automático (estilo Recordly).",
            "parameters": {
                "type": "object",
                "properties": {
                    "duracao_s": {"type": "integer", "default": 8},
                    "fps": {"type": "integer", "default": 12},
                    "zoom": {"type": "number", "default": 1.35},
                    "nome_arquivo": {"type": "string", "default": ""},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "auditar_seo_site",
            "description": "Audita SEO técnico de qualquer site (title, meta description, H1/H2, imagens sem alt, canonical e nota 0-100 — estilo Open SEO).",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "organizar_pasta_cowork",
            "description": "Analisa e organiza arquivos soltos de uma pasta por categoria (estilo OpenWork; preview seguro quando aplicar=False).",
            "parameters": {
                "type": "object",
                "properties": {
                    "pasta": {"type": "string", "default": "downloads"},
                    "aplicar": {"type": "boolean", "default": False},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "observar_tela_continuo",
            "description": "Modo Skydive Ao Vivo + Pensieve: monitora mudanças na tela por N segundos (para com 2x Esc) e grava resumo no SQLite FTS5.",
            "parameters": {
                "type": "object",
                "properties": {
                    "duracao_s": {"type": "integer", "default": 10},
                    "intervalo_s": {"type": "number", "default": 2.0},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_memoria_visual",
            "description": "Busca na memória visual local Pensieve (FTS5) o que apareceu na sua tela anteriormente.",
            "parameters": {
                "type": "object",
                "properties": {
                    "consulta": {"type": "string"},
                    "limite": {"type": "integer", "default": 6},
                },
                "required": ["consulta"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mapear_projeto_codigo",
            "description": "Modo Programador: mapeia rapidamente a árvore de arquivos de código de uma pasta de projeto via fd.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pasta": {"type": "string", "default": "."},
                    "limite": {"type": "integer", "default": 40},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "validar_projeto_codigo",
            "description": "Modo Programador: valida sintaxe (py_compile, node --check) e roda testes unitários (unittest) de um projeto retornando erros exatos para correção.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pasta": {"type": "string", "default": "."},
                    "alvo_arquivo": {"type": "string", "default": ""},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delegar_opencode",
            "description": "Delega tarefas estruturadas de engenharia (refatoração multi-arquivo, criação de projeto completo ou depuração complexa) para o OpenCode CLI sob demanda, devolvendo apenas o resumo compacto.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tarefa": {"type": "string", "description": "Descrição objetiva do que o OpenCode deve planejar, implementar ou corrigir."},
                    "pasta": {"type": "string", "description": "Pasta do projeto permitida (ex: '.', 'downloads', caminho em Documents/Desktop).", "default": "."},
                    "modelo": {"type": "string", "description": "Opcional: provider/model específico para o OpenCode.", "default": ""},
                },
                "required": ["tarefa"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "listar_tarefas_background",
            "description": "Lista tarefas rodando em segundo plano (multitarefa paralela) e seus resultados.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "dar_zoom_regiao_tela",
            "description": "Recorta e amplia em HD (lupa 2x com OCR) uma região da tela ('janela_ativa', 'esquerda', 'direita', 'topo', 'baixo', 'centro', 'quadrante_1..4') ou ao redor de um texto específico (busca_texto). Use SEMPRE que algum texto na tela parecer pequeno ou borrado.",
            "parameters": {
                "type": "object",
                "properties": {
                    "regiao": {"type": "string", "default": "janela_ativa"},
                    "busca_texto": {"type": "string", "default": ""},
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                    "largura": {"type": "integer"},
                    "altura": {"type": "integer"},
                    "fator": {"type": "number", "default": 2.0},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verificar_texto_na_tela",
            "description": "Verifica em segundo plano (tela inteira + varredura em 4 quadrantes ampliados com zoom e OCR) se um texto/elemento realmente está na tela, retornando coordenadas e recorte ampliado HD.",
            "parameters": {
                "type": "object",
                "properties": {
                    "texto_alvo": {"type": "string", "description": "Texto ou palavra para procurar e confirmar na tela."},
                },
                "required": ["texto_alvo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analisar_audio",
            "description": "Analisa e transcreve qualquer arquivo de áudio (.mp3, .wav, .ogg, .opus, .m4a, áudio do WhatsApp). Aceita caminho completo ou 'ultimo' para o áudio mais recente em Downloads.",
            "parameters": {
                "type": "object",
                "properties": {
                    "caminho": {"type": "string", "default": "ultimo"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analisar_video",
            "description": "Analisa um arquivo de vídeo (.mp4, .mkv, .mov, .webm): transcreve o áudio do vídeo e gera storyboard HD com timestamps dos quadros-chave para enxergar e compreender o vídeo completo. Aceita caminho ou 'ultimo'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "caminho": {"type": "string", "default": "ultimo"},
                    "max_frames": {"type": "integer", "default": 6},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ler_logs_erros",
            "description": "Lê os últimos registros de logs/erros.log, logs/jarvis.log ou logs/crash_cpp.log para diagnosticar falhas reais do J.A.R.V.I.S.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tipo": {"type": "string", "enum": ["erros", "geral", "crash"], "default": "erros"},
                    "linhas": {"type": "integer", "default": 60},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "desligar_jarvis",
            "description": "Encerra o aplicativo J.A.R.V.I.S.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

_CATEGORIAS = {
    "vision": {"inspecionar_janela_ativa", "analisar_tela_atual", "dar_zoom_regiao_tela", "verificar_texto_na_tela", "clicar_elemento_id", "interagir_elemento_ui", "apontar_na_tela", "obter_print_tela", "tirar_print"},
    "security": {"gerenciar_biometria_voz", "protocolo_seguranca_facial"},
    "desktop": {"controlar_navegador", "ler_conversa_whatsapp", "enviar_whatsapp", "digitar_texto", "pressionar_atalho", "controlar_mouse", "focar_janela", "abrir_teclado_virtual", "controlar_midia", "abrir_app", "fechar_app"},
    "documents": {"criar_pdf", "ler_arquivo", "analisar_audio", "analisar_video", "gerenciar_clipboard", "nota_rapida", "consultar_colecao"},
    "web_system": {"pesquisar_web", "executar_git_gh", "gerenciar_memoria", "evoluir_mente_jarvis", "gerenciar_skills", "sincronizar_memoria_nuvem", "diagnosticar_sistema", "agendar_lembrete", "status_pc", "buscar_no_pc", "gerenciar_sistema_arquivos", "executar_powershell", "desligar_jarvis"},
}

_NUCLEO_TOOLS = {
    "abrir_app",
    "fechar_app",
    "pesquisar_web",
    "usar_agent_browser",
    "gerenciar_memoria",
    "evoluir_mente_jarvis",
    "nota_rapida",
    "status_pc",
    "gerenciar_sistema_arquivos",
    "executar_powershell",
    "obter_print_tela",
    "analisar_tela_atual",
    "inspecionar_janela_ativa",
    "clicar_elemento_id",
    "enviar_whatsapp",
    "ler_conversa_whatsapp",
    "desligar_jarvis",
}

_GRUPOS_TOOL_SEARCH = (
    (("whatsapp", "whats", "zap", "mensagem", "conversa", "contato", "mandar", "enviar", "reagir", "rebater"), {"enviar_whatsapp", "ler_conversa_whatsapp", "inspecionar_janela_ativa", "clicar_elemento_id"}),
    (("tela", "clica", "clicar", "janela", "botao", "botão", "print", "foto", "captur", "olh", "vej", "ver ", "zoom", "ampli", "pequeno", "lupa", "aponta", "mostrar onde", "mouse", "digita", "atalho", "teclado"), {"inspecionar_janela_ativa", "analisar_tela_atual", "dar_zoom_regiao_tela", "verificar_texto_na_tela", "clicar_elemento_id", "interagir_elemento_ui", "apontar_na_tela", "obter_print_tela", "controlar_mouse", "digitar_texto", "pressionar_atalho", "focar_janela", "abrir_teclado_virtual"}),
    (("firefox", "navegador", "site", "aba", "url", "youtube", "google", "agent-browser", "legenda", "video do youtube", "vídeo do youtube", "reddit", "repositorio", "repositório", "openreel"), {"controlar_navegador", "usar_agent_browser", "usar_agent_reach", "inspecionar_janela_ativa", "clicar_elemento_id"}),
    (("pdf", "abnt", "trabalho", "redacao", "redação", "arquivo", "documento", "docx", "word", "excel", "planilha", "xlsx", "assinar", "juntar pdf", "extrair pagina", "copiar", "clipboard", "area de transferencia", "colecao", "coleção", "indexar", "apostila", "slide", "slides", "apresentacao", "apresentação", "powerpoint", "deck", "diagrama", "fluxograma", "mapa mental", "arquitetura", "qrcode", "qr code", "organizar downloads", "organizar pasta"), {"criar_pdf", "manipular_pdf", "criar_docx", "criar_planilha_excel", "criar_apresentacao", "criar_diagrama", "gerar_qrcode", "ler_arquivo", "gerenciar_clipboard", "consultar_colecao", "buscar_no_pc", "buscar_texto_arquivos", "organizar_pasta_cowork"}),
    (("pc", "ram", "cpu", "disco", "sistema", "powershell", "pasta", "html", "css", "js", "javascript", "python", "script", "codigo", "código", "pagina", "página", "site", "projeto", "criar", "crie", "salvar", "salve", "downloads", "download", "desktop", "documentos", "git", "github", "lembrete", "timer", "alerta", "volume", "musica", "música", "tarefa", "tarefas", "kanban", "pendente", "rotina", "rotinas", "bom dia", "modo foco", "teleprompter", "roteiro", "ripgrep", "procurar texto", "wifi", "wi-fi", "roteador", "ip", "lan", "rede", "ssh", "vps", "acordar pc", "wol", "sql", "banco de dados", "sqlite", "testar codigo", "validar projeto", "programar", "segundo plano", "multitarefa", "opencode", "refator", "arquitetura", "debug", "depur"), {"diagnosticar_sistema", "agendar_lembrete", "executar_git_gh", "buscar_no_pc", "buscar_texto_arquivos", "gerenciar_sistema_arquivos", "executar_powershell", "controlar_midia", "gerenciar_tarefas", "gerenciar_rotinas", "abrir_teleprompter", "escanear_rede_wifi", "acordar_pc_wol", "executar_ssh_remoto", "consultar_sql_local", "mapear_projeto_codigo", "validar_projeto_codigo", "delegar_opencode", "listar_tarefas_background"}),
    (("financa", "finança", "gastei", "gasto", "despesa", "receita", "saldo", "pix", "dinheiro", "crm", "contato", "apelido", "agenda", "compromisso", "reuniao", "reunião", "calendario", "calendário", "ics", "keep", "nota", "post", "legenda", "hashtag", "seo", "auditar site", "acompanhar tela", "observar tela", "pensieve", "o que eu estava vendo", "clipe", "clipes", "zoom", "recordly"), {"gerenciar_financas", "gerenciar_contatos_crm", "gerenciar_agenda", "gerenciar_notas_keep", "gerenciar_posts", "auditar_seo_site", "observar_tela_continuo", "buscar_memoria_visual", "cortar_clipes_video", "gravar_tela_zoom"}),
    (("voz", "rosto", "facial", "seguranca", "segurança", "biometria", "drive", "nuvem", "sincroniz", "skill", "plugin", "plugins", "mcp", "remoto", "tailscale", "conectar", "baixar plugin", "excalidraw"), {"gerenciar_biometria_voz", "protocolo_seguranca_facial", "sincronizar_memoria_nuvem", "gerenciar_skills", "gerenciar_mcp_plugins"}),
    (("traduz", "tradução", "traducao", "ingles", "inglês", "espanhol", "pesquisa profunda", "perplexity", "fontes", "transcrev", "audio", "áudio", "mp3", "wav", "ogg", "opus", "m4a", "ouvir", "escute", "escuta", "video", "vídeo", "mp4", "mkv", "mov", "assistir", "reuniao", "reunião", "podcast", "auditar", "auditoria", "vulnerabilidade", "alternativa", "gratis", "grátis", "open source", "opensource", "gws", "google workspace", "gmail", "agenda", "upscale", "melhorar imagem", "aumentar resolucao", "aumentar resolução", "gravar tela", "grava tela", "gravacao de tela", "gravação de tela", "video da tela", "vídeo da tela", "editar video", "cortar video", "extrair audio", "comprimir video", "reels", "shorts", "ffmpeg"), {"analisar_audio", "analisar_video", "traduzir_texto", "pesquisa_profunda", "transcrever_arquivo_audio", "gerar_podcast_resumo", "auditar_codigo_seguranca", "consultar_alternativa_opensource", "executar_google_workspace_cli", "melhorar_imagem_upscale", "gravar_tela_video", "editar_video_ffmpeg"}),
    (("e-mail", "email", "e mail", "smtp", "correio eletronico", "correio eletrônico", "mensagem eletronica", "mensagem eletrônica"), {"enviar_email"}),
    (("clima", "tempo", "previsao", "previsão", "temperatura", "chuva", "graus"), {"pesquisar_web"}),
)


_NUCLEO_CHAT_LEVE = {
    "gerenciar_memoria",
    "evoluir_mente_jarvis",
    "pesquisar_web",
    "abrir_app",
}

_VERBOS_ACAO_TOOLS = (
    "abr", "fech", "encerr", "mat", "execut", "rod", "cri", "salv", "apag", "delet", "mov", "copi",
    "mand", "envi", "clic", "digit", "pesquis", "busc", "procur", "olh", "vej", "ve",
    "mostr", "tir", "grav", "toc", "paus", "aument", "diminu", "deslig", "reinici",
    "lembr", "anot", "agend", "lê", "leia", "ler ", "analis", "faz", "faç",
)


def selecionar_ferramentas_para_texto(texto: str, usar_visao=False) -> list[dict]:
    """Tool Search dinâmico enxuto: envia apenas 4 tools em chat casual (~75% menos tokens) e ativa grupos certos sob demanda."""
    t = str(texto or "").lower()
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii")
    especificas = set()
    if usar_visao:
        especificas.update({"inspecionar_janela_ativa", "dar_zoom_regiao_tela", "verificar_texto_na_tela", "clicar_elemento_id", "interagir_elemento_ui", "apontar_na_tela", "digitar_texto", "pressionar_atalho", "enviar_whatsapp"})
    for palavras, grupo in _GRUPOS_TOOL_SEARCH:
        if any(p in t for p in palavras):
            especificas.update(grupo)
    # Conversa casual sem intenção de ação no PC -> envia apenas 4 ferramentas leves (economiza ~1.300 tokens por turno!)
    if not especificas and not usar_visao and not any(v in t for v in _VERBOS_ACAO_TOOLS):
        selecionadas = [item for item in TOOLS_SCHEMA if item["function"]["name"] in _NUCLEO_CHAT_LEVE]
        return selecionadas or list(TOOLS_SCHEMA[:4])
    # Prioriza ferramentas específicas da intenção + núcleo compacto (teto de 18 tools para não estourar TPM gratuito)
    permitidas = set(especificas)
    for n in _NUCLEO_TOOLS:
        if len(permitidas) < 18 or n in ("enviar_whatsapp", "inspecionar_janela_ativa", "clicar_elemento_id", "gerenciar_sistema_arquivos", "obter_print_tela", "analisar_tela_atual", "abrir_app", "fechar_app", "pesquisar_web", "executar_powershell"):
            permitidas.add(n)
    selecionadas = [item for item in TOOLS_SCHEMA if item["function"]["name"] in permitidas]
    return selecionadas or list(TOOLS_SCHEMA)


def selecionar_ferramentas_ollama(texto: str, permitidas: set[str] | frozenset[str]) -> list[dict]:
    """Seleciona até 5 schemas locais ultracompactos para tool-calling nativo no Ollama (1B-3B em CPU)."""
    t = str(texto or "").lower()
    if not any(v in t for v in _VERBOS_ACAO_TOOLS) and not any(
        k in t for k in ("ram", "cpu", "bateria", "pc", "nota", "lembrete", "arquivo", "pasta", "pdf", "print", "volume", "musica", "música", "memoria", "memória")
    ):
        return []
    base = selecionar_ferramentas_para_texto(texto, usar_visao=False)
    filtradas = [item for item in base if item["function"]["name"] in permitidas]
    if not filtradas:
        filtradas = [item for item in TOOLS_SCHEMA if item["function"]["name"] in permitidas]
    return filtradas[:5]


def resposta_estruturada(ok, resumo, dados=None, proximo_passo=""):
    """Contrato padrão de retorno das ferramentas: {ok, resumo, dados, proximo_passo}."""
    return {
        "ok": bool(ok),
        "resumo": str(resumo or "").strip(),
        "dados": dados if isinstance(dados, dict) else {},
        "proximo_passo": str(proximo_passo or "").strip(),
    }


def listar_catalogo_ferramentas(categoria=""):
    """Descoberta compacta sob demanda inspirada em general-mcp-toolkit."""
    cat = (categoria or "").strip().lower()
    permitidas = _CATEGORIAS.get(cat) if cat else None
    catalogo = {}
    for item in TOOLS_SCHEMA:
        fn = item["function"]
        nome = fn["name"]
        if permitidas is None or nome in permitidas:
            catalogo[nome] = fn["description"]
    return catalogo


def executar_ferramenta_estruturada(nome, args=None, on_shutdown=None):
    """Dispatcher único com hooks PreToolUse/PostToolUse, contrato estruturado e dicas de recuperação."""
    from core.hooks import post_tool_use, pre_tool_use

    args = args if isinstance(args, dict) else {}
    chk_pre = pre_tool_use(nome, args)
    if not chk_pre.get("permitir", True):
        return post_tool_use(
            nome,
            args,
            resposta_estruturada(False, chk_pre.get("motivo") or f"Execução de '{nome}' bloqueada pelo hook de segurança."),
        )
    res_final = _despachar_ferramenta_interna(nome, args, on_shutdown=on_shutdown)
    try:
        from core.logger import log_aviso, log_evento

        if res_final.get("ok"):
            log_evento("tools", f"OK {nome} -> {str(res_final.get('resumo') or '')[:140]}")
        else:
            log_aviso("tools", f"FAIL {nome} args={str(args)[:180]} -> {str(res_final.get('resumo') or '')[:220]}")
    except Exception:
        pass
    return post_tool_use(nome, args, res_final)


def _despachar_ferramenta_interna(nome, args, on_shutdown=None):
    try:
        if nome == "inspecionar_janela_ativa":
            with controle_visual(rotulo="JARVIS • Raio-X"):
                dados = inspecionar_janela_ativa(
                    incluir_screenshot=bool(args.get("incluir_screenshot", True)),
                    set_of_mark=bool(args.get("set_of_mark", True)),
                    use_dom=bool(args.get("use_dom", False)),
                    app_alvo=args.get("app_alvo") or None,
                )
            texto = formatar_inspecao_texto(dados)
            dados["texto"] = texto
            return resposta_estruturada(
                True,
                texto,
                dados=dados,
                proximo_passo="Use clicar_elemento_id(id) com o número da caixa Set-of-Mark desejada.",
            )

        if nome == "clicar_elemento_id":
            res = clicar_elemento_id(
                args.get("id"),
                acao=args.get("acao", "clicar"),
                texto=args.get("texto", ""),
                pressionar_enter=bool(args.get("pressionar_enter", False)),
            )
            ok = not res.startswith(("ID de elemento inválido", "Elemento ["))
            dica = "" if ok else "Execute inspecionar_janela_ativa(set_of_mark=True) para atualizar os IDs."
            return resposta_estruturada(ok, res, proximo_passo=dica)

        if nome == "interagir_elemento_ui":
            res = interagir_elemento_ui(
                args.get("nome_ou_tipo", ""),
                acao=args.get("acao", "clicar"),
                texto=args.get("texto", ""),
                pressionar_enter=bool(args.get("pressionar_enter", False)),
            )
            ok = "não encontrado" not in res.lower()
            dica = "" if ok else "Chame inspecionar_janela_ativa(set_of_mark=True) e use clicar_elemento_id."
            return resposta_estruturada(ok, res, proximo_passo=dica)

        if nome in ("obter_print_tela", "tirar_print"):
            salvar = True if nome == "tirar_print" else bool(args.get("salvar_arquivo", True))
            anotar = False if nome == "tirar_print" else bool(args.get("anotar_elementos", False))
            dados = obter_print_tela(salvar_arquivo=salvar, anotar_elementos=anotar)
            return resposta_estruturada(True, dados["texto"], dados=dados)

        if nome == "controlar_navegador":
            res = controlar_navegador(
                acao=args.get("acao", "ler_pagina"),
                alvo=args.get("alvo", ""),
                texto=args.get("texto", ""),
                porta_marionette=int(args.get("porta_marionette", 2828)),
            )
            if isinstance(res, dict):
                return resposta_estruturada(True, res.get("texto", ""), dados=res)
            return resposta_estruturada(True, str(res))

        if nome == "ler_conversa_whatsapp":
            return resposta_estruturada(True, ler_conversa_whatsapp(contato=args.get("contato", "")))

        if nome == "enviar_whatsapp":
            res = enviar_whatsapp(
                contato=args.get("contato", ""),
                mensagem=args.get("mensagem", ""),
                elemento_id=args.get("elemento_id"),
            )
            # Checagem POSITIVA: só é sucesso se a tool confirmou o envio. Qualquer outro texto = falha.
            ok = str(res).startswith("Mensagem enviada para '")
            dica = "" if ok else "Chame inspecionar_janela_ativa(set_of_mark=True) para identificar o ID do contato na tela."
            return resposta_estruturada(ok, res, proximo_passo=dica)

        if nome == "digitar_texto":
            return resposta_estruturada(True, digitar_texto(args.get("texto", ""), bool(args.get("pressionar_enter", False))))

        if nome == "pressionar_atalho":
            return resposta_estruturada(True, pressionar_atalho(args.get("teclas", [])))

        if nome == "controlar_mouse":
            res = controlar_mouse(
                args.get("acao", ""),
                x=args.get("x"),
                y=args.get("y"),
                cliques=args.get("cliques", 1),
                scroll=args.get("scroll", 0),
            )
            return resposta_estruturada(not res.startswith("Ação de mouse desconhecida"), res)

        if nome == "focar_janela":
            res = focar_janela(args.get("titulo", ""))
            return resposta_estruturada(res["ok"], res["resumo"])

        if nome == "apontar_na_tela":
            res_ap = apontar_na_tela(
                args.get("x", 0),
                args.get("y", 0),
                rotulo=args.get("rotulo", "Clique aqui"),
                duracao_s=args.get("duracao_s", 2.0),
            )
            return resposta_estruturada(True, res_ap)

        if nome == "abrir_teclado_virtual":
            return resposta_estruturada(True, abrir_teclado_virtual())

        if nome == "criar_apresentacao":
            res_ap = criar_apresentacao(
                args.get("titulo", "Apresentação"),
                args.get("slides", ""),
                nome_arquivo=args.get("nome_arquivo", "apresentacao.html"),
                local=args.get("local", "desktop"),
            )
            return resposta_estruturada(True, res_ap)

        if nome == "editar_video_ffmpeg":
            from core.tools.integrations import editar_video_ffmpeg

            rev = editar_video_ffmpeg(
                args.get("caminho_video", ""),
                acao=args.get("acao", "cortar"),
                inicio=args.get("inicio", "00:00:00"),
                fim=args.get("fim", ""),
            )
            return resposta_estruturada(rev.startswith("Edição '"), rev)

        if nome == "criar_pdf":
            res = criar_pdf(
                args.get("titulo", "Documento"),
                args.get("conteudo", ""),
                nome_arquivo=args.get("nome_arquivo", "documento.pdf"),
                local=args.get("local", "desktop"),
                abnt=bool(args.get("abnt", True)),
            )
            return resposta_estruturada(True, res)

        if nome == "ler_arquivo":
            res = _ler_arquivo_markitdown(args.get("caminho", ""))
            return resposta_estruturada(not res.startswith(("Arquivo não encontrado", "Bloqueado:")), res)

        if nome == "pesquisar_web":
            res = _buscar_web_ddg(args.get("consulta", ""), extrair_conteudo=bool(args.get("extrair_conteudo", False)))
            # Sucesso só com resultados reais ("- título: …"); "Nenhum resultado"/erro = ok=False.
            return resposta_estruturada(str(res).startswith("- "), res)

        if nome == "executar_git_gh":
            res = executar_git_gh(args.get("comando", ""))
            return resposta_estruturada(not res.startswith(("Apenas comandos", "CLI ", "Comando inválido")), res)

        if nome == "gerenciar_memoria":
            return resposta_estruturada(True, gerenciar_memoria(args.get("acao", "listar"), args.get("conteudo", ""), args.get("categoria", "geral"), chave=args.get("chave", "")))

        if nome == "diagnosticar_sistema":
            return resposta_estruturada(True, diagnosticar_sistema())

        if nome == "gerenciar_clipboard":
            return resposta_estruturada(True, gerenciar_clipboard(args.get("acao", "ler"), args.get("texto", "")))

        if nome == "nota_rapida":
            return resposta_estruturada(True, nota_rapida(args.get("acao", "salvar"), args.get("texto", ""), args.get("titulo", "")))

        if nome == "agendar_lembrete":
            return resposta_estruturada(
                True,
                agendar_lembrete(
                    acao=args.get("acao", "criar"),
                    texto=args.get("texto", ""),
                    minutos=args.get("minutos", 0),
                    horario=args.get("horario", ""),
                ),
            )

        if nome == "status_pc":
            return resposta_estruturada(True, status_pc())

        if nome == "controlar_midia":
            res = controlar_midia(args.get("acao", "play_pause"))
            return resposta_estruturada(res["ok"], res["resumo"])

        if nome == "abrir_app":
            res = abrir_app(args.get("alvo", ""), tipo=args.get("tipo", "app"))
            return resposta_estruturada(res["ok"], res["resumo"])

        if nome == "fechar_app":
            res = fechar_app(args.get("alvo", ""), forcar=bool(args.get("forcar", False)))
            return resposta_estruturada(res["ok"], res["resumo"])

        if nome == "buscar_no_pc":
            return resposta_estruturada(True, buscar_no_pc(args.get("termo", "")))

        if nome == "gerenciar_sistema_arquivos":
            from core.tools.web_system import gerenciar_sistema_arquivos_estruturado

            # ok vem da operação REAL (releitura/existência verificada), nunca presumido.
            return gerenciar_sistema_arquivos_estruturado(
                args.get("operacao") or args.get("acao") or "",
                local=args.get("local") or args.get("caminho") or "desktop",
                nome=args.get("nome", ""),
                conteudo=args.get("conteudo", ""),
                confirmar=args.get("confirmar", ""),
            )

        if nome == "enviar_email":
            anexo = args.get("anexo", "")
            if anexo and (".." in str(anexo).split("/") or ".." in str(anexo).split("\\")):
                return resposta_estruturada(
                    False,
                    "Anexo não permitido: caminho contém segmentos '..' (path traversal).",
                    dados={"configurado": False},
                )
            return resposta_estruturada(
                False,
                "E-mail não configurado: defina EMAIL_SMTP_HOST, EMAIL_SMTP_USER e EMAIL_SMTP_PASS no ambiente para enviar.",
                dados={"configurado": False},
                proximo_passo="Configure as variáveis de ambiente de SMTP e reinicie o J.A.R.V.I.S.",
            )

        if nome == "executar_powershell":
            res = executar_powershell(args.get("comando", ""), confirmar=args.get("confirmar", ""))
            if isinstance(res, dict) and "ok" in res:
                return res
            return resposta_estruturada(True, str(res))

        if nome == "analisar_tela_atual":
            dados = analisar_tela_atual(foco=args.get("foco", "tela"))
            return resposta_estruturada(True, dados.get("texto", "Tela capturada."), dados=dados)

        if nome == "gerenciar_biometria_voz":
            from core.voice_auth import cadastrar_voz_dono, executar_teste_voz, voice_auth_ativo, voz_cadastrada

            acao_v = str(args.get("acao", "testar")).strip().lower()
            if acao_v == "status":
                st = f"Verificação de voz: {'ativa' if voice_auth_ativo() else 'desativada'}. Perfil vocal: {'cadastrado' if voz_cadastrada() else 'não cadastrado'}."
                return resposta_estruturada(True, st)
            res_v = cadastrar_voz_dono() if acao_v == "cadastrar" else executar_teste_voz()
            return resposta_estruturada(bool(res_v.get("ok")), res_v.get("mensagem", "Teste de voz concluído."), dados=res_v)

        if nome == "protocolo_seguranca_facial":
            from core.vision_auth import cadastrar_rosto_dono, executar_protocolo_seguranca, face_auth_ativo, rosto_cadastrado

            acao_f = str(args.get("acao", "verificar")).strip().lower()
            if acao_f == "status":
                st = f"Verificação facial: {'ativa' if face_auth_ativo() else 'desativada'}. Rosto de referência: {'cadastrado' if rosto_cadastrado() else 'não cadastrado'}."
                return resposta_estruturada(True, st)
            if acao_f == "cadastrar":
                res_f = cadastrar_rosto_dono(senha_cofre=str(args.get("senha_cofre") or ""))
                return resposta_estruturada(bool(res_f.get("ok")), res_f.get("mensagem") or res_f.get("erro", "Cadastro concluído."), dados=res_f)
            res_p = executar_protocolo_seguranca(senha_cofre=str(args.get("senha_cofre") or ""))
            return resposta_estruturada(bool(res_p.get("autorizado")), res_p.get("mensagem", "Protocolo concluído."), dados=res_p)

        if nome == "evoluir_mente_jarvis":
            from core.persona import registrar_na_mente

            res_m = registrar_na_mente(args.get("secao", "senso_de_humor"), args.get("conteudo", ""))
            return resposta_estruturada(bool(res_m.get("ok")), res_m.get("mensagem", "Mente atualizada."), dados=res_m)

        if nome == "consultar_colecao":
            from core.doc_collections import buscar_em_colecao, indexar_arquivo_colecao, listar_colecoes

            acao_c = str(args.get("acao", "buscar")).strip().lower()
            if acao_c == "listar":
                rc = listar_colecoes()
            elif acao_c == "indexar":
                rc = indexar_arquivo_colecao(args.get("caminho", ""), colecao=args.get("colecao", "geral"))
            else:
                rc = buscar_em_colecao(args.get("consulta", ""), colecao=args.get("colecao", ""))
            return resposta_estruturada(bool(rc.get("ok")), rc.get("mensagem", "Concluído."), dados=rc)

        if nome == "gerenciar_skills":
            from core.skills import criar_skill, listar_skills

            acao_s = str(args.get("acao", "listar")).strip().lower()
            if acao_s == "criar":
                rs = criar_skill(
                    args.get("nome", ""),
                    args.get("descricao", ""),
                    args.get("instrucoes", ""),
                    gatilhos=args.get("gatilhos", ""),
                )
                return resposta_estruturada(bool(rs.get("ok")), rs.get("mensagem", "Skill criada."), dados=rs)
            sks = listar_skills()
            resumo_sk = "Skills disponíveis: " + ", ".join(f"{s['name']} ({s['description'][:60]})" for s in sks)
            return resposta_estruturada(True, resumo_sk, dados={"skills": [s["name"] for s in sks]})

        if nome == "traduzir_texto":
            from core.tools.integrations import traduzir_texto

            rt = traduzir_texto(args.get("texto", ""), destino=args.get("destino", "en"), origem=args.get("origem", "auto"))
            return resposta_estruturada(not rt.startswith(("No momento", "Não ", "Informe ")), rt)

        if nome == "pesquisa_profunda":
            from core.tools.integrations import pesquisa_profunda

            rp = pesquisa_profunda(args.get("consulta", ""), max_fontes=int(args.get("max_fontes", 3)))
            return resposta_estruturada(not rp.startswith(("No momento", "Erro ", "Biblioteca ", "Nenhum ")), rp)

        if nome == "transcrever_arquivo_audio":
            from core.tools.integrations import transcrever_arquivo_audio

            rtr = transcrever_arquivo_audio(args.get("caminho_arquivo", ""), salvar_em_notas=bool(args.get("salvar_em_notas", False)))
            return resposta_estruturada(rtr.startswith("Transcrição de"), rtr)

        if nome == "gerar_podcast_resumo":
            from core.tools.integrations import gerar_podcast_resumo

            rpod = gerar_podcast_resumo(args.get("texto", ""), nome_arquivo=args.get("nome_arquivo", ""))
            return resposta_estruturada(rpod.startswith("Áudio-resumo"), rpod)

        if nome == "auditar_codigo_seguranca":
            from core.tools.integrations import auditar_codigo_seguranca

            rau = auditar_codigo_seguranca(args.get("caminho", ""))
            return resposta_estruturada(not rau.startswith("Caminho não encontrado"), rau)

        if nome == "consultar_alternativa_opensource":
            from core.tools.integrations import consultar_alternativa_opensource

            return resposta_estruturada(True, consultar_alternativa_opensource(args.get("termo", "")))

        if nome == "melhorar_imagem_upscale":
            from core.tools.integrations import melhorar_imagem_upscale

            rup = melhorar_imagem_upscale(args.get("caminho_imagem", ""), escala=int(args.get("escala", 2)))
            return resposta_estruturada(rup.startswith("Imagem ampliada"), rup)

        if nome == "gravar_tela_video":
            from core.tools.integrations import gravar_tela_video

            rgr = gravar_tela_video(
                duracao_s=int(args.get("duracao_s", 10)),
                fps=int(args.get("fps", 15)),
                nome_arquivo=args.get("nome_arquivo", ""),
            )
            return resposta_estruturada(rgr.startswith("Gravação de tela"), rgr)

        if nome == "executar_google_workspace_cli":
            from core.tools.integrations import executar_google_workspace_cli

            rgw = executar_google_workspace_cli(args.get("comando", ""))
            return resposta_estruturada(not rgw.startswith(("No momento", "O Google Workspace", "Subcomando ", "Erro ")), rgw)

        if nome == "gerenciar_mcp_plugins":
            acao_mp = str(args.get("acao", "listar_plugins")).strip().lower()
            if acao_mp == "listar_mcp":
                from core.mcp_client import listar_servidores_mcp

                servs = listar_servidores_mcp()
                if not servs:
                    return resposta_estruturada(True, "Nenhum servidor MCP conectado ainda. Abra a aba Hub -> Servidores MCP para conectar.")
                txt = "Servidores MCP: " + ", ".join(f"{s['name']} ({s['transport']}, {'ativo' if s['enabled'] else 'pausado'})" for s in servs)
                return resposta_estruturada(True, txt, dados={"servidores": servs})
            if acao_mp == "descobrir_mcp":
                from core.mcp_client import MCPClientManager

                mapa = MCPClientManager().descobrir_ferramentas(servidor=args.get("servidor") or None)
                resumo_m = "; ".join(f"{k}: {', '.join(t['name'] for t in v[:8])}" for k, v in mapa.items()) or "Nenhuma ferramenta MCP encontrada."
                return resposta_estruturada(True, resumo_m, dados={"mapa": mapa})
            if acao_mp == "chamar_mcp":
                from core.mcp_client import MCPClientManager

                res_call = MCPClientManager().chamar_ferramenta(
                    args.get("servidor", ""),
                    args.get("ferramenta", ""),
                    argumentos=args.get("argumentos") if isinstance(args.get("argumentos"), dict) else {},
                )
                return resposta_estruturada(bool(res_call.get("ok")), res_call.get("texto") or "Chamada MCP concluída.", dados=res_call)
            if acao_mp == "instalar_plugin":
                from core.plugins import instalar_plugin_catalogo

                rp = instalar_plugin_catalogo(args.get("plugin_id", ""))
                return resposta_estruturada(bool(rp.get("ok")), rp.get("mensagem", "Concluído."), dados=rp)
            if acao_mp == "baixar_plugin":
                from core.plugins import baixar_plugin_url

                rb = baixar_plugin_url(args.get("url", ""), nome=args.get("plugin_id", ""))
                return resposta_estruturada(bool(rb.get("ok")), rb.get("mensagem", "Concluído."), dados=rb)
            if acao_mp == "status_remoto":
                import os
                from core.remote_bridge import descobrir_enderecos_remotos

                end = descobrir_enderecos_remotos(porta=int(os.getenv("JARVIS_REMOTE_PORT", "8765")))
                msg = f"Painel Remoto — Local: {end['local']}"
                if end.get("lan"):
                    msg += f" | Wi-Fi LAN: {end['lan']}"
                if end.get("tailscale"):
                    msg += f" | Tailscale: {end['tailscale']}"
                return resposta_estruturada(True, msg, dados=end)
            from core.plugins import listar_plugins_status

            st_pl = listar_plugins_status()
            nomes_cat = ", ".join(f"{p['id']} ({'instalado' if p['instalado'] else 'disponível'})" for p in st_pl["catalogo"])
            return resposta_estruturada(True, f"Plugins do catálogo: {nomes_cat}", dados=st_pl)

        if nome == "usar_agent_browser":
            from core.tools.integrations import usar_agent_browser

            res_ab = usar_agent_browser(
                acao=args.get("acao", "ler_url"),
                alvo=args.get("alvo", ""),
                texto=args.get("texto", ""),
            )
            ok_ab = not res_ab.startswith(("Erro", "Falha", "Tempo limite", "No momento", "CLI agent-browser", "Ação inválida", "Não foi possível"))
            return resposta_estruturada(ok_ab, res_ab)

        if nome == "usar_agent_reach":
            from core.tools.integrations import usar_agent_reach

            res_ar = usar_agent_reach(
                canal=args.get("canal", "youtube"),
                acao=args.get("acao", "search"),
                alvo=args.get("alvo", ""),
            )
            ok_ar = not res_ar.startswith(("Erro", "Tempo limite", "No momento", "CLI agent-reach", "Canal "))
            return resposta_estruturada(ok_ar, res_ar)

        if nome == "gerenciar_tarefas":
            from core.jarvis_tasks import gerenciar_tarefas

            rt = gerenciar_tarefas(
                acao=args.get("acao", "listar"),
                titulo=args.get("titulo", ""),
                projeto=args.get("projeto", "Geral"),
                status=args.get("status", ""),
                prioridade=args.get("prioridade", "media"),
                prazo=args.get("prazo", ""),
                descricao=args.get("descricao", ""),
                tarefa_id=int(args.get("tarefa_id") or 0),
            )
            return resposta_estruturada(bool(rt.get("ok")), rt.get("mensagem", "Concluído."), dados=rt)

        if nome == "gerenciar_rotinas":
            from core.jarvis_tasks import gerenciar_rotinas

            rr = gerenciar_rotinas(
                acao=args.get("acao", "listar"),
                nome=args.get("nome", ""),
                descricao=args.get("descricao", ""),
                passos=args.get("passos"),
            )
            return resposta_estruturada(bool(rr.get("ok")), rr.get("mensagem", "Concluído."), dados=rr)

        if nome == "abrir_teleprompter":
            from core.teleprompter import abrir_teleprompter

            msg_tp = abrir_teleprompter(
                texto=args.get("texto", ""),
                velocidade=float(args.get("velocidade") or 1.0),
                tamanho_fonte=int(args.get("tamanho_fonte") or 24),
            )
            return resposta_estruturada(not msg_tp.startswith("Informe"), msg_tp)

        if nome == "criar_docx":
            res_dx = criar_docx(
                titulo=args.get("titulo", "Documento"),
                conteudo=args.get("conteudo", ""),
                nome_arquivo=args.get("nome_arquivo", "documento.docx"),
                local=args.get("local", "desktop"),
                abnt=bool(args.get("abnt", True)),
            )
            return resposta_estruturada(True, res_dx)

        if nome == "criar_diagrama":
            res_dg = criar_diagrama(
                titulo=args.get("titulo", "Diagrama"),
                nos=args.get("nos", ""),
                tipo=args.get("tipo", "fluxograma"),
                nome_arquivo=args.get("nome_arquivo", "diagrama.html"),
                local=args.get("local", "desktop"),
            )
            return resposta_estruturada(True, res_dg)

        if nome == "gerar_qrcode":
            res_qr = gerar_qrcode(
                conteudo=args.get("conteudo", ""),
                nome_arquivo=args.get("nome_arquivo", "qrcode_jarvis.png"),
                local=args.get("local", "desktop"),
            )
            return resposta_estruturada(not res_qr.startswith("Informe"), res_qr)

        if nome == "buscar_texto_arquivos":
            res_rg = buscar_texto_arquivos(args.get("termo", ""), pasta=args.get("pasta", "."))
            return resposta_estruturada(not res_rg.startswith(("Informe", "Pasta não", "Erro", "Ripgrep")), res_rg)

        if nome == "escanear_rede_wifi":
            from core.tools.network_remote import escanear_rede_wifi

            rw = escanear_rede_wifi(resolver_nomes=bool(args.get("resolver_nomes", True)))
            return resposta_estruturada(bool(rw.get("ok")), rw.get("mensagem", "Concluído."), dados=rw)

        if nome == "acordar_pc_wol":
            from core.tools.network_remote import acordar_pc_wol

            msg_wol = acordar_pc_wol(args.get("mac", ""), broadcast=args.get("broadcast", "255.255.255.255"), porta=int(args.get("porta") or 9))
            return resposta_estruturada(msg_wol.startswith("Pacote"), msg_wol)

        if nome == "executar_ssh_remoto":
            from core.tools.network_remote import executar_ssh_remoto

            res_ssh = executar_ssh_remoto(args.get("host", ""), args.get("usuario", ""), args.get("comando", ""), porta=int(args.get("porta") or 22))
            return resposta_estruturada(not res_ssh.startswith(("Informe", "Host ", "Cliente ", "SSH retornou", "Tempo limite", "Erro")), res_ssh)

        if nome == "gerenciar_financas":
            from core.life_suite import gerenciar_financas

            rf = gerenciar_financas(
                acao=args.get("acao", "resumo"),
                tipo=args.get("tipo", "despesa"),
                valor=float(args.get("valor") or 0),
                categoria=args.get("categoria", "Geral"),
                descricao=args.get("descricao", ""),
                forma_pagamento=args.get("forma_pagamento", ""),
                mes=args.get("mes", ""),
                lancamento_id=int(args.get("lancamento_id") or 0),
            )
            return resposta_estruturada(bool(rf.get("ok")), rf.get("mensagem", "Concluído."), dados=rf)

        if nome == "gerenciar_contatos_crm":
            from core.life_suite import gerenciar_contatos_crm

            rc = gerenciar_contatos_crm(
                acao=args.get("acao", "listar"),
                nome=args.get("nome", ""),
                apelidos=args.get("apelidos", ""),
                categoria=args.get("categoria", "geral"),
                telefone=args.get("telefone", ""),
                notas=args.get("notas", ""),
                followup=args.get("followup", ""),
                contato_id=int(args.get("contato_id") or 0),
            )
            return resposta_estruturada(bool(rc.get("ok")), rc.get("mensagem", "Concluído."), dados=rc)

        if nome == "gerenciar_agenda":
            from core.life_suite import gerenciar_agenda

            ra = gerenciar_agenda(
                acao=args.get("acao", "listar"),
                titulo=args.get("titulo", ""),
                data_hora=args.get("data_hora", ""),
                duracao_min=int(args.get("duracao_min") or 60),
                local_evento=args.get("local_evento", ""),
                notas=args.get("notas", ""),
                evento_id=int(args.get("evento_id") or 0),
            )
            return resposta_estruturada(bool(ra.get("ok")), ra.get("mensagem", "Concluído."), dados=ra)

        if nome == "gerenciar_notas_keep":
            from core.life_suite import gerenciar_notas_keep

            rk = gerenciar_notas_keep(
                acao=args.get("acao", "listar"),
                titulo=args.get("titulo", ""),
                conteudo=args.get("conteudo", ""),
                cor=args.get("cor", "cyan"),
                tags=args.get("tags", ""),
                fixada=bool(args.get("fixada", False)),
                nota_id=int(args.get("nota_id") or 0),
            )
            return resposta_estruturada(bool(rk.get("ok")), rk.get("mensagem", "Concluído."), dados=rk)

        if nome == "gerenciar_posts":
            from core.life_suite import gerenciar_posts

            rp = gerenciar_posts(
                acao=args.get("acao", "listar"),
                titulo=args.get("titulo", ""),
                plataforma=args.get("plataforma", "instagram"),
                legenda=args.get("legenda", ""),
                hashtags=args.get("hashtags", ""),
                data_agendada=args.get("data_agendada", ""),
                post_id=int(args.get("post_id") or 0),
            )
            return resposta_estruturada(bool(rp.get("ok")), rp.get("mensagem", "Concluído."), dados=rp)

        if nome == "consultar_sql_local":
            from core.life_suite import consultar_sql_local

            rs = consultar_sql_local(consulta=args.get("consulta", ""), caminho_db=args.get("caminho_db", ""))
            return resposta_estruturada(bool(rs.get("ok")), rs.get("mensagem", "Concluído."), dados=rs)

        if nome == "manipular_pdf":
            from core.creator_suite import manipular_pdf

            rmp = manipular_pdf(
                acao=args.get("acao", "info"),
                arquivos=args.get("arquivos", ""),
                paginas=args.get("paginas", ""),
                angulo=int(args.get("angulo") or 90),
                assinatura=args.get("assinatura", ""),
                nome_saida=args.get("nome_saida", ""),
                local=args.get("local", "desktop"),
            )
            return resposta_estruturada(not rmp.startswith(("Informe", "Intervalo", "Ação inválida")), rmp)

        if nome == "criar_planilha_excel":
            from core.creator_suite import criar_planilha_excel

            rxl = criar_planilha_excel(
                titulo=args.get("titulo", "Planilha"),
                colunas=args.get("colunas") or [],
                linhas=args.get("linhas") or [],
                nome_arquivo=args.get("nome_arquivo", "planilha_jarvis.xlsx"),
                local=args.get("local", "desktop"),
            )
            return resposta_estruturada(True, rxl)

        if nome == "cortar_clipes_video":
            from core.creator_suite import cortar_clipes_video

            rcl = cortar_clipes_video(
                caminho_video=args.get("caminho_video", ""),
                duracao_clipe_s=int(args.get("duracao_clipe_s") or 30),
                max_clipes=int(args.get("max_clipes") or 3),
                vertical_9x16=bool(args.get("vertical_9x16", True)),
            )
            return resposta_estruturada(not rcl.startswith(("Vídeo não", "FFmpeg não", "Não foi possível")), rcl)

        if nome == "gravar_tela_zoom":
            from core.creator_suite import gravar_tela_zoom

            rgz = gravar_tela_zoom(
                duracao_s=int(args.get("duracao_s") or 8),
                fps=int(args.get("fps") or 12),
                zoom=float(args.get("zoom") or 1.35),
                nome_arquivo=args.get("nome_arquivo", ""),
            )
            return resposta_estruturada(not rgz.startswith(("Erro", "Gravação finalizada mas")), rgz)

        if nome == "auditar_seo_site":
            from core.creator_suite import auditar_seo_site

            rseo = auditar_seo_site(args.get("url", ""))
            return resposta_estruturada(bool(rseo.get("ok")), rseo.get("mensagem", "Concluído."), dados=rseo)

        if nome == "organizar_pasta_cowork":
            from core.creator_suite import organizar_pasta_cowork

            rcw = organizar_pasta_cowork(pasta=args.get("pasta", "downloads"), aplicar=bool(args.get("aplicar", False)))
            return resposta_estruturada(bool(rcw.get("ok")), rcw.get("mensagem", "Concluído."), dados=rcw)

        if nome == "observar_tela_continuo":
            from core.creator_suite import observar_tela_continuo

            robs = observar_tela_continuo(duracao_s=int(args.get("duracao_s") or 10), intervalo_s=float(args.get("intervalo_s") or 2.0))
            return resposta_estruturada(bool(robs.get("ok")), robs.get("mensagem", "Concluído."), dados=robs)

        if nome == "buscar_memoria_visual":
            from core.creator_suite import buscar_memoria_visual

            rbv = buscar_memoria_visual(args.get("consulta", ""), limite=int(args.get("limite") or 6))
            return resposta_estruturada(bool(rbv.get("ok")), rbv.get("mensagem", "Concluído."), dados=rbv)

        if nome == "mapear_projeto_codigo":
            from core.coder_agent import mapear_projeto_codigo

            rmp_c = mapear_projeto_codigo(pasta=args.get("pasta", "."), limite=int(args.get("limite") or 40))
            return resposta_estruturada(bool(rmp_c.get("ok")), rmp_c.get("mensagem", "Concluído."), dados=rmp_c)

        if nome == "validar_projeto_codigo":
            from core.coder_agent import validar_projeto_codigo

            rvp_c = validar_projeto_codigo(pasta=args.get("pasta", "."), alvo_arquivo=args.get("alvo_arquivo", ""))
            return resposta_estruturada(bool(rvp_c.get("ok")), rvp_c.get("mensagem", "Concluído."), dados=rvp_c)

        if nome == "delegar_opencode":
            from core.coder_agent import delegar_opencode

            roc = delegar_opencode(
                tarefa=args.get("tarefa", ""),
                pasta=args.get("pasta", "."),
                modelo=args.get("modelo", ""),
            )
            return resposta_estruturada(
                bool(roc.get("ok")),
                roc.get("mensagem", "Concluído."),
                dados=roc,
                proximo_passo="" if roc.get("ok") else "Valide a pasta permitida ou ajuste a tarefa antes de tentar novamente.",
            )

        if nome == "listar_tarefas_background":
            from core.task_runner import task_runner

            jobs = task_runner.listar()
            if not jobs:
                return resposta_estruturada(True, "Nenhuma tarefa em segundo plano rodando no momento.")
            linhas = [f"#{j['id']} [{j['status']}] {j['titulo']}: {j['resultado'][:80]}" for j in jobs[:10]]
            return resposta_estruturada(True, "Tarefas em segundo plano:\n" + "\n".join(linhas), dados={"jobs": jobs})

        if nome == "dar_zoom_regiao_tela":
            from core.vision_zoom import dar_zoom_regiao_tela

            rz = dar_zoom_regiao_tela(
                regiao=args.get("regiao", "janela_ativa"),
                busca_texto=args.get("busca_texto", ""),
                x=args.get("x"),
                y=args.get("y"),
                largura=args.get("largura"),
                altura=args.get("altura"),
                fator=float(args.get("fator") or 2.0),
            )
            return resposta_estruturada(bool(rz.get("ok")), rz.get("texto", "Zoom concluído."), dados=rz)

        if nome == "verificar_texto_na_tela":
            from core.vision_zoom import verificar_texto_na_tela

            rvt = verificar_texto_na_tela(args.get("texto_alvo", ""))
            return resposta_estruturada(bool(rvt.get("ok")), rvt.get("texto", "Verificação concluída."), dados=rvt)

        if nome == "analisar_audio":
            from core.media_analyzer import analisar_audio

            ra = analisar_audio(args.get("caminho", "ultimo"))
            return resposta_estruturada(bool(ra.get("ok")), ra.get("texto", "Áudio analisado."), dados=ra)

        if nome == "analisar_video":
            from core.media_analyzer import analisar_video

            rv = analisar_video(args.get("caminho", "ultimo"), max_frames=int(args.get("max_frames") or 6))
            return resposta_estruturada(bool(rv.get("ok")), rv.get("texto", "Vídeo analisado."), dados=rv)

        if nome == "ler_logs_erros":
            from core.logger import ler_ultimos_logs

            rl = ler_ultimos_logs(linhas=int(args.get("linhas") or 60), tipo=args.get("tipo", "erros"))
            return resposta_estruturada(bool(rl.get("ok")), rl.get("texto", ""), dados=rl)

        if nome == "sincronizar_memoria_nuvem":
            res_g = sincronizar_memoria_nuvem(acao=args.get("acao", "status"), termo=args.get("termo", ""))
            return resposta_estruturada(bool(res_g.get("ok")), res_g.get("mensagem", "Concluído."), dados=res_g)

        if nome == "desligar_jarvis":
            if on_shutdown:
                on_shutdown()
            return resposta_estruturada(True, "Encerramento agendado.")

        return resposta_estruturada(
            False,
            f"Ferramenta desconhecida: {nome}",
            proximo_passo="Consulte listar_catalogo_ferramentas() para ver as ferramentas válidas.",
        )
    except Exception as exc:
        try:
            from core.logger import log_erro

            log_erro("tools", f"Exceção em {nome} args={str(args)[:220]}", exc)
        except Exception:
            pass
        return resposta_estruturada(
            False,
            f"Erro ao executar {nome}: {exc}",
            proximo_passo="Inspecione a tela ou verifique os parâmetros antes de tentar novamente.",
        )


_RE_FALHA_INTERNA = re.compile(
    r"FALHOU \(ok=false\)\s*[—-]\s*a ação '[^']*' NÃO foi concluída\.\s*"
    r"Diga isso ao usuário, não afirme sucesso\.\s*(?:Detalhe:\s*)?",
    re.IGNORECASE,
)


def limpar_texto_interno(texto):
    """Troca a instrução interna de falha de tool por frase natural antes de ir ao chat."""
    texto = str(texto or "")
    if "FALHOU (ok=false)" not in texto:
        return texto

    def _subst(m):
        resto = texto[m.end():].strip()
        return "Não consegui concluir: " if resto else "Não consegui concluir essa ação."

    return _RE_FALHA_INTERNA.sub(_subst, texto)


def executar_ferramenta(nome, args=None, on_shutdown=None):
    """Compatibilidade com Cerebro e commands.py: preserva imagem/dados estruturados quando presentes."""
    res = executar_ferramenta_estruturada(nome, args=args, on_shutdown=on_shutdown)
    dados = res.get("dados") or {}
    if dados.get("screenshot_b64"):
        return {
            **dados,
            "ok": res["ok"],
            "resumo": res["resumo"],
            "texto": dados.get("texto") or res["resumo"],
            "proximo_passo": res["proximo_passo"],
        }
    if not res["ok"]:
        # Honestidade: o modelo SEMPRE recebe a falha explícita e não pode dizer que executou.
        dica = f" Próximo passo: {res['proximo_passo']}" if res.get("proximo_passo") else ""
        return (
            f"FALHOU (ok=false) — a ação '{nome}' NÃO foi concluída. Diga isso ao usuário, não afirme sucesso. "
            f"Detalhe: {res['resumo']}{dica}"
        )
    return res["resumo"]

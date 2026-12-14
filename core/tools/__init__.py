"""Pacote modular de ferramentas do J.A.R.V.I.S. com contrato estruturado e descoberta compacta."""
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
    focar_janela,
    pressionar_atalho,
    separar_contato_e_mensagem,
)
from core.tools.documents import (
    criar_pdf,
    gerenciar_clipboard,
    nota_rapida,
    gerar_pdf_fpdf as _gerar_pdf_fpdf,
    ler_arquivo_markitdown as _ler_arquivo_markitdown,
    resolver_caminho as _resolver_caminho,
)
from core.tools.vision_uia import (
    analisar_tela_atual,
    anotar_set_of_mark,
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
            "description": "Cria pastas/arquivos, lê, lista ou apaga itens.",
            "parameters": {
                "type": "object",
                "properties": {
                    "operacao": {"type": "string", "enum": ["criar_pasta", "criar_arquivo", "ler_arquivo", "listar_pasta", "apagar"]},
                    "local": {"type": "string"},
                    "nome": {"type": "string"},
                    "conteudo": {"type": "string"},
                },
                "required": ["operacao", "local"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "executar_powershell",
            "description": "Executa comando PowerShell e retorna saída.",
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
            "name": "desligar_jarvis",
            "description": "Encerra o aplicativo J.A.R.V.I.S.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

_CATEGORIAS = {
    "vision": {"inspecionar_janela_ativa", "analisar_tela_atual", "clicar_elemento_id", "interagir_elemento_ui", "obter_print_tela", "tirar_print"},
    "security": {"gerenciar_biometria_voz", "protocolo_seguranca_facial"},
    "desktop": {"controlar_navegador", "enviar_whatsapp", "digitar_texto", "pressionar_atalho", "controlar_mouse", "focar_janela", "abrir_teclado_virtual", "controlar_midia", "abrir_app"},
    "documents": {"criar_pdf", "ler_arquivo", "gerenciar_clipboard", "nota_rapida"},
    "web_system": {"pesquisar_web", "executar_git_gh", "gerenciar_memoria", "diagnosticar_sistema", "agendar_lembrete", "status_pc", "buscar_no_pc", "gerenciar_sistema_arquivos", "executar_powershell", "desligar_jarvis"},
}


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
    """Dispatcher único com contrato estruturado {ok, resumo, dados, proximo_passo} e dicas de recuperação."""
    args = args if isinstance(args, dict) else {}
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

        if nome == "enviar_whatsapp":
            res = enviar_whatsapp(
                contato=args.get("contato", ""),
                mensagem=args.get("mensagem", ""),
                elemento_id=args.get("elemento_id"),
            )
            ok = "Nenhuma mensagem foi enviada" not in res and "não enviada" not in res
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
            return resposta_estruturada("não encontrada" not in res, res)

        if nome == "abrir_teclado_virtual":
            return resposta_estruturada(True, abrir_teclado_virtual())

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
            return resposta_estruturada(not res.startswith("Arquivo não encontrado"), res)

        if nome == "pesquisar_web":
            res = _buscar_web_ddg(args.get("consulta", ""), extrair_conteudo=bool(args.get("extrair_conteudo", False)))
            return resposta_estruturada(not res.startswith("Erro na busca"), res)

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
            return resposta_estruturada(True, controlar_midia(args.get("acao", "play_pause")))

        if nome == "abrir_app":
            res = abrir_app(args.get("alvo", ""), tipo=args.get("tipo", "app"))
            return resposta_estruturada("Não encontrei" not in res, res)

        if nome == "buscar_no_pc":
            return resposta_estruturada(True, buscar_no_pc(args.get("termo", "")))

        if nome == "gerenciar_sistema_arquivos":
            res = gerenciar_sistema_arquivos(
                args.get("operacao", ""),
                local=args.get("local", "desktop"),
                nome=args.get("nome", ""),
                conteudo=args.get("conteudo", ""),
            )
            return resposta_estruturada(True, res)

        if nome == "executar_powershell":
            return resposta_estruturada(True, executar_powershell(args.get("comando", "")))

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
                res_f = cadastrar_rosto_dono()
                return resposta_estruturada(bool(res_f.get("ok")), res_f.get("mensagem") or res_f.get("erro", "Cadastro concluído."), dados=res_f)
            res_p = executar_protocolo_seguranca()
            return resposta_estruturada(bool(res_p.get("autorizado")), res_p.get("mensagem", "Protocolo concluído."), dados=res_p)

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
        return resposta_estruturada(
            False,
            f"Erro ao executar {nome}: {exc}",
            proximo_passo="Inspecione a tela ou verifique os parâmetros antes de tentar novamente.",
        )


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
    if not res["ok"] and res["proximo_passo"]:
        return f"{res['resumo']} ({res['proximo_passo']})"
    return res["resumo"]

# STATUS — J.A.R.V.I.S. agente funcional (Blocos 1-5)

Data: 2026-12-18 | Fase: REPAGINAÇÃO CONCLUÍDA (Fases 0-3) | Branch: master | Usuário: gabrieltulioBR

## Repaginação 2026-12-18 (auditoria aprovada) — Fase 0 + Fase 1, parar antes da Fase 2
Decisões do usuário: aprovação só para ações sensíveis (enviar WhatsApp, apagar arquivos,
comandos destrutivos); abrir/fechar app, print e consultas automáticos. Binários: só
`git rm --cached` (Fase 2), sem reescrever histórico. Push na master ao fim da Fase 1.
- [x] Fase 0: `tests/conftest.py` isola banco/prefs/biometria/mente/notas; `main.PREFS_PATH` único;
  4 testes `.piper` com skipUnless; `barge_in` com Ollama simulado; `biometria_adaptativa` xfail
  (bug real, Fase 3). Baseline: 101 passed / 4 skipped / 1 xfailed. Banco real conferido intacto.
- [x] 1.1 WhatsApp: bug de destinatário errado REPRODUZIDO (conversa de Maria aberta + "João Pedro" só na
  sidebar -> enviava para Maria) e corrigido. Cabeçalho confirmado só no painel direito com nome exato
  ("Ana" != "Mariana"); sem retângulo não confirma; busca exige foco positivo (`obter_controle_focado`)
  antes de Ctrl+A/colar; clipboard do usuário restaurado. `tests/test_whatsapp_seguranca.py` (7).
  pytest: 108 passed / 4 skipped / 1 xfailed.
- [x] 1.2 fechar_app reescrito: `core/tools/janelas_win.py` (EnumWindows, WM_CLOSE, PID real do UWP);
  WM_CLOSE primeiro; janela que fica aberta (pedindo salvar) NÃO é morta sem `forcar`; processos de
  bandeja encerrados; nunca ApplicationFrameHost/essenciais; título só para quadros UWP. Retorna
  {ok, resumo}. `tests/test_apps_windows.py` (9). Validado real: Calculadora (janela do
  ApplicationFrameHost + CalculatorApp.exe) fechada, ApplicationFrameHost preservado. pytest 117/4/1x.
- [x] 1.3 abrir_app só diz "aberto" após ver a janela (processo, quadro UWP ou janela nova com
  título/processo do app; até 10 s); Get-StartApps em cache 10 min (UTF-8, 1 PowerShell só);
  focar_janela confere primeiro plano; controlar_midia com ação desconhecida = falha (antes
  tocava play/pause em silêncio). Tudo retorna {ok, resumo}; dispatcher/MCP/remote_bridge
  atualizados. +8 testes. Real: Calculadora aberta (janela confirmada 0,3 s) e fechada. pytest 125/4/1x.
- [ ] 1.4 Anti-mentira: só tools de ação contam; confirmação pendente herda tools; teto de provedores.
- [ ] 1.5 MCP pelo dispatcher + aprovação só para sensíveis.
- [x] 1.4 anti-mentira: inspeção automática de tela não conta como ação; "sim" após pedido de
  confirmação herda o pedido anterior (tools + trava); trava tenta no máx. 2 provedores; após a
  tentativa forçada, texto só é descartado se AFIRMAR sucesso (pergunta/esclarecimento passa);
  "manda/envia" só é ação com objeto/destinatário ("me manda uma piada" não força tool);
  "apague" passou a ser detectado. tests/test_anti_mentira.py (13). pytest 137/4/1x.

- [x] 1.5 `core/aprovacao.py`: modo padrão "sensiveis" (WhatsApp, apagar/sobrescrever arquivo,
  PowerShell destrutivo, git push/reset/etc. pedem confirmação; abrir/fechar/print/consultas não).
  Antigo padrão "tudo" migrado 1x (flag aprovacao_sensiveis_migrada); checkbox autônomo = "tudo".
  UI: opção "Só ações sensíveis". MCP abrir/fechar/WhatsApp via executar_ferramenta_estruturada;
  WhatsApp MCP exige confirmar="SIM" (smoke stdio real ok). hooks: WhatsApp exige mensagem E
  (contato OU elemento_id). tests/test_aprovacao_mcp.py. pytest 162/4/1x.

- [x] 1.5b (revisão de segurança) aprovacao: PowerShell/git agora por ALLOWLIST de leitura
  (antes denylist deixava Set-Content, Stop-Process, iex, git commit, gh pr create passarem).
  Commit b11cd42, pytest 182/4/1x.

- [x] 1.5c (2ª revisão) allowlist sem fugas: charset literal (sem \n $ ( [ :: =), opções git
  perigosas (--output, -o, --ext-diff, --textconv, -c...) e arquivos de segredo pedem confirmação.
  Commit 8c27316, pytest 195/4/1x.

- [x] 1.5d (3ª revisão) lista de consultas automáticas encolhida: cmdlets explícitos (sem Get-*
  genérico nem leitura de conteúdo), sem aspas/curingas/~, ":" só unidade, sem UNC/remoto,
  gh auth status sem args. pytest 214/4/1x.
  PENDENTE sugerido: bloquear .env/jarvis_memory.db/preferencias.json também DENTRO dos
  executores (ler_arquivo/PowerShell), por caminho resolvido — defesa em profundidade.

- [x] 1.5e (4ª revisão) parâmetros PS por allowlist exata (sem abreviação), nativos com args
  fixos, nada começando com barra, git só caminho relativo e sem --no-index. pytest 229/4/1x.

FASE 1 CONCLUÍDA e publicada (master = último commit 1.5e). AGUARDANDO o usuário para iniciar a Fase 2.

## Sessão 2026-12-17 (cérebro em grafo + rede neural Canvas 2D)
- `core/memoria_grafo.py` (novo, stdlib): tabelas `grafo_nos`/`grafo_arestas` (+índices) no `jarvis_memory.db`; `registrar_relacao` (upsert de nós NOCASE, `peso += 1` por reforço), `extrair_e_salvar_texto` (regex PT-BR sem LLM; ignora segredos e textos >600 chars), `consultar_contexto_grafo` (BFS até 2 saltos, ordem por peso, incrementa `acessos`, retorna `(resumo<=400, nós)`; vazio -> `("", [])`).
- `main.py`: `Cerebro.responder` injeta o resumo no prompt (fallback silencioso) e emite eventos via `Cerebro.on_evento` -> `JarvisAPI` -> `window.eventoCerebro(tipo, dados)` (`memoria`, `provedor`, `ferramenta`). `enviar_comando` chama `extrair_e_salvar_texto` junto de `extrair_fatos_automaticos`.
- UI: `ui/rede_neural.js` (novo) — 38 nós, ~3 vizinhos cada, pulsos nas arestas; ocioso suave / ouvindo expansão+nível / pensando sinapses em cadeia / falando ondas ritmadas; memória acende cluster + dica "N conexões ativadas"; ferramenta = pulso laranja distinto. ~32 FPS, `rAF` pausa com `document.hidden` e não desenha se o canvas está oculto. `index.html` (canvas `#redeNeural` + script), `app.js` (hooks estado/nível/`eventoCerebro`), `style.css`. Substitui visualmente só o orbe principal; barra/mini mantêm o blob.
- Testes: `tests/test_memoria_grafo.py` (8). `pytest`: 100 passed / 6 failed (mesmos 6 do sandbox, 0 regressão). Não validado visualmente no pywebview real (só `node --check`).

## Sessão 2026-12-17 (fix "meu WhatsApp" + vazamento FALHOU + servidor MCP p/ Kilo Desktop)
- `core/tools/desktop.py`: novo `normalizar_alvo_app()` (remove `o/a/os/as/meu/minha/app/aplicativo/programa` do início, encadeado); usado em `abrir_app` (tipo "app") e `fechar_app`. "meu WhatsApp" -> "WhatsApp".
- `core/tools/__init__.py`: novo `limpar_texto_interno()` troca "FALHOU (ok=false) — a ação ... não afirme sucesso. Detalhe: X" por "Não consegui concluir: X"; aplicado em `main.py:enviar_comando` antes de ir ao chat/histórico/voz. A string interna continua indo ao modelo (honestidade), só não vaza pra UI.
- `mcp_jarvis_server.py` (novo): MCP stdio JSON-RPC 2.0, stdlib pura, imports lazy por tool. Tools: `jarvis_falar` (edge-tts AntonioNeural + MCI), `jarvis_abrir_app`, `jarvis_fechar_app` (PID via psutil), `jarvis_enviar_whatsapp`, `jarvis_print_tela` (`temp\prints\`), `jarvis_memoria` (buscar/salvar). stdout reservado ao protocolo.
- Testes: `tests/test_mcp_jarvis.py` (9). Validado ao vivo via subprocesso: initialize + tools/list + `jarvis_memoria buscar`. `pytest`: 90 passed / 6 failed (mesmos 6 do sandbox, 0 regressão).

## Sessão 2026-12-17 (trava anti-mentira + mic não desliga sozinho)
- **BUG 1 (texto fingindo ação)**: `Cerebro.responder()` (`main.py`) agora conta `tools_executadas_total` no turno inteiro (tool_calls reais + o `inspecionar_janela_ativa` de contexto automático). Novo regex de alta precisão `_RE_ACAO_PC_CRITICA` (fechar/encerrar/matar/abrir/clicar/digitar/enviar/mandar/apagar/deletar — deliberadamente SEM "criar"/"fazer"/"mostrar" para não forçar tool em pedidos criativos/conversa) marca `pedido_acao_pc`. Se o pedido é ação crítica e 0 tools rodaram: 1ª tentativa força `tool_choice="required"` no mesmo provedor; se persistir, descarta o texto e cai pro próximo provedor da fila (ex.: Groq depois do Nemotron); se TODOS os provedores falharem em chamar uma tool, responde honestamente "Não consegui acionar a ferramenta para executar essa ação." (origem "Sem tool") em vez de aceitar qualquer texto do modelo. `_VERBOS_ACAO_TOOLS` (`core/tools/__init__.py`) ganhou "encerr"/"mat" para seleção de tools. 2 testes novos (`TesteAntiMentiraDeAcao`) com mocks determinísticos provam o fallback entre provedores e a resposta honesta final.
- **BUG 2 (microfone desligando sozinho)**: causa real em `core/voice.py` `VoiceEngine._loop()` — qualquer exceção transitória no stream do microfone (overflow do PortAudio, device ocupado por 1 instante) caía no `except` e chamava `alternar_microfone(False)` direto, exigindo clique manual do usuário pra religar. Agora: contador `_falhas_mic_seguidas` por sessão (zerado sempre que o stream abre com sucesso); erro transitório dispara `_reconectar_mic_apos_erro()` que reabre o `_loop` sozinho após 0.6s SE o mic continuar ligado e a sessão não tiver mudado; só desliga de vez (com aviso claro) depois de `MAX_FALHAS_MIC_SEGUIDAS=20` falhas seguidas. O pausar/retomar durante a fala do J.A.R.V.I.S. (`em_atividade` no próprio loop) já existia e funcionava — não precisou mudar. 4 testes novos (`TesteMicrofoneNaoDesligaSozinho`).
- Validação real: abrir `notepad.exe` → `"Fechar notepad"` via `Cerebro.responder()` real (sem mock) → Nemotron 3 Ultra chamou `fechar_app` de primeira (`tools_executadas=1` contado pelo chamador) → PID confirmado ausente depois. `pytest`: 81 passed / 6 failed (mesmos 6 preexistentes do sandbox, 0 regressão — eram 75/6 antes desta sessão).

## Sessão 2026-12-17 (fechar_app mentindo) — causa raiz real + fix com verificação de PID
- Pesquisa real: `saadkamal/opensky` não verifica por estado de processo — verifica por "mudança visível na tela" e nunca confia só na claim do modelo, exige aprovação por padrão e não tem comando de fechar/focar documentado. `walidboulanouar/freefall` roteia por benchmark (`BENCHMARKS.md`): só promove planner com 100% de segurança nos testes; usa gate de segurança antes de qualquer execução e um "decider" que confirma se o passo terminou — não existe "Two-Brain" literal no projeto, é planner+decider com um gate comum.
- **Causa raiz real do `"Fechando o Discord... Done."` sem fechar nada: não era filtro de verbo nem o Nemotron 3 Ultra falhando tool-calling — a ferramenta `fechar_app` simplesmente não existia em `core/tools/__init__.py`/`desktop.py`.** Sem tool para chamar, o modelo só respondia em texto puro (`msg.tool_calls` vazio) e `main.py:responder()` devolvia esse texto como resposta final sem executar nada no SO.
- Causa raiz secundária (achada ao testar `selecionar_ferramentas_para_texto`): a palavra-chave `"disco"` (disco rígido) do grupo grande de PC/sistema é substring de `"discord"`, então `"Fechar discord"` acionava um grupo de 18 tools não relacionadas e, com o teto de 18, a tool de fechar ficava de fora da seleção enviada ao modelo. Corrigido adicionando `fechar_app` à lista de exceção sempre incluída em `selecionar_ferramentas_para_texto` (`core/tools/__init__.py`).
- `core/tools/desktop.py`: nova `fechar_app(alvo)` — mapeia nome amigável → processo(s) Windows, `psutil.Process.terminate()`, espera até 6s confirmando com `psutil.pid_exists`, fallback `taskkill /F` se resistir, e só retorna "fechado" depois de confirmar que o PID sumiu de verdade. Bloqueia processos essenciais do Windows (`explorer.exe`, `lsass.exe`, etc.) via `_PROCESSOS_PROTEGIDOS`. Registrada em `TOOLS_SCHEMA`, `_CATEGORIAS["desktop"]`, `_NUCLEO_TOOLS` e no dispatcher de `core/tools/__init__.py`.
- Validação real de ponta a ponta (sem mock): abrir `notepad.exe` → PID confirmado via `psutil` → `Cerebro.responder("Fechar o bloco de notas", executor_real)` → Nemotron 3 Ultra (NVIDIA) emitiu `tool_calls` real → PID confirmado ausente depois. `"Fechar discord"` com Discord não rodando agora responde honestamente "já está fechado... não tem processo rodando" em vez de mentir. Arquivo temp criado/confirmado/apagado em `J:\IA\meu-jarvis\temp\`. `pytest`: 75 passed / 6 failed (mesmos preexistentes do sandbox, sem regressão).
- Conclusão: Nemotron 3 Ultra chamou a tool corretamente assim que ela existiu — não foi necessário rotear ações para outro provedor.

## Sessão 2026-12-17 (madrugada) — Voz masculina + bug busca WhatsApp + launcher + manifesto (em andamento)
Plano (marcar ao concluir):
- [x] 1. Voz masculina: `core/speech.py` troca default `JARVIS_EDGE_VOICE` de `pt-BR-FranciscaNeural` para `pt-BR-AntonioNeural` (calibração pitch/rate mantida). Novo `tools/regenerar_clipes_voz.py` regenera `vozes/*.wav` e `vozes/clipes_studio/*.wav` com a voz nova (rodado, 11 arquivos OK, `validar_wav` confirma). `ui/app.js`: `window.motorVoz` deixou de ser no-op — agora mostra aviso explícito ("Voz alternativa: X (voz principal indisponível)") sempre que o motor cai para Piper/SAPI5/Kokoro (nunca troca em silêncio).
- [x] 2. Bug real do WhatsApp: `core/tools/desktop.py` `enviar_whatsapp_inteligente` — o último recurso geométrico (sem UIA) clicava em coordenada % fixa que caía no título "Conversas". Agora primeiro procura o elemento de cabeçalho ("conversas"/"chats") nos elementos inspecionados e clica ~40px abaixo dele (coluna real da caixa de busca); só usa a % antiga como último fallback. Depois do clique, confirma via `verificar_foco_entrada_gui(bloquear_busca=False)` que o foco caiu em controle editável (não botão/título) — se não, tenta `Ctrl+Alt+/` antes de digitar. `pytest -k whatsapp`: 9 passed.
- [x] 3. Launcher sem erro de `.venv`: causa raiz real reproduzida neste ambiente — `uv venv` não gera `pythonw.exe` (só `python.exe`), e o script antigo só checava `pythonw.exe`. `Iniciar-Jarvis.cmd` reescrito: detecta `.venv\Scripts\python.exe` → `venv\Scripts\python.exe` → `python` do PATH/uv; usa `pythonw.exe` ao lado se existir (sem console), senão cai para `python.exe`. Testado isoladamente: detecta `.venv\Scripts\python.exe` corretamente neste repo (sem pythonw).
- [x] 4. Motor de ação Set-of-Mark + UIA + freio Esc 2× + confirmação sensível — **já existia completo**, confirmado por leitura de código (sem necessidade de reescrever): `clicar_elemento_id`/`interagir_elemento_ui` em `core/tools/vision_uia.py` usam coordenadas reais de UIA (nunca chute cego); `DetectorDuploEsc` em `core/overlay.py` + `_abortar_por_duplo_esc` em `main.py` (kill-switch 2×Esc interrompe Skydive/automação/turno/áudio na hora); `_FERRAMENTAS_SENSIVEIS_FACIAL` (`enviar_whatsapp`, `executar_powershell`, `gerenciar_sistema_arquivos`, `executar_git_gh`) já passa por `_solicitar_aprovacao_chat` (card interativo Aprovar/Só este chat/Aprovar tudo/Recusar) quando `modo_aprovacao != "tudo"`. Nenhuma mudança necessária.
- [x] 5. `core/manifesto_agente.py` (novo): `gerar_manifesto()` resume ferramentas nativas por categoria (`core.tools._CATEGORIAS`), servidores MCP habilitados (`listar_servidores_mcp`) e skills ativas (`listar_skills`) em bloco compacto (~420 chars, cacheado por assinatura). `main.py:prompt()` agora sempre injeta esse bloco antes de `resumo_para_prompt` (memórias/lições já eram injetadas ali, incluindo `licao_aprendida` de `reflexao_pos_tarefa.py` — não precisou de mudança separada). 3 testes novos em `TesteManifestoAgente`.
- [x] Validação final: pytest 75 passed / 6 failed (mesmos 6 preexistentes do sandbox, sem regressão — era 72/6 antes, 3 testes novos do manifesto + teste da voz Antonio atualizado). Commit + push pendente de confirmação do usuário.

## Sessão 2026-12-17 (noite) — Pesquisa Skydive/Harness²/Nemotron 3 Ultra + fixes WhatsApp/remote/UI + CLAUDE.md
- Pesquisa web validada: NVIDIA Nemotron 3 Ultra (`nvidia/nemotron-3-ultra-550b-a55b`, NIM + OpenRouter `:free`, 1M ctx, tool calling, sem `response_format`); OpenAI Skydive (MCP/plugin preferido a UI Automation, Esc 2× ou botão Stop); Google Harness² (Propose/Probe/Compose, Apache 2.0, arXiv:2610.14224). Resumo em `docs/ARQUITETURA_SKYDIVE_HARNESS.md`.
- `core/brain_pool.py`: Nemotron 3 Ultra adicionado às filas NVIDIA e OpenRouter free. Testado ao vivo: `POST integrate.api.nvidia.com` 200 OK ~1,6s; `tools/diagnosticar_cerebro.py` confirma `Cerebro.responder()` origem=NVIDIA ok.
- `core/tools/desktop.py`: fallback de busca do WhatsApp trocado de `Ctrl+F` (abria busca dentro da conversa aberta) para clique na caixa real da sidebar ou `Ctrl+Alt+/`, com confirmação via nova inspeção UIA antes de digitar.
- `core/tools/vision_uia.py`: `obter_print_tela` agora salva em `J:\IA\meu-jarvis\temp\prints\` (nunca Desktop), com limpeza automática de arquivos >1h.
- `core/remote_bridge.py`: `ConnectionResetError`/`BrokenPipeError` tratados em `_enviar_json`/`_enviar_bytes` e via `_ServidorSilencioso.handle_error` (sem traceback no terminal quando o celular fecha a conexão).
- `ui/style.css`: badge de status (`.aviso-badge`) agora centralizado verticalmente, com `max-width`+ellipsis e `#cmd` ganha `padding-right` quando o aviso está visível — não cobre mais o texto digitado. `ui/index.html`: título do botão Studio agora "Abrir Painel / Studio".
- `core/reflexao_pos_tarefa.py` (novo, 1º gancho leve do padrão Harness²): grava lição curta na memória (`salvar_memoria`, categoria `licao_aprendida`) quando uma tarefa falha ou passa de 3 passos de ferramenta; chamado em `main.py:enviar_comando` sem tocar no loop interno do `Cerebro`.
- `CLAUDE.md` criado na raiz (128 linhas): arquitetura, limites de 8 GB, regras de segurança, fluxo de testes.
- Painel de MCP/Skills no Studio já existia pronto (`ui/studio.html` seção "Conexões" → sub-abas Acesso Remoto/Servidores MCP/Plugins & Skills, backend em `main.py:hub_*` + `core/mcp_client.py`); nenhuma mudança necessária, só documentado.
- `pytest`: 72 passed / 6 failed (mesmos 6 preexistentes do sandbox: ai_worker, barge_in_offline, biometria_adaptativa, frentes_memoria multiframe, silero_vad, visao_direta facial). Sem regressão.

## Sessão 2026-12-17 (tarde) — Boot limpo + painel remoto LAN (sem Telegram)
Plano (marcar ao concluir):
- [x] 1. `core/instancia_unica.py` (socket 127.0.0.1:47831 exclusivo + IPC SHOW), `jarvis_launcher.pyw` (startup.log + MessageBox + os._exit), `iniciar_jarvis.vbs`/`Iniciar-Jarvis.cmd` → launcher, `Parar-Jarvis.cmd`, `Inicializacao-Windows.cmd on|off` (atalho Startup agora → wscript vbs). Barra flutuante abre VISÍVEL; Studio só sob demanda. Dupla palma desarmada no boot (`wake_armar/wake_desarmar`, `stream(deve_parar=)`), sem saudação (opt-in `saudacao_boot`). UI: estados `executando` (azul pulsando) e `erro` (vermelho, 6 s).
  - Validado real: janela 'J.A.R.V.I.S.' visível (508,42 520x54); 2ª instância só traz para frente; OPENBLAS_NUM_THREADS=1 derrubou Private de 598→116 MB (WS ~159 MB).
- [x] 2. Online: nenhum torch/onnx/kokoro/piper/whisper importado (só find_spec). `garantir_ollama_servidor()` sobe `ollama serve` só offline; OLLAMA_MODELS=J:\IA\ollama_models (main.py + env User).
- [x] 3. Tools: `executar_ferramenta` agora prefixa toda falha com "FALHOU (ok=false) … não afirme sucesso"; `gerenciar_sistema_arquivos_estruturado` (ok real com releitura, apagar/sobrescrever exigem confirmar='SIM', .bak no editar, ok=False em traversal/permissão/não encontrado); WhatsApp: ok só com "Mensagem enviada para '", recusa sem contato, card sem nome ≠ match, elemento_id exige nome exato. Skills: cache por mtime (índice ~60 tokens, corpo ≤650 chars).
- [x] 4. `core/remote_bridge.py` reescrito: painel mobile com abas (Comando/Tela/PC), token no fragmento `#t=` do QR, rate-limit 8 falhas/5 min por IP (429), `/status` com RAM Jarvis/serviços/uptime, `/jarvis` encerrar|reiniciar, `/qr` só loopback, print reduzido (w=1600), 1 comando por vez (409). main.py: `_executar_comando_remoto`, `_servicos_remotos`, `_controle_jarvis_remoto`, `abrir_qr_remoto` (botão 📱 na barra). Telegram não sobe mais.
- [x] 5. pytest: 72 passed / 6 failed (os mesmos 6 preexistentes: ai_worker, barge_in_offline, biometria_adaptativa, frentes_memoria multiframe, silero_vad, visao_direta facial); 8 testes novos em `TesteBootLimpoERemoto`. Teste de erro do enviar_comando ajustado para estado "erro".
  - Real (a): launcher → janela 'J.A.R.V.I.S.' visível, 2ª instância só traz para frente, startup.log ok, sem bip/escuta no boot.
  - Real (b): NVIDIA NIM (origem=NVIDIA, 6,4 s) chamou `gerenciar_sistema_arquivos` → arquivo criado e conferido no disco → removido.
  - Real (c): painel 200, /status 401 sem token/errado, 200 com token (RAM Jarvis), /screenshot JPEG 113 KB, /qr.png 200 loopback e 403 via LAN, /comando NIM 10,5 s, /jarvis callback. No app real: 📱 liga a porta 8765 em 0.0.0.0, LAN = http://192.168.0.197:8765/painel.
  - Real (d): Jarvis RSS 175 MB / private 117 MB (antes do fix OpenBLAS: private 598 MB); WebView2 6 filhos ~479 MB RSS (com memória compartilhada).
  - Extra: `pesquisar_web` resiliente (4 variações; "wt-wt" quebrava o backend Wikipedia com DNSError) → 5/6 consultas reais ok; falha vira "FALHOU (ok=false)". CSS: `.icon-btn[hidden]` (o "Parar fala" ficava sempre visível).
- Pendente do usuário: rodar `Liberar-Firewall-Remoto.cmd` (UAC) — sem regra de entrada para o Python 3.12 do venv o celular não conecta.

## Sessão 2026-12-17 — Finalização uso diário 8 GB (Híbrido Leve)
- `preferencias.json` agora ignorado (`git rm --cached`, arquivo local mantido: voz=rapida, voice_auth=false); modelo em `preferencias.example.json`. Fallback de voz no código já era `"rapida"` (`main.py` `padrao`).
- Híbrido Leve: com internet `_escolher_fila` retorna só nuvem (NVIDIA NIM preferida via `Cerebro(provedor_preferido="NVIDIA")`, Groq Whisper `language="pt"`, Edge `pt-BR-FranciscaNeural`); Ollama só entra na fila offline e é descarregado da RAM quando a internet volta (`_on_rede` em `_iniciar`) e no `fechar()`.
- 7 skills hermes importadas para `skills_jarvis/` (arxiv, codebase-inspection, grounded-citations, requesting-code-review, simplify-code, systematic-debugging, test-driven-development) com frontmatter `name/description/triggers`.
- `core/telegram_bridge.py`: aceita `TELEGRAM_ALLOWED_USER_ID` (união com `TELEGRAM_ALLOWED_CHAT_IDS`, autoriza por chat ou usuário); `/print` envia foto real via `sendPhoto` (multipart). `core/remote_bridge.py` revisado (Bearer, painel, `/qrcode`): sem mudança necessária.
- Validado: pytest 64 passed / 6 failed (5 preexistentes do sandbox + `biometria_adaptativa`, que falha por `PermissionError` em temp mp3 também sem as mudanças); Edge TTS real gerou mp3 (21456 bytes); NVIDIA NIM real respondeu em ~700 ms.
- Não commitados: `.env`, `jarvis_memory.db`, `logs/`, `preferencias.json`.

## O que já existe (validado contra disco)
- `Cerebro` multi-provedor: Onda 1 NVIDIA nemotron-3.5-super-vl-120b-a12b; Onda 2 Groq/OpenRouter ranqueados por saúde (`core/brain_pool.py`); Onda 3 Ollama nativo. Failover por 429/erros com backoff (`main.py`: `responder`, `_escolher_fila`, `_registrar_erro_provedor`, `_registrar_sucesso_provedor`).
- `core/wake_double_clap.py`: `DoubleClapDetector` + `run_uma_vez` (RMS, sounddevice+numpy, <3MB). ✓
- `JarvisAPI.__init__` garante mic OFF no boot (`main.py:1330`). ✓
- Window lifecycle: flutuante fecha-só-esconde; studio fecha-só-esconde+restaura flutuante; só `api.fechar()` encerra (`main.py:2796-2804`, `2865-2878`). ✓
- TOOLS_SCHEMA (~80 tools) + `selecionar_ferramentas_para_texto` (teto 18) + loop agente `MAX_PASSOS_AGENTE=7`. ✓
- pytest: 64 passed, 5 failed (5 preexistentes: OpenCV/facial/câmera/rede offline do sandbox; 2 novos testes de ajustes 7b61 + 4 do Bloco 5 passam).

## Concluído nesta sessão
- Bloco 4: WDA removido de `core/hud.py`, `core/teleprompter.py`, `main.py`. Flutuante/Studio aparecem em prints. Sem métodos JS ausentes em `ui/app.js`.
- Bloco 2: `executar_powershell` retorna `{ok, resumo, dados:{stdout, stderr, exit_code, comando}, proximo_passo}`; destrutivos bloqueados sem `confirmar="SIM"` (`core/tools/web_system.py`). `gerenciar_sistema_arquivos` + `editar_arquivo`; sem prisão de pastas. Schema `enviar_email` stub.
- Segurança (code review automatizado): path traversal bloqueado em `gerenciar_sistema_arquivos` via `_caminho_permitido` (rejeita componentes crus `..`, aplica a editar/ler/criar/listar/apagar); `enviar_email` valida `..` em `anexo`; `tools/diagnosticar_cerebro.py` `mascarar()` faz redação completa (nunca imprime substring de segredo). Command Injection no PowerShell é intencional (Bloco 2: execução real via `executar_powershell` com confirmação `confirmar="SIM"` para destrutivos), não é bug.
- Bloco 1: `tools/diagnosticar_cerebro.py` criado e executado. Constatado: Groq chave OK e `responder()` retorna resposta real (qwen/qwen3.8-27b, ~750 ms); NVIDIA e OpenRouter sem chave (pulos); `qwen/qwen3-8b-32768` = HTTP 404 model_not_found (capturado com status/body).
- Bloco 3: `_iniciar()` inicia detector dupla palma em thread daemon RMS-only (sem gravar/sem Groq até dupla palma) a partir de `main.py`. `_loop_detector_wake` + `_rearmar_wake_detector` + `wake_status/pausar/rearmar`. Fluxo: beep → mic aberto → grava até silêncio → Whisper Groq (pt) → Cerebro com tools → TTS Edge pt-BR-FranciscaNeural → pausa detector durante gravação/TTS → retoma. `btnWake` agora abre menu status/pausar/rearmar (`ui/app.js`, `ui/index.html`, `ui/style.css`). `despertar_por_dupla_palma()` mantido para compatibilidade.
- `enviar_comando` passa `on_done=_rearmar_wake_detector` quando `origem_voz=True`, de modo que o detector rearma após a resposta falada.

## Pendente
- [ ] Bloco 1: verificar NVIDIA tools/function calling (bloqueado: sem NVIDIA_API_KEY); OpenRouter fallback real (bloqueado: sem OPENROUTER_API_KEY); 429 backoff não marca app offline (existe em main.py); erros logados silenciosamente via log_erro; "Não consegui acessar a IA" só após exaustão real.
- [ ] Bloco 5: `tests/test_jarvis.py` atualizado (4 novos testes); `pytest` rodado: 61 passed, 5 preexistentes falhando. Falta: 3 testes ao vivo (IA real com Groq, ação de tool real com PowerShell, boot ~12s sem escuta fantasma); relatório final sem .env/banco.

## Concluído nesta sessão
- Ajuste 1 (pedido 7b61): `core/brain_pool.py` NVIDIA aceita `NIM_API_KEY` como fallback de `NVIDIA_API_KEY` (`env_key_alt` na meta + leitura em `extrair_chaves_provedor`); `main.py` herda via `_config_provedor`/`cliente`.
- Ajuste 2: `enviar_comando` em `main.py` limpa `progressoAcao` e `estado` ("idle"), mostra aviso real sanitizado (`sanitizar_segredos`) e chama `_rearmar_wake_detector()` no caminho de erro; sucesso também limpa `progressoAcao`. Detalhe: rearm soa apenas no erro (caminho de sucesso continua rearmando via `_apos_resposta_voz` após a TTS, para não rearmar durante a fala).
- Ajuste 3: `_iniciar()` fala "Olá Gabriel, pronto para ajudar." via Edge TTS (mic mantido OFF em `__init__` linha 1334; detector dupla palma já armado pelo thread iniciado acima).
- Ajuste 4: criado `iniciar_jarvis.vbs` (roda `.venv\Scripts\pythonw.exe main.py`, janela oculta) e atalho `iniciar_jarvis.lnk` na pasta Startup do Windows (mesmo alvo, `WindowStyle=0`).
- Testes Bloco 5: `test_nvidia_aceita_nim_api_key_sem_nvidia_api_key` + `test_enviar_comando_erro_nao_trava_ui_nem_wake_detector`.

## Validado nesta sessão
- `tools\diagnosticar_cerebro.py`: NVIDIA chave OK (vem de `NIM_API_KEY`, 70 chars, mascarada); ONDA 1 NVIDIA NIM `ok=true` 1471 ms (< 3s); `Cerebro.responder()` origem=NVIDIA ms=803.2 resposta real "Brasília..."; Groq 404 absorvido sem travar; OpenRouter pulado sem chave.
- `pytest`: 64 passed (61 baseline + 2 novos), 5 failed = os mesmos 5 preexistentes do sandbox (worker .piper/OpenCV: ai_worker, barge_in_offline, frentes_memoria multiframe, silero_vad, visao_direta protocolo facial). Sem regressão.
- Pergunta real via Cerebro NVIDIA NIM: feita no diagnóstico [7] (origem=NVIDIA, < 3s).
- Áudio mudo corrigido: `core/voice.py` `falar()` não silencia mais quando `_pausa_externa` está setado mas `mic_ativo=False` (flag vázado por `pausar_escuta_externa` sem `retomar_escuta_externa`); teste real sem mock `VoiceEngine.falar("Teste de voz do Jarvis")` + `tocar` (sounddevice) completou (progresso 0.99 → `on_done`, estado idle, sem erro nem cancelamento). Arquivos temporários de validação deletados.
- Respostas secas (clima) corrigidas: `core/tools/__init__.py` — novo grupo `("clima","tempo","previsao","previsão","temperatura","chuva","graus")` → `{"pesquisar_web"}` (apenas web search; `executar_powershell` removido por risco de command injection); `t` normalizado via NFKD (remove acento) e verbo "ve" adicionado a `_VERBOS_ACAO_TOOLS`. Validado: `selecionar_ferramentas_para_texto("vê o clima")` / "qual o clima hoje" / "previsão do tempo" → `pesquisar_web=True`.

## Fase
IMPLEMENTAÇÃO completa — os 4 ajustes do pedido 7b61 estão aplicados e validados. Sem próximo passo pendente.

## Fase 2 (em andamento)
- [x] 2.1 `core/segredos.py` (sanitizar_segredos único + `caminho_protegido`/`comando_toca_arquivo_protegido`);
  ler_arquivo/gerenciar_sistema_arquivos/executar_powershell bloqueiam arquivos secretos. pytest 281/4/1x.
- [x] 2.2 Telegram removido (bridge, `_telegram_bridge`, trecho do teste, .env.example, docs). Gitlink quebrado
  `tiny-voca-ptbr-kokoro` e binários (`vozes/*.wav|*.pt`, `model-pt/`) saíram do índice (`git rm --cached`,
  arquivos locais intactos); `.gitignore`: temp/, graphify-out/, model-pt/, vozes/clipes_studio/. `teste-janela.py`
  MANTIDO na raiz (citado em README/CONTRIBUTING/GEMINI/LEIA-ME e importa `main`). Em clone novo, `model-pt/` e
  `vozes/` precisam ser restaurados à mão. pytest 281/4/1x.
- [x] 2.3 CPU/RAM UI: `orb.js` desenha só orbes visíveis (IntersectionObserver + layout), 30 FPS, sem rAF quando
  nada aparece/`document.hidden`; `rede_neural.js` pausa de verdade (cancela rAF) oculta/minimizada;
  `main._js` manda eventos visuais só à janela visível (mensagens/avisos seguem nas duas) e reenvia o último
  estado quando a janela reaparece. Revisão de segurança: `comando_toca_arquivo_protegido` agora cobre curinga,
  concatenação, acento grave, -EncodedCommand e iex (defesa em camadas; proteção forte = ACL, fora do escopo).
  pytest 296/4/1x. Validação visual no app real NÃO feita (sem sessão gráfica).
- [x] 2.4 `core.memoria_grafo` lê `core.memory.DB_PATH` (conftest isola um ponto só). `core/cerebro/` (`erros`,
  `intencao`, `saida`): 14 helpers puros + regex movidos de `main.py` (3136 linhas), delegados na classe e nomes
  antigos reexportados. `Cerebro.responder()` (estado + loop de agente) NÃO foi dividido: risco alto, fica p/ Fase 3.
  Segurança (2ª revisão): bloqueio PowerShell cobre abreviações de -EncodedCommand, shell aninhado, -join/-f/-replace,
  [char], `^`, %VAR%. É denylist por texto: proteção forte = ACL/mover segredos (não feito).
- [x] 2.5 validação: pytest 309 passed / 4 skipped / 1 xfailed / 0 failed; CLAUDE.md atualizado; push na master.
  PARADO antes da Fase 3.

## Ajustes pós-Fase 2 (WhatsApp + aprovação)
- WhatsApp (`core/tools/desktop.py`): fallback geométrico da busca nunca clica abaixo da fileira de filtros
  (Tudo/Não lidas/Favoritas); `Ctrl+Alt+/` continua antes dele; se a caixa focada for "Pesquisar nas conversas
  não lidas" (filtro ativo) clica em "Tudo" e refoca a busca antes de digitar, senão aborta sem enviar. Barra
  flutuante do Jarvis fica escondida durante enviar/ler WhatsApp e volta no `finally`.
- Aprovação: nada de diálogo nativo (`create_confirmation_dialog` removido); sem Studio aberto, abre o chat e
  mostra o card; modo "tudo" executa direto. Validado só por testes unitários, NÃO no WhatsApp real.
- `buscar_texto_arquivos` ignora segredos (57abc0f, 6da62ba). pytest 317/4/1x.

## Fase 3 (concluída) — prompt, memória, sessão, voz
- [x] 3.1 `core/cerebro/prompt.py`: regras fixas primeiro (sem data nem nomes de tool, prefixo cacheável);
  dinâmico depois; última linha = tools do schema de CADA passo (`Cerebro._com_lista_de_ferramentas`).
- [x] 3.2 `core/cerebro/memoria_prompt.py`: ponto único de memória (mente, fatos, memórias, grafo, experiências,
  sessões) dedup + orçamento 3200 chars; `main.prompt(consulta, memoria=None)`.
  `memoria_grafo`: decaimento (meia-vida 60 d), peso máx 50, teto 400 nós, filtro de ruído (`eh_ruido`, `podar_grafo`).
  `Cerebro.registrar_aviso_sessao`/`historico_para_prompt`: o aviso `[Interrompido...]` agora chega ao modelo.
  Reflexão: conta só tools reais (executor contado em `enviar_comando`); "Cancelado" ignorado, "Sem tool" = falha.
- [x] 3.3 Voz: backoff do mic 0,6→15 s + `sd._terminate/_initialize` a cada 3 falhas (com audio_lock/mic_lock);
  `DisjuntorEdge` (3 falhas → 45 s de voz local); sentinela do worker STT com fila cheia; `falar()` calado durante
  `escuta_suspensa` mesmo com mic off (contador `_suspensoes`) — xfail da biometria removido.
- [x] 3.4 `core/cerebro/constantes.py` extraído; o loop de `responder()` NÃO foi dividido (risco alto, interface intacta).
- pytest: 343 passed / 4 skipped / 0 xfailed / 0 failed. NÃO validado no app real: reinício do PortAudio com
  headset físico e o Edge TTS ao vivo (só testes unitários).

## Revisão 3 (ultrareview) — itens 1-8 corrigidos
Cada item tem teste de regressão (`tests/test_revisao3_*.py`, `test_aprovacao_mcp.py`, `test_segredos.py`).
- Git de leitura só nas formas exatas (`branch/tag/remote/reflog`) e `editar_arquivo` pede confirmação (`core/aprovacao.py`).
- `modo_autonomo` é espelho de `modo_aprovacao == "tudo"`; salvar ajustes do Studio não muda o modo escolhido.
- `core/segredos.py`: operadores/curingas comuns do PowerShell não são mais "arquivo protegido"; ofuscação forte segue barrada.
- `_RE_PEDIU_CONFIRMACAO` não casa "confirmada"; trava anti-mentira só deixa passar pergunta/observação/recusa sem afirmar sucesso.
- Card de aprovação: Studio minimizado é restaurado; JS preserva card pendente ao redesenhar; `_studio_minimizado` zera ao criar/fechar janela.
- Item 9 (decisão): binários (`model-pt/`, `vozes/`) seguem fora do git, sem LFS; o teste de voz pula a etapa dos clipes quando eles não existem.
- Baseline: 396 passed / 4 skipped.

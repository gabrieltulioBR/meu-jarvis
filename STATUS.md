# STATUS — J.A.R.V.I.S. agente funcional (Blocos 1-5)

Data: 2026-12-17 | Fase: IMPLEMENTAÇÃO | Branch: master | Usuário: gabrieltulioBR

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

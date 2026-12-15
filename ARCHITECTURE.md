# Arquitetura — meu-jarvis (v3.1)

Assistente pessoal autônomo para **Windows 11** (Orquestrador `.venv` Python 3.15 + Worker de Inferência `.piper` Python 3.12, orçamento estrito de **8 GB RAM**), estruturado em camadas desacopladas com **Visão Raio-X**, **Pool Cognitivo Multi-LLM + Ollama nativo**, **STT neural NVIDIA Parakeet TDT v3 (`~250 ms`)**, **VoiceStudio MCP blindado**, **memória determinística SQLite FTS5**, **biometria sob demanda** e **caixa-preta de logs**.

## 1. Mapa de Módulos

```text
meu-jarvis/
├── main.py                      # Cerebro (Fast/Smart Multi-LLM, UFO² multi-ação, handoff mid-turn), JarvisAPI
├── core/
│   ├── brain_pool.py            # Pool multi-provedor, OpenRouter :free dinâmico (custo zero, TTL 15 min), placar de saúde, cliente nativo Ollama (/api/chat)
│   ├── cognitive_engine.py      # Classificação de intenção, enable_thinking adaptativo (NeMo) e memória de experiência FTS5
│   ├── ai_worker.py             # Cliente JSON-RPC persistente (reconexão automática) para o worker Python 3.12
│   ├── ai_worker_server.py      # Worker .piper 3.12: Parakeet TDT v3, Faster-Whisper, RapidOCR, Kokoro, Silero VAD, CAM++, YuNet/SFace (auto-unload 60 s)
│   ├── connectivity.py          # Monitor em cache online/offline com failover instantâneo
│   ├── hud.py                   # Janela WinForms flutuante, recorte nativo 64-bit e WDA_EXCLUDEFROMCAPTURE (0x11)
│   ├── overlay.py               # Bordas líquidas 32-bit ARGB (UpdateLayeredWindow) + cursor Win32 (SetSystemCursor)
│   ├── voice.py                 # Captura assíncrona (DC/HPF + Silero VAD pré-STT), barge-in <50 ms, STT Groq v3/Turbo → Parakeet TDT v3
│   ├── speech.py                # TTS híbrido: Clipes Studio Lite → VoiceStudio MCP (Cache LRU/RAM guard/Lock/Circuit-breaker) → Edge → Kokoro → Piper → SAPI5
│   ├── kokoro_tts.py            # Ponte Kokoro PT-BR offline
│   ├── rvc_worker.py            # Worker isolado Python 3.12 para modelos RVC opcionais
│   ├── commands.py              # Atalhos diretos locais sem viagem ao LLM
│   ├── memory.py                # SessionCache (64k/80 turnos + checkpoint), SQLite WAL + FTS5 + fatos_usuario + episódios + lembretes
│   ├── cloud_memory.py          # Sincronização lazy Google Drive API v3 (JARVIS_Memory) com merge deduplicado
│   ├── persona.py               # Mente Viva & personalidade evolutiva (mente_jarvis/)
│   ├── logger.py                # Caixa-preta rotativa (logs/jarvis.log, erros.log, crash_cpp.log) com redação [REDACTED]
│   ├── vision_zoom.py           # Zoom HD em regiões da tela + varredura OCR em 4 quadrantes
│   ├── media_analyzer.py        # Analisador de áudio e vídeo (.mp3/.wav/.mp4) via FFmpeg + STT + storyboard HD
│   ├── skydive_live.py          # Buffer de tela quente ao vivo com parada de emergência 2× Esc
│   ├── vision_auth.py           # Scanner facial YuNet+SFace (3 frames + Laplaciano) sob demanda
│   ├── face_hud.py              # Pop-up ao vivo da câmera com HUD holográfico multi-ângulo
│   ├── voice_auth.py            # Biometria vocal 3D-Speaker CAM++ 512-D (3 zonas adaptativas)
│   ├── biometric_vault.py       # Cofre biométrico cifrado protegido por voz + senha
│   ├── hooks.py                 # Hooks PreToolUse / PostToolUse + sanitização de PII
│   ├── privacy_guard.py         # Escudo de privacidade para mascaramento antes da nuvem
│   ├── mcp_client.py            # Cliente MCP (stdio / Streamable HTTP) 100% lazy (0 MB quando desativado)
│   ├── remote_bridge.py         # Painel remoto HTTP/MJPEG protegido por Bearer Token (LAN / Tailscale)
│   ├── plugins.py               # Catálogo de plugins, integrações e servidores MCP
│   ├── coder_agent.py           # Mapeamento, validação automática de código e delegação segura ao OpenCode CLI (delegar_opencode, shell=False, <=150s)
│   ├── task_runner.py           # Fila de tarefas multitarefa em segundo plano
│   ├── icon_gen.py              # Gerador do ícone Orb multi-resolução (ui/jarvis_icon.ico)
│   └── tools/
│       ├── __init__.py          # Registro unificado, Tool Search dinâmico (~75% economia em chat) e dispatcher estruturado
│       ├── vision_uia.py        # Z-Order sem PID/YasbBar, UIA/DOM Mode, RapidOCR no Set-of-Mark [1]..[N], print real HD
│       ├── desktop.py           # Mouse real easeOutQuad, teclado, Mozilla Firefox (UIA/Marionette), WhatsApp fonético + leitura
│       ├── documents.py         # MarkItDown, PDF ABNT NBR 14724, DOCX, apresentações, diagramas e QR Code
│       ├── web_system.py        # Busca DDGS + extract, PowerShell, arquivos, Git/GH e memória SQLite FTS5
│       ├── integrations.py      # Agent Browser, Agent Reach, tradução, pesquisa profunda, FFmpeg e áudio/vídeo
│       └── network_remote.py    # Scanner Wi-Fi/LAN, Wake-on-LAN e SSH remoto
├── ui/                          # Frontend Slim Glass WebView2 (studio.html/css/js, index.html/style.css/app.js, orb.js)
├── docs/images/                 # Banner hero e capturas reais das interfaces
└── tests/test_jarvis.py         # Suíte com 59 testes unitários e de integração
```

## 2. Contrato Estruturado de Ferramentas

Toda ferramenta invocada por `core.tools.executar_ferramenta_estruturada()` retorna:

```json
{
  "ok": true,
  "resumo": "Descrição concisa e direta do resultado para o LLM e fala.",
  "dados": {},
  "proximo_passo": "Sugestão opcional de recuperação ou próxima ação (ex.: chamar clicar_elemento_id)."
}
```

## 3. Roteador Multi-LLM, Ollama Nativo & Execução Especulativa (UFO²)

1. **Fast vs. Smart Routing (`main.py`):**
   - **Conversa leve:** `NVIDIA Nemotron 3.5 Lightning 30B` (~375 ms) + apenas 4 ferramentas essenciais (~75% menos tokens).
   - **Visão / Análise / Código / Documentos:** `NVIDIA Nemotron 3.5 Super VL 120B` (~600–950 ms) → `Gemini Flash` → `GitHub Models` → `Groq` (`qwen3.8-27b` / `gpt-oss-120b` com `reasoning_effort="low"`).
   - **Offline (`Ollama /api/chat`):** `chamar_ollama_nativo()` com `think=False`, `num_ctx=4096`, `keep_alive="90s"`, prompt compacto (~900 chars) e tool-calling nativo (~1,85 s com `qwen3:1.7b`).
2. **Isolamento de Erros:** HTTP `404`/`410` coloca em cooldown apenas o modelo específico; `429` faz rotação de chave (`*_API_KEYS`) ou backoff exponencial com jitter e *handoff* mid-turn.
3. **Execução Especulativa (UFO²):** até 4 micro-ações sequenciais validadas passo a passo no mesmo turno.

## 4. Pipeline de Áudio (STT & TTS)

- **STT:** Captura assíncrona em `RawInputStream` → AC RMS + filtro passa-alta 80 Hz → gate `Silero VAD v6` → `Groq whisper-large-v3` (`temperature=0.0`) → `Groq whisper-large-v3-turbo` → **`NVIDIA Parakeet TDT 0.6B v3 INT8`** (`sherpa-onnx`, ~250 ms em CPU) → `faster-whisper` (`beam_size=3`) → `Vosk`.
- **TTS:** `Clipes Studio Lite` (0,4 ms) → `VoiceStudio MCP` (`127.0.0.1:3900/mcp/`, cache LRU em disco, guarda RAM `< 450 MB`, lock anti-fila, circuit-breaker 30 s) → `Edge Neural PT-BR` → `Kokoro PT-BR` → `Piper` → `SAPI5`. Validação obrigatória por `validar_wav()`.

## 5. Restrições de Memória (8 GB RAM)

- **Zero navegadores duplicados:** usa o Mozilla Firefox aberto (UIA DOM / Marionette `2828`).
- **Lazy loading estrito:** módulos opcionais (`vision_auth`, `voice_auth`, `cloud_memory`, `remote_bridge`, `mcp_client`, `skydive_live`) mantêm **0 MB de RAM** quando desativados.
- **Auto-unload garantido:** worker `.piper` descarrega modelos em 60 s (`del model; gc.collect()`); Ollama usa `keep_alive="90s"` e descarga ao fechar (`descarregar_ollama_ram()`).

# Arquitetura — meu-jarvis

Assistente pessoal autônomo para **Windows 11** (Orquestrador `.venv` Python 3.15 + Worker de Inferência `.piper` Python 3.12, orçamento de **8 GB RAM**), estruturado em camadas desacopladas com visão real da tela, voz oficial RVC híbrida, memória determinística SQLite FTS5, cliente MCP lazy e ponte de acesso remoto opcional.

## 1. Mapa de Módulos

```
meu-jarvis/
├── main.py                      # Cerebro (roteador Multi-API Gemini/Groq/NVIDIA/OpenRouter/Ollama, UFO² multi-ação, 429 backoff), JarvisAPI
├── core/
│   ├── ai_worker.py             # Cliente JSON-RPC persistente (reconexão automática) para o worker Python 3.12
│   ├── ai_worker_server.py      # Servidor Python 3.12 (.piper): faster-whisper (int8), kokoro-onnx, RapidOCR e Silero VAD v6 ONNX (auto-unload 60s)
│   ├── connectivity.py          # Monitor leve em cache (~15s) online/offline com failover instantâneo
│   ├── hud.py                   # Janela WinForms flutuante, recorte nativo e WDA_EXCLUDEFROMCAPTURE (0x11)
│   ├── overlay.py               # Bordas líquidas 32-bit ARGB (UpdateLayeredWindow) + cursor Win32 (SetSystemCursor)
│   ├── voice.py                 # Microfone com Silero VAD v6 (fallback RMS), barge-in <50ms, bip 50ms, STT bilíngue (Groq / faster-whisper / Vosk)
│   ├── speech.py                # TTS híbrido (RVC oficial com base Edge -> Kokoro-ONNX -> Piper -> SAPI5) e validar_wav()
│   ├── rvc_worker.py            # Worker isolado Python 3.12 (Applio) para vozes/jarvis_weights.pt
│   ├── kokoro_tts.py            # Ponte Kokoro PT-BR (in-memory, ai_worker 3.12 ou subprocesso)
│   ├── commands.py              # Atalhos diretos locais sem viagem ao LLM
│   ├── memory.py                # Memória determinística SQLite WAL + FTS5 (BM25 + Porter) + fatos_usuario
│   ├── mcp_client.py            # Cliente MCP (stdio e Streamable HTTP) 100% lazy (0 MB RAM quando mcp_servers=[])
│   ├── pc_agent.py              # Facade de compatibilidade para core/tools/vision_uia e desktop
│   ├── remote_bridge.py         # Servidor HTTP stdlib com painel mobile (/painel) protegido por Bearer Token (LAN / Tailscale)
│   ├── vision_auth.py           # Scanner Facial YuNet+SFace (3 frames + Laplaciano) e Protocolo de Segurança sob demanda
│   ├── voice_auth.py            # Biometria de voz modular (MFCC NumPy + Resemblyzer opcional, 0 MB RAM quando ociosa)
│   └── tools/
│       ├── __init__.py          # Registro unificado, catálogo sob demanda e dispatcher estruturado
│       ├── vision_uia.py        # Z-Order sem PID/YasbBar, UIA/DOM Mode, RapidOCR no Set-of-Mark [1]..[N], print real
│       ├── desktop.py           # Mouse real easeOutQuad, teclado, Mozilla Firefox (UIA/Marionette), WhatsApp SoM
│       ├── documents.py         # MarkItDown e gerador de PDF ABNT NBR 14724 (fpdf2)
│       └── web_system.py        # Busca DDGS + extract, PowerShell, arquivos, Git/GH e memória SQLite FTS5
├── ui/                          # Frontend WebView2 glassmorphism (index.html, app.js, orb.js, style.css)
└── tests/test_jarvis.py         # Suíte de testes unitários e de integração
```

## 2. Contrato Estruturado de Ferramentas

Toda ferramenta invocada por `core.tools.executar_ferramenta_estruturada()` segue o contrato padrão:

```json
{
  "ok": true,
  "resumo": "Descrição concisa e direta do resultado para o LLM e fala.",
  "dados": {},
  "proximo_passo": "Sugestão opcional de recuperação ou próxima ação (ex.: chamar clicar_elemento_id)."
}
```

## 3. Roteador Multi-API, Execução Especulativa (UFO²) e Visão Raio-X

1. **Roteador Multi-API Gratuito (`main.py`):**
   - **Visão (Set-of-Mark) e Documentos Longos (ABNT PDF):** `Google AI Studio (Gemini Flash)` → `OpenAI` → `Groq` → `NVIDIA NIM` → `OpenRouter (:free)` → `Ollama`.
   - **Chat rápido de voz:** `Groq` ↔ `Gemini Flash-Lite` (latência EMA) → `OpenAI` → `NVIDIA NIM` → `OpenRouter (:free)` → `Ollama`.
   - **HTTP 429 Backoff Exponencial com Jitter:** em erro 429, aplica backoff por provedor e alterna imediatamente para o próximo da fila sem bloquear a conversa.
2. **Execução Especulativa Multi-Ação (padrão Microsoft UFO²):** o `Cerebro` executa lotes curtos de até **4 micro-ações sequenciais** no mesmo turno, validando cada resultado e abortando o restante do lote caso algum passo falhe.
3. **Visão Raio-X + Set-of-Mark + RapidOCR:** `WDA_EXCLUDEFROMCAPTURE` (`0x00000011`) oculta o HUD da captura; Z-Order filtra Jarvis e `YasbBar`; quando a UIA retorna `< 4` controles, o `RapidOCR` no worker 3.12 mescla os textos encontrados diretamente nas caixas `[1]..[N]` do Set-of-Mark.

## 4. Worker Python 3.12 Unificado, Memória FTS5 e MCP Lazy

- **Worker Persistente (`.piper` Python 3.12):** `core/ai_worker_server.py` hospeda `faster-whisper` (`small`, `int8`, `cpu_threads=4`), `kokoro-onnx`, `rapidocr-onnxruntime` e `Silero VAD v6` (puro ONNX, 0 MB de PyTorch) com **lazy-loading** e **auto-unload em 60 s** (`del modelo; gc.collect()`).
- **Memória Determinística (`core/memory.py`):** SQLite em modo `WAL` com tabelas virtuais **FTS5 (`bm25`, `porter unicode61`)**, extração automática segura de fatos (`extrair_fatos_automaticos`, bloqueando senhas/tokens), resumos episódicos (`episodios_resumo`) e lembretes persistentes (`lembretes`).
- **Produtividade & Biometria sob Demanda:** `diagnosticar_sistema`, `gerenciar_clipboard` (sanitizado), `nota_rapida`, `agendar_lembrete`, `analisar_tela_atual`, `gerenciar_biometria_voz` e `protocolo_seguranca_facial`.
- **Cliente MCP (`core/mcp_client.py`):** baseado em `modelcontextprotocol/python-sdk` (`mcp`), suporta transporte `stdio` e `Streamable HTTP` sob demanda, mantendo **0 MB de RAM** enquanto `"mcp_servers": []` em `preferencias.json`.
- **Navegador Principal (`Mozilla Firefox`) & Painel Remoto (`GET /painel`):** controle nativo do Firefox aberto (UIA/DOM + Marionette `2828`) sem Chromium duplicado; acesso remoto protegido por `JARVIS_REMOTE_TOKEN`.

## 5. Restrições de Memória (8 GB RAM)

- **Zero navegadores duplicados:** nunca subir instâncias extras de Playwright/Chromium.
- **Lazy loading estrito:** `core/vision_auth.py` (`face_auth: false`), `core/remote_bridge.py` (`acesso_remoto: false`) e `core/mcp_client.py` (`mcp_servers: []`) mantêm **0 MB de RAM** quando desativados.
- **Auto-unload garantido:** modelos do worker 3.12 e do RVC são liberados após 60 s de ociosidade; todo áudio passa por `validar_wav()` (> 1024 bytes).

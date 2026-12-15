# Histórico de Versões (Changelog) — J.A.R.V.I.S.

Todas as evoluções relevantes do projeto `meu-jarvis` documentadas por marco de arquitetura, seguindo versionamento semântico.

---

## [v3.0.0] — 2026-12-15
### Arquitetura Cognitiva, Áudio Neural & Redesign Slim Glass

#### Adicionado
- **Transcrição Neural Local SOTA (`NVIDIA Parakeet TDT 0.6B v3 INT8` via `sherpa-onnx`):** rodando em `~250 ms` em CPU pura, 100% offline, com pontuação/acentuação PT-BR nativas e zero alucinações em silêncio, com auto-unload em 60 s (`core/ai_worker_server.py`).
- **Cliente Nativo Ollama (`/api/chat`):** `chamar_ollama_nativo()` com `think=False`, `keep_alive="90s"`, `num_ctx=4096`, prompt compacto (`montar_mensagens_ollama_compactas`), priorização de modelos quentes na RAM (`/api/ps`) e tool-calling nativo (~1,85 s offline com `qwen3:1.7b`).
- **Redesign Slim Glass v2 (Interface Studio + Barra Flutuante):** layout de 3 colunas em `ui/studio.html` / `studio.css` / `studio.js` com orbe monocromática líquida reativa ao áudio (`ui/orb.js`), paleta `Ctrl+K`, chamada estilo Dot, painel lateral retrátil e transição animada entre Studio e barra flutuante no topo.
- **Visão Zoom HD & Analisador de Áudio/Vídeo:** novos módulos `core/vision_zoom.py` (`dar_zoom_regiao_tela`, `verificar_texto_na_tela`) e `core/media_analyzer.py` (`analisar_audio`, `analisar_video` com FFmpeg + storyboard HD + STT).
- **Caixa-Preta de Logs (`core/logger.py`):** logging centralizado rotativo (`logs/jarvis.log`, `logs/erros.log`, `logs/crash_cpp.log` via `faulthandler`), captura de erros JS do WebView2 e redação automática de segredos (`[REDACTED]`).
- **Suítes Nativas Leves:** `core/brain_pool.py`, `core/cognitive_engine.py`, `core/persona.py`, `core/skills.py`, `core/hooks.py`, `core/privacy_guard.py`, `core/skydive_live.py`, `core/coder_agent.py`, `core/task_runner.py`, `core/jarvis_tasks.py`, `core/life_suite.py`, `core/creator_suite.py`, `core/doc_collections.py`, `core/plugins.py`, `core/telegram_bridge.py`, `core/teleprompter.py`, `core/biometric_vault.py`, `core/icon_gen.py`.

#### Melhorado
- **VoiceStudio MCP Blindado (`core/speech.py`):** handshake MCP completo (`X-OmniVoice-Client-Id`), resolução de perfil via `list_voices`, cache LRU em disco (`0 ms` mesmo com o estúdio fechado), guarda de RAM (`< 450 MB`), lock anti-fila e circuit-breaker de 30 s.
- **Roteamento Multi-LLM & Economia de Tokens (`main.py` · `core/tools/__init__.py`):** Fast vs. Smart routing (`NVIDIA Nemotron 3.5 Lightning 30B` ~375 ms vs. `Super VL 120B` ~600–950 ms), remoção de modelos lentos/timeout da fila, `reasoning_effort="low"` para `gpt-oss` na Groq, isolamento de HTTP `410` e corte de ~75% de tokens em conversas casuais.
- **Pipeline de Microfone Assíncrono (`core/voice.py`):** fila STT dedicada fora da thread do `RawInputStream` (fim dos overflows do PortAudio), AC RMS + filtro passa-alta ~80 Hz, calibração por percentil 30%, gate Silero VAD pré-STT e fallback `whisper-large-v3` → `whisper-large-v3-turbo` → `Parakeet TDT v3`.
- **Estabilidade C++/WinForms & Sessão Biométrica:** correção de handles 64-bit `ctypes` (`argtypes`/`restype`, `SendMessageTimeoutW`, `BeginInvoke`) e cache de sessão biométrica de 4 horas.

#### Validado
- **58/58 testes unitários e de integração** passando (`tests/test_jarvis.py`) + `teste-janela.py` (`WebView2 OK`).

---

## [v2.5.0] — 2026-12-14
### Resiliência Offline, Biometria Neural & Google Drive Sync

- **Biometria Dupla Sob Demanda:** verificação vocal neural (`3D-Speaker CAM++ 512-D ONNX` com 3 zonas adaptativas) + scanner facial ao vivo com HUD holográfico (`core/face_hud.py`, YuNet 5-landmarks + SFace ONNX multi-ângulo) + cofre biométrico criptografado.
- **Persistência Offline & Reconciliação Google Drive:** `SessionCache` com checkpoint em `sessao_ativa`, fila de pendências offline (`sync_estado`) e reconciliação com merge deduplicado na pasta `JARVIS_Memory` (`core/cloud_memory.py`).
- **Contexto Real no WhatsApp:** leitura da conversa ativa (`ler_conversa_whatsapp`), guardrails de foco/cabeçalho e resposta contextual.

---

## [v2.0.0] — 2026-12-14
### Arquitetura Modular, Visão Raio-X Set-of-Mark & Worker Python 3.12

- **Pacote Modular `core/tools/`:** refatoração do monolito em `vision_uia.py`, `desktop.py`, `documents.py`, `web_system.py` com contrato estruturado `{"ok", "resumo", "dados", "proximo_passo"}`.
- **Visão Raio-X + Set-of-Mark:** `WDA_EXCLUDEFROMCAPTURE` (`0x11`) em `core/hud.py`, filtro Z-Order (ignorando Jarvis e `YasbBar`) e mesclagem automática com `RapidOCR`.
- **Worker Persistente Python 3.12 (`.piper`):** `core/ai_worker.py` + `core/ai_worker_server.py` com lazy-loading e auto-unload em 60 s (`del model; gc.collect()`).
- **Memória SQLite WAL + FTS5 (`bm25`):** fatos permanentes, episódios e lembretes (`core/memory.py`).
- **Acesso Remoto & MCP Lazy:** painel mobile LAN/Tailscale (`core/remote_bridge.py`) protegido por `JARVIS_REMOTE_TOKEN` e cliente MCP sob demanda (`core/mcp_client.py`).
- **Overlay 32-bit ARGB & Cursor Win32:** bordas líquidas suaves via `UpdateLayeredWindow` + `SetSystemCursor` (`core/overlay.py`).

---

## [v1.0.0] — 2026-12-14
### Fundação do J.A.R.V.I.S.

- Interface inicial HUD Glassmorphism em WebView2 (`ui/index.html`, `app.js`, `style.css`).
- Primeiros motores de voz (`Edge TTS`, `Kokoro PT-BR`, `Piper`, `RVC`), controle de desktop/WhatsApp, gerador de PDF ABNT NBR 14724 e leitura de documentos via `MarkItDown`.

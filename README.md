<div align="center">

![J.A.R.V.I.S. Hero Banner](docs/images/banner-jarvis.jpg)

# J.A.R.V.I.S. — Assistente Pessoal Autônomo para Windows 11

[![Python 3.15 + 3.12](https://img.shields.io/badge/Python-3.15%20%2B%203.12%20Worker-3776AB?style=flat-square&logo=python&logoColor=white)](ARCHITECTURE.md)
[![Windows 11](https://img.shields.io/badge/Platform-Windows%2011-0078D6?style=flat-square&logo=windows11&logoColor=white)](#instalação-e-execução)
[![Tests 59/59](https://img.shields.io/badge/Tests-59%2F59%20Passing-22C55E?style=flat-square&logo=pytest&logoColor=white)](#validação-e-testes)
[![RAM Budget 8GB](https://img.shields.io/badge/RAM%20Budget-8%20GB%20Optimized-8B5CF6?style=flat-square)](#orçamento-de-memória-8-gb-ram)
[![Version v3.1.0](https://img.shields.io/badge/Release-v3.1.0-22D3EE?style=flat-square)](CHANGELOG.md)

**Agente desktop multimodal em tempo real para Windows 11**, com **Visão Raio-X** (enxerga através do próprio HUD via `WDA_EXCLUDEFROMCAPTURE`), **roteamento inteligente Multi-LLM + Ollama nativo offline**, **transcrição neural em ~250 ms (`NVIDIA Parakeet TDT 0.6B v3 INT8`)**, **voz de estúdio via VoiceStudio MCP com fallback zero-silêncio**, **biometria vocal & facial** e **interface Slim Glass em 2 modos (Studio + Barra Flutuante)**.

[Arquitetura](ARCHITECTURE.md) · [Histórico de Versões](CHANGELOG.md) · [Como Contribuir](CONTRIBUTING.md)

</div>

---

## Galeria das Interfaces

### 1. J.A.R.V.I.S. Studio (Workspace Principal — Slim Glass)
Interface dedicada multi-chat com orbe líquida monocromática reativa ao áudio, painel lateral retrátil, paleta de comandos (`Ctrl+K`), modo chamada ao vivo e análise de imagens/áudio/vídeo.

![J.A.R.V.I.S. Studio Chat](docs/images/studio-chat.png)

### 2. Barra Flutuante Minimalista no Topo (HUD Click-Through)
Ao minimizar o Studio (ou via `Alt+Espaço`), o J.A.R.V.I.S. transita suavemente para uma barra minimalista flutuante no topo da tela — invisível para capturas de tela (`WDA_EXCLUDEFROMCAPTURE`) para nunca atrapalhar a visão do agente.

![J.A.R.V.I.S. Barra Flutuante](docs/images/hud-floating.png)

### 3. Central de Plugins, MCP & Acesso Remoto · Configurações & Biometria
| Conexões, Acesso Remoto & MCP | Configurações, Voz & Biometria |
| :---: | :---: |
| ![Plugins & Acesso Remoto](docs/images/studio-hub.png) | ![Configurações & Biometria](docs/images/studio-config.png) |

---

## Principais Recursos

### Cérebro Multi-LLM + Ollama Nativo Offline (`core/brain_pool.py` · `main.py`)
- **Roteamento Fast vs. Smart + `enable_thinking` adaptativo:**
  - Conversas rápidas, voz e HUD flutuante usam `NVIDIA Nemotron 3.5 Lightning 30B` (~375 ms) com `enable_thinking=False` e economia de **~75% de tokens** via Tool Search dinâmico.
  - Visão de tela, análise, código, WhatsApp e documentos longos acionam `NVIDIA Nemotron 3.5 Super VL 120B` (~600–950 ms), ativando `enable_thinking=True` apenas em tarefas explícitas de arquitetura, planejamento ou depuração complexa no Studio (com remoção obrigatória de `<think>` antes da fala).
  - Pool agnóstico com **placar de saúde por modelo**, **descoberta dinâmica `:free` no OpenRouter** (`prompt == "0"` e `completion == "0"`, cache 15 min) e cooldown rápido em `429`/`402`/`404` entre **NVIDIA NIM**, **Groq**, **Google AI Studio (Gemini)**, **GitHub Models**, **OpenRouter**, **Cerebras**, **SambaNova**, **Mistral**, **xAI Grok**, **OpenAI** e **Ollama local**.
- **Delegação de Engenharia ao OpenCode CLI (`core/coder_agent.py`):** tarefas multi-arquivo, refatorações pesadas ou depuração em repositórios podem ser delegadas sob demanda via `delegar_opencode(tarefa, pasta)` (`shell=False`, validação de pastas permitidas, timeout `<= 150 s` e retorno compacto sanitizado).
- **Modo 100% Offline via Ollama nativo (`/api/chat`):**
  - Chamada direta ao `/api/chat` com `think=False` (corrige travamento do Qwen3 em `/v1`), prompt compacto (`~900 chars`), `num_ctx=4096`, `keep_alive="90s"` e **tool-calling nativo** (~1,8 s em CPU com `qwen3:1.7b`).
  - Priorização automática do modelo já quente na RAM (`/api/ps`) e descarga segura de memória ao encerrar.
- **Execução Especulativa (padrão Microsoft UFO²):** agrupa até 4 micro-ações no mesmo turno com validação entre passos e *handoff* mid-turn caso um provedor atinja `429`.

### Escuta Neural & Transcrição Ultra-Rápida (`core/voice.py` · `core/ai_worker_server.py`)
- **NVIDIA Parakeet TDT 0.6B v3 INT8 (`sherpa-onnx`) local:** roda 100% offline em CPU em **~250 ms**, com pontuação e acentuação PT-BR nativas e **zero alucinações em silêncio**.
- **Cascata Online → Offline:** `Groq whisper-large-v3` (`temperature=0.0`) → `Groq whisper-large-v3-turbo` → `Parakeet TDT 0.6B v3 INT8` → `faster-whisper` (`int8`, `beam_size=3`) → `Vosk`.
- **Captura assíncrona sem perda de áudio:** thread dedicada de transcrição (fim dos overflows do PortAudio), remoção de DC offset + filtro passa-alta ~80 Hz para microfones USB, calibração por percentil 30%, pré-buffer de `400 ms`, pausa de `900 ms` e **gate neural Silero VAD v6 ONNX**.
- **Barge-in em tempo real (`< 50 ms`):** interrompe a fala imediatamente quando você fala por cima, emite bip suave de 50 ms e preserva no histórico exatamente até qual palavra o J.A.R.V.I.S. havia falado.

### Voz Natural & VoiceStudio MCP (`core/speech.py`)
- **VoiceStudio MCP (`127.0.0.1:3900/mcp/`) blindado:** handshake MCP completo (`X-OmniVoice-Client-Id`), resolução automática de perfil (`list_voices`), **cache LRU em disco (`0 ms`, `0 MB RAM`)**, **guarda de RAM (`< 450 MB` livres)**, **lock anti-fila** e **circuit-breaker de 30 s**.
- **Fallback zero-silêncio garantido:** `Clipes Studio Lite (0,4 ms)` → `VoiceStudio MCP` → `Edge Neural PT-BR calibrado` → `Kokoro PT-BR ONNX` → `Piper` → `Windows SAPI5`. Todo WAV passa por `validar_wav()` (> 1024 bytes).

### Visão Raio-X, Zoom HD & Automação Segura (`core/tools/` · `core/vision_zoom.py` · `core/overlay.py`)
- **Invisibilidade do HUD na captura (`WDA_EXCLUDEFROMCAPTURE` `0x11`):** o J.A.R.V.I.S. enxerga *através* da própria janela direto para o que está atrás.
- **Set-of-Mark `[1]..[N]` + `RapidOCR` + `Zoom HD`:** detecta janela real do usuário via Z-Order (ignorando barras do sistema como `YasbBar`), combina UI Automation com OCR e amplia regiões em HD quando o texto estiver pequeno.
- **Overlay 32-bit ARGB (`UpdateLayeredWindow`) + Cursor Win32:** brilho líquido anti-aliased nas 4 bordas da tela e cursor real animado enquanto o agente opera o PC (restaurado no `finally`).
- **Automação de WhatsApp, Firefox e Mídia:** busca fonética de contatos com validação de foco/cabeçalho antes de enviar, controle nativo do Firefox (UIA/Marionette `2828`) sem Chromium duplicado, e análise de arquivos de áudio/vídeo (`core/media_analyzer.py`).

### Biometria, Memória Contínua & Caixa-Preta (`core/memory.py` · `core/logger.py`)
- **Biometria dupla sob demanda:** verificação vocal neural (**3D-Speaker CAM++ 512-D ONNX**, 3 zonas adaptativas) + reconhecimento facial ao vivo com HUD holográfico (**YuNet 5-landmarks + SFace ONNX**, multi-ângulo) + cofre criptografado (`core/biometric_vault.py`) e cache de sessão de 4 h.
- **Memória determinística + Nuvem opcional:** SQLite `WAL` + `FTS5 (bm25)`, `SessionCache` vivo (`64k chars` / `80 turnos`) com checkpoint anti-crash, extração automática de fatos (bloqueando segredos) e sincronização sob demanda com **Google Drive API v3** (`core/cloud_memory.py`) com merge deduplicado offline.
- **Caixa-preta de diagnóstico (`core/logger.py`):** registra erros Python, JavaScript/WebView2 e crashes C++ (`faulthandler`) em `logs/` com redação automática de chaves (`[REDACTED]`).

---

## Arquitetura Geral

```mermaid
flowchart TD
    UI["Interface Slim Glass (WebView2)<br/>Studio Multi-Chat + HUD Flutuante"] <--> API["JarvisAPI & Cerebro (main.py • Python 3.15)"]
    MIC["Microfone Assíncrono<br/>DC/HPF + Silero VAD + Barge-in"] --> STT["STT Híbrido<br/>Groq Whisper v3/Turbo → Parakeet TDT v3"]
    STT --> API
    API --> POOL["BrainPool Multi-LLM<br/>NVIDIA 120B/30B • Groq • Gemini • Ollama /api/chat"]
    API --> TOOLS["Pacote Modular core/tools/<br/>Visão SoM • Zoom HD • Desktop • Docs • Web/System"]
    API --> MEM["Memória & Mente Viva<br/>SQLite WAL/FTS5 • SessionCache • Drive Sync"]
    API --> TTS["Síntese Vocal (core/speech.py)<br/>VoiceStudio MCP (Cache LRU) → Edge → Kokoro → Piper → SAPI5"]
    API <--> WORKER["AI Worker Persistente (.piper • Python 3.12)<br/>Parakeet TDT v3 • Faster-Whisper • RapidOCR • Kokoro • Silero VAD • YuNet/SFace • CAM++<br/>Lazy-load + Auto-unload em 60 s"]
```

Para o mapa completo de módulos e contratos estruturados, veja [ARCHITECTURE.md](ARCHITECTURE.md).

---

## Orçamento de Memória (8 GB RAM)

O projeto foi engenheirado especificamente para rodar fluido em notebooks Windows 11 com **8 GB de RAM**:
- **Worker Python 3.12 isolado (`.piper`):** carrega modelos neurais sob demanda e executa `del model; gc.collect()` automaticamente após **60 s** de ociosidade.
- **Zero Chromium duplicado:** automação web usa o Mozilla Firefox aberto (UIA DOM / Marionette).
- **Módulos 0 MB quando desligados:** câmera/facial (`face_auth`), acesso remoto (`acesso_remoto`), sincronização Drive (`gdrive_sync`) e servidores MCP (`mcp_servers: []`) usam imports *lazy*.
- **Proteção ativa de RAM:** VoiceStudio MCP e modelos locais `3B+` do Ollama são automaticamente evitados quando a RAM livre cai abaixo de `450 MB`.

---

## Instalação e Execução

### Pré-requisitos
- **Windows 11** (64-bit) com Microsoft Edge WebView2 Runtime
- **Python 3.15** (ambiente principal `.venv`) e **Python 3.12** (worker de inferência `.piper`)
- **FFmpeg** disponível no PATH ou via Scoop
- *(Opcional)* **Ollama** local (`127.0.0.1:11434`) com `qwen3:1.7b` para modo 100% offline
- *(Opcional)* **VoiceStudio** local na porta `3900` via MCP

### Passo a passo
```powershell
# 1. Clone o repositório
git clone https://github.com/gabrieltulioBR/meu-jarvis.git
cd meu-jarvis

# 2. Crie o ambiente principal (.venv) e instale as dependências
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Configure suas variáveis de ambiente (nunca commite o .env)
Copy-Item .env.example .env
# Edite .env e preencha ao menos NVIDIA_API_KEY e/ou GROQ_API_KEY (ou GEMINI_API_KEY)

# 4. (Opcional) Configure o worker Python 3.12 (.piper) para STT/OCR/Biometria locais
# Instale no .piper: faster-whisper, sherpa-onnx, onnxruntime, rapidocr-onnxruntime, soundfile, opencv-python
# Baixe o modelo Parakeet TDT v3 INT8 para vozes/parakeet-tdt-0.6b-v3-int8/

# 5. Execute o J.A.R.V.I.S.
.\.venv\Scripts\python.exe main.py
```

### Atalhos Principais
| Atalho | Ação |
| --- | --- |
| `Alt + Espaço` | Expandir / alternar HUD flutuante |
| `Ctrl + K` | Paleta rápida de comandos no Studio |
| `Ctrl + ,` | Abrir Configurações, Voz e Biometria |
| `2× Esc` | Parada de emergência imediata (Skydive / automação) |

---

## Validação e Testes

Antes de qualquer alteração ou release, execute a suíte completa de verificação:

```powershell
# Verificação de sintaxe Python e JavaScript
.\.venv\Scripts\python.exe -W error -m py_compile main.py core\*.py core\tools\*.py tests\test_jarvis.py
node --check ui\app.js
node --check ui\studio.js

# Suíte de 59 testes unitários e de integração
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Smoke test da janela WebView2 + recorte WinForms
.\.venv\Scripts\python.exe teste-janela.py
```

---

## Segurança e Privacidade
- **Nenhum segredo no repositório:** `.env`, `credentials_gdrive.json`, `token_gdrive.json`, `jarvis_memory.db`, biometria (`vozes/owner_*`, `vozes/biometric_vault.json`), memória pessoal (`mente_jarvis/`), modelos pesados (`*.onnx`, `parakeet-tdt-0.6b-v3-int8/`) e `logs/` estão protegidos no [.gitignore](.gitignore).
- **Redação automática:** `core/privacy_guard.py` e `core/logger.py` mascaram chaves de API, tokens Bearer e PII sensível.
- **Execução segura:** comandos de sistema evitam `shell=True` interpolado, contam com hooks `PreToolUse` (`core/hooks.py`) e ponte remota protegida por `JARVIS_REMOTE_TOKEN`.

---

## Versões e Roadmap

Consulte o [CHANGELOG.md](CHANGELOG.md) para o histórico completo das versões (`v1.0.0` → `v3.1.0`).

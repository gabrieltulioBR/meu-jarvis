# Guia de Continuidade, Handoff & Atualização — Projeto J.A.R.V.I.S. (`meu-jarvis`)

Este documento existe para que **qualquer desenvolvedor ou agente de IA** possa clonar, rodar, evoluir e atualizar o J.A.R.V.I.S. sem quebrar nada e sem expor dados pessoais do proprietário.

---

## 1. Como compartilhar o projeto com segurança (Git / Handoff)

Antes de enviar o repositório ou dar `git push`, o `.gitignore` já protege automaticamente todos os dados sensíveis e pessoais:
- `.env` (todas as chaves de API, `JARVIS_REMOTE_TOKEN`, `TELEGRAM_BOT_TOKEN`)
- `credentials_gdrive.json` e `token_gdrive.json` (OAuth do Google Drive)
- `jarvis_memory.db*`, `notas_jarvis.md` e `mente_jarvis/` (memória pessoal, finanças, agenda e relacionamentos)
- `vozes/owner_*`, `vozes/biometric_vault.json`, `vozes/*.onnx`, `vozes/*.pt` (biometria facial/vocal e modelos pesados)

> **Regra de ouro:** Compartilhe apenas o código-fonte via Git (`main.py`, `core/`, `ui/`, `skills_jarvis/`, `tests/`, `requirements.txt`, `.env.example`, `ARCHITECTURE.md`, `GEMINI.md`). Na máquina do outro dev, todos os bancos SQLite e pastas `mente_jarvis/` são recriados limpos automaticamente no primeiro boot!

---

## 2. Setup em 3 Passos (Windows 11)

1. **Ambiente principal (`.venv` Python 3.12+ / 3.15):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. **Worker de inferência local (`.piper` Python 3.12 — opcional para modelos ONNX locais):**
   Instale `faster-whisper`, `kokoro-onnx`, `rapidocr-onnxruntime`, `silero-vad`, `sherpa-onnx`, `opencv-python-headless`, `soundfile`.
3. **Configuração de chaves:**
   Copie `.env.example` para `.env` e adicione pelo menos 1 chave gratuita (`GROQ_API_KEY`, `NVIDIA_API_KEY`, `GITHUB_TOKEN`, `GEMINI_API_KEY`, etc.) — ou configure direto pela UI em **Configurações & Voz → Redundância Cognitiva**.
   Para modo offline 100% local, instale o **Ollama** e rode `ollama pull qwen2.5:3b`.

---

## 3. Como Adicionar Novas Capacidades (Arquitetura Extensível)

- **Nova ferramenta (Tool):**
  1. Crie a função pura e modular em `core/tools/` (ou módulo temático sob `core/`, como `core/life_suite.py` / `core/creator_suite.py`).
  2. Registre o schema JSON em `TOOLS_SCHEMA`, o gatilho em `_GRUPOS_TOOL_SEARCH` e o dispatch em `_despachar_ferramenta_interna` em [core/tools/__init__.py](core/tools/__init__.py), respeitando o contrato `resposta_estruturada(ok, resumo, dados, proximo_passo)`.
- **Nova Skill (sem mexer em Python):**
  Crie `skills_jarvis/<nome>/SKILL.md` com frontmatter (`name`, `description`, `gatilhos`) — carregada sob demanda (0 MB extra).
- **Novo Provedor de IA no Pool Cognitivo:**
  Adicione 1 entrada no dicionário `PROVEDORES_POOL` em [core/brain_pool.py](core/brain_pool.py) (qualquer API OpenAI-compatible funciona imediatamente com rotação multi-chave e handoff mid-turn).
- **Novo Servidor MCP:**
  Adicione via aba **Conexões & Remoto → Servidores MCP** ou em `PRESETS_MCP` ([core/mcp_client.py](core/mcp_client.py)).

---

## 4. Regras de Ouro (Orçamento de 8 GB RAM & Segurança)

- **0 MB em repouso:** módulos opcionais (`remote_bridge`, `telegram_bridge`, `mcp_client`, `face_hud`, `voice_auth`, `cloud_memory`) usam imports lazy.
- **Sem Chromium duplicado:** automação web usa Mozilla Firefox (`controlar_navegador` e `agent-browser --engine firefox`).
- **Segurança:** nunca use `subprocess.Popen(..., shell=True)` com strings interpoladas; todo prompt enviado à nuvem passa pelo escudo `core/privacy_guard.py` (PasteGuard) e toda ferramenta passa por `core/hooks.py` (Safety Net).

---

## 5. Validação Obrigatória antes de qualquer Commit / Release

```powershell
.\.venv\Scripts\python.exe -W error -m py_compile main.py core\brain_pool.py core\privacy_guard.py core\life_suite.py core\creator_suite.py core\jarvis_tasks.py core\teleprompter.py core\telegram_bridge.py core\tools\network_remote.py core\tools\__init__.py tests\test_jarvis.py
node --check ui\studio.js
node --check ui\app.js
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe teste-janela.py
```

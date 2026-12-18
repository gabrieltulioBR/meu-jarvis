# CLAUDE.md — meu-jarvis

Assistente pessoal J.A.R.V.I.S. em Python (Windows 11, PC de **8 GB RAM**,
disco `C:\` cheio). Tudo pesado/temporário fica em `J:\IA\meu-jarvis\`, nunca
em `C:\` nem no Desktop do usuário.

## Arquitetura

- `main.py` — `Cerebro` (multi-provedor, loop de agente com tools, máx. 7
  passos) + `JarvisAPI` (ponte pywebview ↔ `ui/`), estado da janela, wake word.
- `core/brain_pool.py` — catálogo de provedores LLM (Groq, GitHubModels,
  NVIDIA NIM, Cerebras, SambaNova, Gemini, Grok, OpenRouter, Mistral, OpenAI,
  Ollama offline). Online: só nuvem. Offline: só Ollama, descarregado da RAM
  quando a internet volta.
- `core/segredos.py` — ÚNICA cópia de `sanitizar_segredos` e do bloqueio de arquivos secretos
  (`caminho_protegido`, `comando_toca_arquivo_protegido`): `.env`, `jarvis_memory.db`, `preferencias.json`,
  `owner_voice.json`, `owner_face.jpg`, `biometric_vault`. Use sempre daqui; não recrie regex de chave.
- `core/cerebro/` — partes puras extraídas de `Cerebro` (`erros`, `intencao`, `saida`, `constantes`, `prompt` = regras fixas + lista de tools do passo, `memoria_prompt` = ponto único de memória com orçamento); `main.py` reexporta
  os nomes antigos. `Cerebro.responder()` ainda mora em `main.py`.
- `core/tools/` — ferramentas executáveis (desktop, filesystem, PowerShell,
  WhatsApp, navegador, etc.), sempre retornando `{ok, resumo, ...}` honesto —
  nunca afirmar sucesso sem reler/confirmar no disco ou na tela.
- `core/mcp_client.py`, `core/plugins.py`, `core/skills.py` — MCP, plugins e
  skills 100% *lazy* (0 MB de RAM enquanto desligados). Gerenciados pela aba
  **Conexões** do Studio (`ui/studio.html`): Acesso Remoto | Servidores MCP |
  Plugins & Skills.
- `core/remote_bridge.py` — painel HTTP para celular (Bearer Token, rate
  limit, QR só loopback com nonce de uso único).
- `core/reflexao_pos_tarefa.py` — gancho leve de auto-melhoria (padrão
  Harness²: Propose/Probe sem editar código sozinho): grava lição curta na
  memória quando uma tarefa falha ou custa muitos passos.
- `ui/` — HTML/CSS/JS puro servido via pywebview (barra flutuante + Studio).
  Sem framework, sem build step.
- `docs/ARQUITETURA_SKYDIVE_HARNESS.md` — pesquisa e decisões sobre
  computer-use (estilo Skydive da OpenAI) e auto-melhoria de harness.

## Limites de 8 GB RAM (regra dura)

- Nunca importar `torch`/`onnx`/`kokoro`/`piper`/`whisper` no boot — só
  `importlib.util.find_spec` até o momento real de uso (offline/local).
- `ollama serve` só sobe sob demanda (fallback offline); descarrega modelos
  (`keep_alive=0`) quando a internet volta.
- MCP/plugin/skill desligado = 0 MB extra (import só dentro da função que usa).
- Prints, logs e arquivos temporários sempre em `J:\IA\meu-jarvis\temp\` (com
  limpeza automática), nunca em `C:\Users\...\Desktop`.

## Segurança (regras não negociáveis)

- Nunca ler nem commitar `.env`, `jarvis_memory.db`, `logs/`,
  `preferencias.json` — estão no `.gitignore`.
- `gerenciar_sistema_arquivos`: bloqueia path traversal (`..`); apagar/
  sobrescrever exigem `confirmar="SIM"`; sempre `.bak` ao editar.
- WhatsApp: só envia com nome exato do contato confirmado no cabeçalho da
  conversa; nunca usa `Ctrl+F` (abre busca *dentro* da conversa no WebView2) —
  usa a caixa de busca da sidebar ou `Ctrl+Alt+/`, com confirmação visual
  antes de digitar.
- Aprovação (`core/aprovacao.py`): padrão `"sensiveis"` — pede confirmação só para
  enviar WhatsApp, apagar/sobrescrever arquivo e PowerShell/git fora da allowlist de leitura (publica/
  altera); abrir/fechar app, print e consultas são automáticos. O MCP passa pelo mesmo
  `executar_ferramenta_estruturada` e o WhatsApp via MCP exige `confirmar="SIM"`.
- `executar_powershell`: destrutivos bloqueados sem `confirmar="SIM"`;
  command injection é intencional ali (execução real pedida pelo usuário), não
  é bug a "corrigir" removendo a feature.
- Segredos (chaves de API) nunca aparecem em log — `sanitizar_segredos()` /
  `mascarar()` sempre antes de imprimir.

## Fluxo de testes

```
.venv\Scripts\python.exe -m pytest tests/ -q
```

Baseline conhecido: **396 passed / 4 skipped / 0 xfailed / 0 failed** (repaginação Fases 0-3 concluída).
Banco único: `core.memory.DB_PATH` (o grafo lê de lá); o conftest isola só esse ponto.
- `tests/conftest.py` isola TODO teste (banco, preferências, biometria, mente,
  notas vão para pasta temporária). Nunca escreva teste que toque
  `jarvis_memory.db`/`preferencias.json` reais; novos caminhos de dados
  persistentes precisam ser adicionados ao conftest.
- 4 skipped = testes E2E do worker `.piper` (Python 3.12), pulados quando o
  ambiente não está instalado.
Qualquer falha *nova* é regressão real.

Para validar um provedor de IA ao vivo sem rodar o app inteiro:
`.venv\Scripts\python.exe tools\diagnosticar_cerebro.py`.

## Convenções

- Comentários, nomes de função e mensagens de erro em português do Brasil.
- Toda ferramenta que age no PC avisa progresso via `on_progresso`/
  `progressoAcao` (aparece na barra flutuante) — nunca silenciosa.
- Commits em português, claros sobre o "porquê"; nunca forçar push nem pular
  hooks sem pedido explícito do usuário.

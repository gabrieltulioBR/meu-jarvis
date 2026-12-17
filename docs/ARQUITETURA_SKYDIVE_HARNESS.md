# Base do loop estilo Skydive + padrão Harness² (pesquisa + 1º gancho leve)

Pesquisa de 2026-12-17, validada por busca web (fontes no fim). Resume o que é
real e aproveitável hoje no `meu-jarvis`, sem copiar nenhum código fechado.

## 1. OpenAI Skydive (computer use) — o que aproveitar

- Modo de computer-use da OpenAI (ChatGPT desktop, GPT-6.1 Terra) com vídeo
  contínuo em vez de screenshot avulso.
- Freio universal: **Esc 2× em <1s** ou botão Stop na tela interrompe na hora.
  Se o cursor estiver piscando num campo de texto, usar o botão Stop (Esc ali
  pode apagar o rascunho).
- A doc de Computer Use da OpenAI recomenda: se o app-alvo tem **MCP/plugin
  dedicado, prefira essa integração estruturada** a clicar na tela — automação
  visual é o último recurso, não o primeiro.

**Já implementado no Jarvis** (`core/skydive_live.py`, `main.py`):
- `core/hud.py`/`ui/app.js` têm `btnStop` com atalho Esc (1×, já é suficiente
  porque o Jarvis não corre risco de apagar rascunho — ver decisão abaixo).
- Prioridade de execução já é **MCP → ferramenta nativa → UI Automation →
  screenshot**: `core/mcp_client.py` só é importado sob demanda; ferramentas
  estruturadas (`gerenciar_sistema_arquivos`, `executar_powershell`, etc.) vêm
  antes de `inspecionar_janela_ativa`/clique real em `core/tools/__init__.py`.

**Decisão**: manter Esc simples (1×) em vez de duplo, porque aqui Esc nunca
está dentro de um campo de texto do usuário (é a janela flutuante do Jarvis).
Duplicar o atalho só adicionaria latência sem ganho de segurança real.

## 2. Google Research Harness² — o que aproveitar

Framework open-source (Apache 2.0, Google Cloud AI Research + Northwestern,
arXiv:2610.14224) que melhora o **harness** — prompt, ferramentas, memória,
skills — sem retreinar o modelo, em 3 passos: **Propose → Probe → Compose**.
Looping de auto-melhoria pede verificador/labels; sem eles, não aplica a
mudança sozinho — só propõe e registra.

**Gancho leve implementado agora** (`core/reflexao_pos_tarefa.py`, novo):
- Após uma tarefa longa (loop de agente com ≥ 2 ferramentas ou erro), grava
  1 frase curta de "lição aprendida" na memória do usuário (`core/memory.py`),
  nunca o histórico bruto — mantém o custo de tokens baixo.
- Não edita system prompt nem código sozinho (isso exigiria verificador
  confiável, que o Jarvis não tem); apenas alimenta memória para a próxima
  conversa puxar via RAG, que é o padrão "Probe" já seguro para 8 GB RAM.

## 3. NVIDIA Nemotron 3 Ultra — dados validados ao vivo

- Model ID real: `nvidia/nemotron-3-ultra-550b-a55b` (NIM: testado
  `POST https://integrate.api.nvidia.com/v1/chat/completions`, 200 OK, ~1.6s,
  chave `NIM_API_KEY`/`NVIDIA_API_KEY`).
- OpenRouter grátis: `nvidia/nemotron-3-ultra-550b-a55b:free`.
- Contexto: até 1M tokens (RULER 1M score 94.7 BF16). Tool calling: sim
  (aceita `tools`/`tool_choice`; **não** suporta `response_format` JSON
  estrito). Hardware mínimo de hospedagem: 4×GB200/B200 — por isso só existe
  via API paga/gratuita, nunca local nos 8 GB do PC.
- Adicionado em `core/brain_pool.py` nas filas NVIDIA e OpenRouter free.

## Fontes
- https://openai.com/index/meet-skydive/
- https://learn.chatgpt.com/docs/computer-use.md (menção a MCP/plugin)
- https://arxiv.org/pdf/2610.14224 (Harness²)
- https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b/modelcard
- https://openrouter.ai/nvidia/nemotron-3-ultra-550b-a55b:free

# Arquitetura — meu-jarvis

Assistente pessoal autônomo para **Windows 11** (Python 3.15, restrição de **8 GB RAM**), estruturado em camadas desacopladas com visão real da tela, voz oficial RVC híbrida e ponte de acesso remoto opcional.

## 1. Mapa de Módulos

```
meu-jarvis/
├── main.py                      # Ponto de entrada, Cerebro (8 passos + visão + ambiente), JarvisAPI, UAC opcional
├── core/
│   ├── hud.py                   # Janela WinForms flutuante, recorte nativo e WDA_EXCLUDEFROMCAPTURE (0x11)
│   ├── overlay.py               # Bordas líquidas 32-bit ARGB (UpdateLayeredWindow) + cursor Win32 (SetSystemCursor)
│   ├── voice.py                 # Microfone VAD, barge-in dinâmico, bip ~50ms, rastreio de fala e stream contínuo
│   ├── speech.py                # TTS híbrido (RVC oficial com base Edge 2.5s -> Piper -> Kokoro -> SAPI5 offline)
│   ├── rvc_worker.py            # Worker isolado Python 3.12 (Applio) para vozes/jarvis_weights.pt
│   ├── kokoro_tts.py            # Integração opcional Kokoro PT-BR com trava de falha por sessão
│   ├── commands.py              # Atalhos diretos locais sem viagem ao LLM
│   ├── memory.py                # Persistência de memórias em SQLite (jarvis_memory.db)
│   ├── pc_agent.py              # Facade de compatibilidade para core/tools/vision_uia e desktop
│   ├── remote_bridge.py         # Servidor HTTP stdlib protegido por Bearer Token (LAN / Tailscale)
│   ├── vision_auth.py           # Base modular para Scanner Facial (0 MB RAM quando face_auth=false)
│   └── tools/
│       ├── __init__.py          # Registro unificado, catálogo sob demanda e dispatcher estruturado
│       ├── vision_uia.py        # Z-Order sem PID do Jarvis, UIA/DOM Mode, Set-of-Mark [1]..[N], print real
│       ├── desktop.py           # Mouse real easeOutQuad, teclado, janelas, navegador CDP/DOM, WhatsApp SoM
│       ├── documents.py         # MarkItDown e gerador de PDF ABNT NBR 14724 (fpdf2)
│       └── web_system.py        # Busca DDGS + DDGS().extract, PowerShell, arquivos, Git/GH e SQLite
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

- Retornos compactos evitam poluir a janela de contexto do LLM (inspirado em `general-mcp-toolkit`).
- `listar_catalogo_ferramentas(categoria)` permite descoberta sob demanda por domínio (`vision`, `desktop`, `documents`, `web_system`).

## 3. Visão "Raio-X" e Grounding Set-of-Mark (SoM)

1. **`WDA_EXCLUDEFROMCAPTURE` (`0x00000011`)** em `core/hud.py` torna a janela do HUD invisível para `mss`/capturas de tela, eliminando pontos cegos.
2. **Detecção Z-Order** em `core/tools/vision_uia.py` ignora qualquer `HWND` do `os.getpid()` do Jarvis para localizar a verdadeira janela do usuário logo abaixo.
3. **Set-of-Mark (`[1]..[N]`)** desenha caixas numeradas sobre controles interativos (UIA + DOM Mode de navegadores) e permite clicar exatamente via `clicar_elemento_id(id)`.
4. **Consciência Ambiental** em `main.py` injeta ~100 tokens da janela real ativa em todo turno e anexa automaticamente a imagem Set-of-Mark em comandos visuais/contextuais.

## 4. Restrições de Memória (8 GB RAM)

- **Zero navegadores duplicados:** `controlar_navegador` conecta ao Chrome/Edge existente via CDP (`127.0.0.1:9222`) ou usa UIA DOM Mode sem abrir instâncias Playwright/Chromium extras.
- **Lazy loading estrito:** `core/vision_auth.py` (`face_auth: false`) e `core/remote_bridge.py` (`acesso_remoto: false`) consomem **0 MB de RAM** enquanto desativados.
- **Liberação de modelos pesados:** o worker RVC descarrega automaticamente após 60 segundos de inatividade e limita cache de síntese a 12 itens.
- **Web extraction leve:** usa `DDGS().extract(url, fmt="text_markdown")` nativo do `ddgs` já instalado, sem dependências pesadas adicionais.

# Regras do Workspace — meu-jarvis

- **Ambiente Python:** Sempre execute scripts e testes com `.\.venv\Scripts\python.exe`.
- **Validação obrigatória:** Antes de concluir alterações em `.py` ou `.js`, valide a sintaxe (`py_compile` / `node --check`) e rode `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` e `.\.venv\Scripts\python.exe teste-janela.py`.
- **Segurança:** Nunca use `subprocess.Popen(..., shell=True)` com strings interpoladas; prefira `os.startfile` ou listas de argumentos com `shell=False`. Proteja a ponte remota (`core/remote_bridge.py`) com Bearer Token (`JARVIS_REMOTE_TOKEN`).
- **Layout:** Mantenha `.top-bar` (`y=0..54`) e `#hudPanel` (`y=60..460`) alinhados ao recorte nativo de `core/hud.py`, preservando `WDA_EXCLUDEFROMCAPTURE` (`0x00000011`).
- **Organização:** Use Git para versionamento; não deixe arquivos `.bak`, `.zip` ou pastas `backup-*` na raiz.
- **Arquitetura Modular (`ARCHITECTURE.md`):**
  - Ferramentas devem residir no pacote `core/tools/` (`vision_uia.py`, `desktop.py`, `documents.py`, `web_system.py`, registradas em `__init__.py`).
  - Respeitar o contrato estruturado `{"ok": bool, "resumo": str, "dados": dict, "proximo_passo": str}` em `executar_ferramenta_estruturada`.
- **Orçamento de Memória (8 GB RAM):**
  - Nunca subir instâncias duplicadas de Chromium/Playwright em runtime; use CDP (`127.0.0.1:9222`) ou UIA DOM Mode.
  - Módulos opcionais (`core/vision_auth.py`, `core/remote_bridge.py`) devem manter **0 MB de RAM** com imports lazy quando desativados em `preferencias.json`.

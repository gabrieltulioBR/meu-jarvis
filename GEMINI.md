# Regras do Workspace — meu-jarvis

- **Ambiente Python:** Sempre execute scripts e testes com `.\.venv\Scripts\python.exe`.
- **Validação obrigatória:** Antes de concluir alterações em `.py` ou `.js`, valide a sintaxe e rode `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` e `.\.venv\Scripts\python.exe teste-janela.py`.
- **Segurança:** Nunca use `subprocess.Popen(..., shell=True)` com strings interpoladas; prefira `os.startfile` ou listas de argumentos com `shell=False`.
- **Layout:** Mantenha `.top-bar` (`y=0..54`) e `#hudPanel` (`y=60..460`) alinhados ao recorte nativo de `core/hud.py`.
- **Organização:** Use Git para versionamento; não deixe arquivos `.bak` ou pastas `backup-*` na raiz.

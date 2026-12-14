# Regras do Workspace — meu-jarvis

- **Ambiente Python:** Sempre execute scripts e testes usando `.\.venv\Scripts\python.exe` (Python 3.15).
- **Validação obrigatória:** Antes de concluir qualquer alteração em `.py`, valide a sintaxe com `ast.parse` e rode a suíte `.\.venv\Scripts\python.exe -m unittest discover -s tests`.
- **Segurança:** Nunca use `subprocess.Popen(..., shell=True)` com strings interpoladas; prefira `os.startfile` ou listas de argumentos com `shell=False`.
- **Organização:** Não crie arquivos `.bak` nem pastas `backup-*` na raiz do projeto; use o Git para controle de versão.
- **Interface & Janela:** Mantenha o layout de `ui/style.css` alinhado ao recorte nativo de `core/hud.py` e nunca execute `webview.start()` fora de `if __name__ == "__main__":`.

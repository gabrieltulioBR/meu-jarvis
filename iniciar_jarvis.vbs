' Inicia o J.A.R.V.I.S. sem janela de console/PowerShell (2 cliques ou inicializacao automatica do Windows)
' Executa: .venv\Scripts\pythonw.exe main.py
Set shell = CreateObject("WScript.Shell")
shell.Run "J:\IA\meu-jarvis\.venv\Scripts\pythonw.exe J:\IA\meu-jarvis\main.py", 0, False

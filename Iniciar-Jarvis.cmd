@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
 echo Ambiente .venv ausente. Consulte LEIA-ME.md.
 pause
 exit /b 1
)
rem Instancia unica: se ja estiver aberto, apenas traz a barra flutuante para frente.
rem Falhas de boot ficam em logs\startup.log (e aparecem numa caixa de erro).
start "" ".venv\Scripts\pythonw.exe" "jarvis_launcher.pyw"

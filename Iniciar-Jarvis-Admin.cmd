@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
 echo Ambiente .venv ausente. Consulte LEIA-ME.md.
 pause
 exit /b 1
)
powershell -NoProfile -Command "Start-Process -FilePath '%~dp0.venv\Scripts\pythonw.exe' -ArgumentList '"%~dp0main.py"' -WorkingDirectory '%~dp0' -Verb RunAs"

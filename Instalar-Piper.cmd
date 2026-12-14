@echo off
cd /d "%~dp0"
echo Instalando voz brasileira local em ambiente isolado...
if not exist ".piper\Scripts\python.exe" (
 uv venv --python 3.12 .piper
 if errorlevel 1 goto falha
)
uv pip install --python .piper\Scripts\python.exe "piper-tts>=1.3,<2"
if errorlevel 1 goto falha
.piper\Scripts\python.exe core\instalar_piper.py
if errorlevel 1 goto falha
echo Voz instalada. Reinicie o Jarvis e escolha Piper local.
pause
exit /b 0
:falha
echo Falha ao instalar. Verifique internet, uv e Python 3.12. O Jarvis continua disponivel.
pause
exit /b 1

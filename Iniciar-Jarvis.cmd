@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

rem Detecta o Python em ordem: .venv\Scripts (uv/venv padrao), venv\Scripts, depois PATH (inclui uv).
rem uv venv NAO gera pythonw.exe por padrao (so python.exe) -- por isso o antigo checklist de
rem pythonw.exe dava "Ambiente .venv ausente" com um .venv valido. Agora detectamos python.exe
rem e, se existir pythonw.exe ao lado, usamos ele so para abrir sem janela de console.
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY if exist "venv\Scripts\python.exe" set "PY=venv\Scripts\python.exe"
if not defined PY (
  for /f "delims=" %%P in ('where python 2^>nul') do (
    if not defined PY set "PY=%%P"
  )
)

if not defined PY (
  echo Nenhum Python encontrado ^(.venv, venv ou PATH/uv^). Consulte LEIA-ME.md.
  echo Dica: rode "py -3.12 -m venv .venv" ou "uv venv" na pasta do projeto.
  pause
  exit /b 1
)

set "PYW=!PY:python.exe=pythonw.exe!"
if not exist "!PYW!" set "PYW=!PY!"

rem Instancia unica: se ja estiver aberto, apenas traz a barra flutuante para frente.
rem Falhas de boot ficam em logs\startup.log (e aparecem numa caixa de erro).
start "" "!PYW!" "jarvis_launcher.pyw"

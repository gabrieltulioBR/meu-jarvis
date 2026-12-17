@echo off
rem Liga/desliga o J.A.R.V.I.S. na Inicializacao do Windows.
rem   Inicializacao-Windows.cmd on   -> cria atalho (abre a barra flutuante VISIVEL ao logar)
rem   Inicializacao-Windows.cmd off  -> remove o atalho
rem   Inicializacao-Windows.cmd      -> mostra o estado atual
set "LNK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\iniciar_jarvis.lnk"
if /i "%~1"=="off" (
 if exist "%LNK%" del "%LNK%"
 echo Inicializacao automatica DESLIGADA.
 exit /b 0
)
if /i "%~1"=="on" (
 powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:APPDATA+'\Microsoft\Windows\Start Menu\Programs\Startup\iniciar_jarvis.lnk'); $s.TargetPath=$env:WINDIR+'\System32\wscript.exe'; $s.Arguments='\"%~dp0iniciar_jarvis.vbs\"'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0ui\jarvis_icon.ico'; $s.Save()"
 echo Inicializacao automatica LIGADA ^(barra flutuante visivel, instancia unica^).
 exit /b 0
)
if exist "%LNK%" (echo Estado: LIGADA) else (echo Estado: DESLIGADA)

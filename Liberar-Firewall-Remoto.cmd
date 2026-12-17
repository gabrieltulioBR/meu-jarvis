@echo off
rem Libera o painel remoto do J.A.R.V.I.S. (TCP 8765) SOMENTE em redes Privadas (Wi-Fi de casa / Tailscale).
rem Redes Publicas continuam bloqueadas. Pede elevacao (UAC) uma unica vez.
net session >nul 2>&1
if %errorlevel% neq 0 (
 powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
 exit /b
)
netsh advfirewall firewall delete rule name="JARVIS Painel Remoto 8765" >nul 2>&1
netsh advfirewall firewall add rule name="JARVIS Painel Remoto 8765" dir=in action=allow protocol=TCP localport=8765 profile=private
echo.
echo Regra criada: TCP 8765 liberada apenas no perfil Privado.
echo Para remover: netsh advfirewall firewall delete rule name="JARVIS Painel Remoto 8765"
pause

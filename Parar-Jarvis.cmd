@echo off
rem Encerra QUALQUER processo do J.A.R.V.I.S. deste projeto (pythonw/python com main.py ou jarvis_launcher.pyw).
rem Nao toca em outros Pythons da maquina.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
 "$alvo = (Resolve-Path '%~dp0').Path.TrimEnd('\');" ^
 "$p = Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe'\" | Where-Object { $_.CommandLine -and ($_.CommandLine -match 'jarvis_launcher\.pyw' -or ($_.CommandLine -match 'main\.py' -and $_.CommandLine -like ('*' + $alvo + '*'))) };" ^
 "if (-not $p) { 'Nenhum J.A.R.V.I.S. rodando.' } else { $p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; 'Encerrado PID ' + $_.ProcessId } }"

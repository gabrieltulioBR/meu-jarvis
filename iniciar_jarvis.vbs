' Inicia o J.A.R.V.I.S. sem janela de console (2 cliques ou inicializacao do Windows).
' Usa jarvis_launcher.pyw: instancia unica (se ja estiver aberto, so traz a barra
' para frente) e qualquer falha de boot vai para logs\startup.log + caixa de erro.
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
raiz = fso.GetParentFolderName(WScript.ScriptFullName)
pyw = raiz & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(pyw) Then
  MsgBox "Ambiente .venv ausente em " & raiz & ". Consulte LEIA-ME.md.", 16, "J.A.R.V.I.S."
  WScript.Quit 1
End If
shell.CurrentDirectory = raiz
shell.Run """" & pyw & """ """ & raiz & "\jarvis_launcher.pyw""", 0, False

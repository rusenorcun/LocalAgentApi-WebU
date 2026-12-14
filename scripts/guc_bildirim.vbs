' LocalAgent guc bildirimini konsol penceresi acmadan baslatir (oturum acilisinda zamanlanmis gorev).
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.Run "powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & dir & "\guc_bildirim.ps1""", 0, False

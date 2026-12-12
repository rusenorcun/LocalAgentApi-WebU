' ComfyUI'yi konsol penceresi acmadan baslatir (cift tiklayin). Log: C:\AI\ComfyUI_windows_portable\comfyui.log
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & dir & "\start_comfyui_hidden.ps1""", 0, False

# ComfyUI otomatik baslatma gorevini kaldirir (calisan ComfyUI'ye dokunmaz; durdurmak icin stop_comfyui.ps1).
$taskName = "LocalAgent-ComfyUI"
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
  Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
  Write-Host "Gorev kaldirildi: $taskName"
} else {
  Write-Host "Gorev zaten yok: $taskName"
}

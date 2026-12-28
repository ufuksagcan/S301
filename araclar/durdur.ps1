# Stops the training. The model is saved every few minutes, so little is lost.
Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -match '-m s301 (train|search)' } |
  ForEach-Object { & taskkill.exe /PID $_.ProcessId /T /F 2>$null | Out-Null }
Write-Host 'Egitim durduruldu. Devam etmek icin "S301 devam et" dosyasini ac.'
Start-Sleep 4

# Stops the training and the path search. The model is saved every few minutes, so little is lost.
Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -match '-m s301 (train|search|merge)|arama\w*\.py' } |
  ForEach-Object { & taskkill.exe /PID $_.ProcessId /T /F 2>$null | Out-Null }
Write-Host 'Egitim ve arama durduruldu, bilgisayari kapatabilirsin. Devam etmek icin "S301 devam et" dosyasini ac.'
Start-Sleep 4

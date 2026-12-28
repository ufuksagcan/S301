# Continues the training from the newest saved model, with the options of the last start.
$root = Split-Path $PSScriptRoot
Set-Location $root
if (Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -match '-m s301 train' }) {
  Write-Host 'Egitim zaten calisiyor.'; Start-Sleep 4; exit 0
}
if (-not (Get-Process steam -ErrorAction SilentlyContinue)) { Write-Host 'Once Steam acik olmali.'; Start-Sleep 6; exit 1 }
$bat = Join-Path $root 'egitim.bat'
$number = { [long]($_.BaseName -replace '\D', '') }
$last = Get-ChildItem runs\bolum1\model_*_steps.zip -ErrorAction SilentlyContinue | Sort-Object $number | Select-Object -Last 1
$text = Get-Content $bat -Encoding Default
if ($last) {
  # The old run is moved away, so that its log is kept
  $run = 'bolum1-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
  $legs = Select-String -Path runs\bolum1.log -Pattern 'acik_oda\s*\|\s*(\d+)' | Select-Object -Last 1
  New-Item -ItemType Directory "runs\$run" | Out-Null
  foreach ($p in 'runs\bolum1', 'runs\bolum1.log', 'runs\bolum1.err.log') { if (Test-Path $p) { Move-Item $p "runs\$run\" -ErrorAction Stop } }
  $resume = '--resume "' + (Join-Path $root "runs\$run\bolum1\$($last.Name)") + '"'
  $text = $text -replace '--resume "[^"]*"', $resume.Replace('$', '$$')
  if ($legs) { $text = $text -replace '--legs \d+', "--legs $($legs.Matches[0].Groups[1].Value)" }
  $text | Set-Content $bat -Encoding Default
}
Start-Process $bat -WindowStyle Minimized
Write-Host 'Egitim kaldigi yerden basladi. Oyun pencereleri bir iki dakikada acilir.'
Start-Sleep 5

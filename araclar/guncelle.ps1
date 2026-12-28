# Installs one tested version and continues training. Needs internet only for the first step.
$ErrorActionPreference = 'Stop'
$commit = 'd62040675b9772f1a0cfdd345f54abf193ed1fb8'
$base = "https://raw.githubusercontent.com/ufuksagcan/S301/$commit"
$root = Join-Path $HOME 'Downloads\s301-test\s301-test'
$game = 'C:\Program Files (x86)\Steam\steamapps\common\Celeste'
$dll = Join-Path $game 'Mods\S301Bridge\bin\S301Bridge.dll'
$files = @{
  's301/__main__.py'       = '05314eb8fcc9c6531a7a602d1a7ac62b502b9028c23261a1a42f331a9eddd9dd'
  's301/client.py'         = '988776a5a2d270152eb1ca47f8860034a7a453b05874d336fc572c80e082351b'
  's301/env.py'            = '50004d025d998be12ad1b7b7edf93b613e60389266a7e9d2309a5992e75a1f6d'
  's301/fake_game.py'      = 'dbad72a7a3acbb4279d08ae5b263f4e539ccfce35604b788d2515fef18632d86'
  's301/launch.py'         = '4fba862e621a37062a480f7432ba40e9fb8a0ac047dd0966d6f51c9692b4abdd'
  's301/model.py'          = 'b5f89c79391bf9f8924a1bc81c37535eb4e98984c61f7c3df42589dbe98072e9'
  's301/navigation.py'     = 'c9124f77d1b49086543ba01d7738d53165ae8875fa9d13e9a7c9934d6eab0110'
  's301/progress.py'       = '9185069432e93f95fbe8f97860e3c88b02a62011bd1ee398bbedf5a5514af51d'
  'mod/bin/S301Bridge.dll' = '91f0a4596ed4886d67cf1b55a9130b696c31f28e9c66260afe4f8298e258bc00'
}
Set-Location $root
$new = Join-Path $root "indirilen-$($commit.Substring(0,7))"
foreach ($f in $files.Keys) {
  $to = Join-Path $new $f
  New-Item -ItemType Directory -Force (Split-Path $to) | Out-Null
  & curl.exe -fsSL --retry 5 -o $to "$base/$f"
  if ($LASTEXITCODE -ne 0 -or (Get-FileHash $to -Algorithm SHA256).Hash -ne $files[$f]) { throw "Download failed: $f. Nothing was changed." }
}
Write-Host 'INDIRME TAMAM - internet kapatilabilir'

function Start-Training($resume, $legs) {
  $bat = Join-Path $root 'egitim.bat'
  $route = '1,2,3,4,3b,5,6,6a,6b,6c,7,8,8b,9,9b,10a,11,12,12a,end'
  @(
    '@echo off', 'title S301 egitim - kapatma', 'set PYTHONUTF8=1', "cd /d `"$root`"",
    ".venv\Scripts\python -u -m s301 train --route $route --unlock 0.7 --legs $legs --explore 0.5 --entropy 0.02 --envs 8 --steps 30000000 --threads 8 --port 33021 --resume `"$resume`" --out runs\bolum1 --launch `"$game\Celeste.exe`" > runs\bolum1.log 2> runs\bolum1.err.log"
  ) | Set-Content $bat -Encoding Default
  Start-Process $bat -WindowStyle Minimized
}
function Stop-Training {
  Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -match '-m s301 train' } |
    ForEach-Object { & taskkill.exe /PID $_.ProcessId /T /F 2>$null | Out-Null }
  Start-Sleep 5
}
function Save-Run($name) {
  New-Item -ItemType Directory "runs\$name" | Out-Null
  foreach ($p in 'runs\bolum1', 'runs\bolum1.log', 'runs\bolum1.err.log') { if (Test-Path $p) { Move-Item $p "runs\$name\" } }
}
function Copy-Code($from) { Copy-Item "$from\s301\*.py" "$root\s301\" -Force; Copy-Item "$from\mod\bin\S301Bridge.dll" $dll -Force }

# Current state, before anything is stopped
$found = Select-String -Path runs\bolum1.log -Pattern 'acik_oda\s*\|\s*(\d+)' | Select-Object -Last 1
if (-not $found) { throw 'Open room count not found in the log. Nothing was changed.' }
$legs = $found.Matches[0].Groups[1].Value
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$old = Join-Path $root "onceki-$stamp"
New-Item -ItemType Directory -Force "$old\s301", "$old\mod\bin" | Out-Null
Copy-Item s301\*.py "$old\s301\"; Copy-Item $dll "$old\mod\bin\"

$ErrorActionPreference = 'Continue'
Stop-Training
$run = "bolum1-$stamp"
Save-Run $run
$last = Get-ChildItem "runs\$run\bolum1\model_*_steps.zip" | Sort-Object { [int]($_.BaseName -replace '\D', '') } | Select-Object -Last 1
Write-Host "Kayit: $($last.Name), acik oda: $legs"
Copy-Code $new
Start-Training $last.FullName $legs

# The new version must write its first table, otherwise go back
foreach ($i in 1..40) {
  Start-Sleep 10
  if ((Test-Path runs\bolum1.log) -and (Select-String -Path runs\bolum1.log -Pattern 'total_timesteps' -Quiet)) { Write-Host 'YENI SURUM CALISIYOR'; exit 0 }
}
Write-Host 'Yeni surum baslamadi, eskisine donuluyor'
Get-Content runs\bolum1.err.log -Tail 40
Stop-Training
Save-Run "basarisiz-$stamp"
Copy-Code $old
Start-Training $last.FullName $legs
Write-Host 'ESKI SURUM YENIDEN BASLATILDI'
exit 1

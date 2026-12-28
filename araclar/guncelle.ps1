# Installs one tested version and continues training. Needs internet only for the first step.
# -From: continue from the newest checkpoint at or before this step. -Rooms: number of open rooms.
param([int]$From = [int]::MaxValue, [int]$Rooms = 0)
$ErrorActionPreference = 'Stop'
$commit = 'ff3ccaeaa6c81ce29569b0af279f0a5e44b30f73'
$base = "https://raw.githubusercontent.com/ufuksagcan/S301/$commit"
$root = Join-Path $HOME 'Downloads\s301-test\s301-test'
$game = 'C:\Program Files (x86)\Steam\steamapps\common\Celeste'
$dll = Join-Path $game 'Mods\S301Bridge\bin\S301Bridge.dll'
$files = @{
  's301/__main__.py'       = 'c29aa347b0fbec13107eebd116d7d2cc9f541303d23ed1a8ed71292e2f70a99d'
  's301/client.py'         = 'af80ea3ff0af5bbba253457ae3229ab596deba25c4ae0f65114fd8a1cec5f82e'
  's301/env.py'            = 'b01aad4a927c00a23dfaf16633cf6bfa3b2748240117ecc6385f60634c093dc4'
  's301/fake_game.py'      = 'c44d2ea477612e75aed65d0d3bce9916053d99817f8b0fa78d90a496bc6f5a38'
  's301/launch.py'         = 'd19a8b4fd97c56e02011361af92fb287fea1889277df187be5afca7ee200600a'
  's301/model.py'          = 'b5f89c79391bf9f8924a1bc81c37535eb4e98984c61f7c3df42589dbe98072e9'
  's301/navigation.py'     = 'ed6cbf6506aaeef43542b7695f38143061f90f4bfaabb0156a60fb04ac80f274'
  's301/progress.py'       = 'a371764dfd983043e9a429e803ff9d11799d68e123910d94da521919598d0272'
  'mod/bin/S301Bridge.dll' = '9aa9613d1234bde046ffaa72c8a67de802247244d48991dddf70ee4ce1ded0a7'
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
  $route = '1,2,3,4,3b,5,6,6a,6b,6c,7,8,8b,9,9b,10a,11,12,12a,end,bitis'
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
  foreach ($p in 'runs\bolum1', 'runs\bolum1.log', 'runs\bolum1.err.log') {
    # Kapanan program dosyayi birkac saniye daha tutabilir
    foreach ($try in 1..30) {
      if (-not (Test-Path $p)) { break }
      Move-Item $p "runs\$name\" -ErrorAction SilentlyContinue
      if (Test-Path $p) { Start-Sleep 1 }
    }
    if (Test-Path $p) { Write-Host "Tasinamadi: $p" }
  }
}
function Copy-Code($from) { Copy-Item "$from\s301\*.py" "$root\s301\" -Force; Copy-Item "$from\mod\bin\S301Bridge.dll" $dll -Force }

# Current state, before anything is stopped
$found = Select-String -Path runs\bolum1.log -Pattern 'acik_oda\s*\|\s*(\d+)' | Select-Object -Last 1
if (-not $found) { throw 'Open room count not found in the log. Nothing was changed.' }
$legs = $found.Matches[0].Groups[1].Value
if ($Rooms) { $legs = $Rooms }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$old = Join-Path $root "onceki-$stamp"
New-Item -ItemType Directory -Force "$old\s301", "$old\mod\bin" | Out-Null
Copy-Item s301\*.py "$old\s301\"; Copy-Item $dll "$old\mod\bin\"

$ErrorActionPreference = 'Continue'
Stop-Training
$run = "bolum1-$stamp"
Save-Run $run
$last = Get-ChildItem "runs\$run\bolum1\model_*_steps.zip" |
  Where-Object { [int]($_.BaseName -replace '\D', '') -le $From } | Sort-Object { [int]($_.BaseName -replace '\D', '') } | Select-Object -Last 1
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

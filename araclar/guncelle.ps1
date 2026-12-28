# Installs one tested version and continues training. Needs internet only for the first step.
# -Checkpoint: continue from this file (in a folder of an earlier run) instead of the newest one.
# -Rooms: number of open rooms.
param([string]$Checkpoint = '', [int]$Rooms = 0)
$ErrorActionPreference = 'Stop'
if ($Checkpoint) { $Checkpoint = (Resolve-Path $Checkpoint).Path }
$commit = '03e3ec7c41dce0033d8e55c393f97535b6da09a4'
$base = "https://raw.githubusercontent.com/ufuksagcan/S301/$commit"
$root = Join-Path $HOME 'Downloads\s301-test\s301-test'
$game = 'C:\Program Files (x86)\Steam\steamapps\common\Celeste'
$dll = Join-Path $game 'Mods\S301Bridge\bin\S301Bridge.dll'
$files = @{
  's301/__main__.py'       = '2c016a16d9928b8140a48daa1cb45b5b45c718b12129f8046e9fdc32ceb76a98'
  's301/client.py'         = '1b0ab0ce91b442a783297fe06ef9b3d33c898f1ccbf2a135ced70783e568309b'
  's301/env.py'            = '02b95d8484342aa354b9e9bec0a54999a594e9d9e6cf20f27d9239661b128588'
  's301/fake_game.py'      = 'b3d14a2148aca0a02346e518b889e8e343e79cc4c6d2aa5df038986fb96d5b09'
  's301/launch.py'         = 'd19a8b4fd97c56e02011361af92fb287fea1889277df187be5afca7ee200600a'
  's301/model.py'          = 'de0c58521a651caa2833ea3e4a119f73fd99f7f63d66c4b386c28c893f4daeaa'
  's301/navigation.py'     = '726ede9f1bea495cc88ebe2d30042a64884c2472ef9a62e27099098ffb34efe3'
  's301/search.py'         = '0000000000000000000000000000000000000000000000000000000000000000'
  's301/progress.py'       = '65cb289edb723c8db13a577ea3826f668a73439ce05e4dcfc1b6533aac06c432'
  'mod/bin/S301Bridge.dll' = 'f311dbefac9b4d4ff9004cdbe6e1123198b59defa13b3dc36464aa04b578ce37'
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

$bat = Join-Path $root 'egitim.bat'
function Start-Training($resume, $legs) {
  $route = '1,2,3,4,3b,5,6,6a,6b,6c,7,8,8b,9,9b,10a,11,12,12a,end,bitis'
  # Arama programinin buldugu yollar, varsa
  $paths = if (Test-Path 'runs\yollar.json') { ' --paths runs\yollar.json' } else { '' }
  @(
    '@echo off', 'title S301 egitim - kapatma', 'set PYTHONUTF8=1', "cd /d `"$root`"",
    ".venv\Scripts\python -u -m s301 train --route $route --unlock 0.7 --legs $legs --explore 0.7$paths --entropy 0.02 --learning-rate 0.00015 --envs 10 --steps 30000000 --threads 8 --port 33021 --resume `"$resume`" --out runs\bolum1 --launch `"$game\Celeste.exe`" > runs\bolum1.log 2> runs\bolum1.err.log"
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
if (Test-Path $bat) { Copy-Item $bat "$old\" }

$ErrorActionPreference = 'Continue'
Stop-Training
$run = "bolum1-$stamp"
Save-Run $run
$last = Get-ChildItem "runs\$run\bolum1\model_*_steps.zip" |
  Sort-Object { [int]($_.BaseName -replace '\D', '') } | Select-Object -Last 1
if ($Checkpoint) {
  # The chosen file may have been moved together with the run that was just stopped
  $current = Join-Path $root 'runs\bolum1\'
  if ($Checkpoint.StartsWith($current, 'OrdinalIgnoreCase')) { $Checkpoint = Join-Path "$root\runs\$run\bolum1" $Checkpoint.Substring($current.Length) }
  $last = Get-Item $Checkpoint
}
if (-not $last) {
  Write-Host 'Kayit bulunamadi, egitim BASLATILMADI'
  exit 2
}
Write-Host "Kayit: $($last.Name), acik oda: $legs"
Copy-Code $new
Start-Training $last.FullName $legs

# The new version must write its first table, otherwise go back
foreach ($i in 1..40) {
  Start-Sleep 10
  if ((Test-Path runs\bolum1.err.log) -and (Select-String -Path runs\bolum1.err.log -Pattern 'Traceback' -Quiet)) { break }
  if ((Test-Path runs\bolum1.log) -and (Select-String -Path runs\bolum1.log -Pattern 'total_timesteps' -Quiet)) { Write-Host 'YENI SURUM CALISIYOR'; exit 0 }
}
Write-Host 'Yeni surum baslamadi, eskisine donuluyor'
Get-Content runs\bolum1.err.log -Tail 40
Stop-Training
Save-Run "basarisiz-$stamp"
Copy-Code $old
$oldBat = Join-Path $old (Split-Path $bat -Leaf)
if (Test-Path $oldBat) {
  # The old code does not know the new options, so it needs its own command
  $resume = '--resume "' + $last.FullName + '"'
  (Get-Content $oldBat -Encoding Default) -replace '--legs \d+', "--legs $legs" -replace '--resume "[^"]*"', $resume.Replace('$', '$$') | Set-Content $bat -Encoding Default
  Start-Process $bat -WindowStyle Minimized
} else { Start-Training $last.FullName $legs }
Write-Host 'ESKI SURUM YENIDEN BASLATILDI'
exit 1

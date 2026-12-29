# Installs one tested version and continues training. Needs internet only for the first step.
# -Checkpoint: continue from this file (in a folder of an earlier run) instead of the newest one.
# -Rooms: number of open rooms. -Copies: number of games.
# -Focus: the first N rooms are left to a frozen model and not played.
# -Only: just these rooms are played, for example -Only "2:7,2:9,2:10". Quote the list.
# -Chapter2: train chapter 2 alone, starting from the finished chapter 1 model given with -Checkpoint.
param([string]$Checkpoint = '', [int]$Rooms = 0, [int]$Copies = 10, [switch]$Chapter2, [int]$Focus = 0, [string]$Only = '')
$ErrorActionPreference = 'Stop'
if ($Checkpoint) { $Checkpoint = (Resolve-Path $Checkpoint).Path }
$commit = '69a7140cc2b9b3b6fa51a1331fbdedb92b61bf5b'
$base = "https://raw.githubusercontent.com/ufuksagcan/S301/$commit"
$root = Join-Path $HOME 'Downloads\s301-test\s301-test'
$game = 'C:\Program Files (x86)\Steam\steamapps\common\Celeste'
$dll = Join-Path $game 'Mods\S301Bridge\bin\S301Bridge.dll'
$files = @{
  's301/__main__.py'       = '0c27aa43015e9fc3289e50dc7c61ba817bb8dbaef66cc73c0c9c7766069a53ac'
  's301/client.py'         = '6460a29af530528420a5fb4ad4f31ddcffcf5b2b37fd4bd928b537c26e0e65d3'
  's301/env.py'            = 'b7ab286b7527a07a6950d3b68d5b1244069e2f7e10c24238eddfc9c1eb31d5f0'
  's301/fake_game.py'      = '387d9096ac10d6a97eda96516abf8fa9bc7d27e3b0acd8fdb634d4a223039270'
  's301/imitate.py'        = '0ece4449ab4f5fcbf82d85e43bfe26243de3299c5e2055dd69c620a26dc6f8db'
  's301/remind.py'         = 'd211866a70f8d3487f7424b2fdd6a8353ee5e2f1bfd957567e53a168e6d385b2'
  's301/launch.py'         = 'd19a8b4fd97c56e02011361af92fb287fea1889277df187be5afca7ee200600a'
  's301/model.py'          = '29d1886f29e037aeb048b337a0982408e61668db7f80cba3afea434dc6a0f103'
  's301/navigation.py'     = '51cab1a5dccaab701ea9a31ae8cb4a060b462d95fa395e48a2705efe3fd9ad6a'
  's301/search.py'         = '05ce15c403ad298e90d33891a5b714f4d80e31453fe7c4d052b47653bf63085f'
  's301/merge.py'         = '4e9eabb448911e09673c6173619fe978a45a7a1530ef268d8b2faebd84cb8cfe'
  's301/progress.py'       = '39316a18eb295c682eb64423f4a50eb7e5a3943e9e134c94af41255b69267b3a'
  'yollar/bolum1.json'     = '3e680a2ee4e3f989bd0954551519b9ba3f33f91c2268a447cea8e46d3fa28a85'
  'yollar/bolum2.json'     = 'dcf5a5d9876a23a69bf0bfe68117d8b64a311faebdeba1b7262120bb6ce5bdda'
  'yollar/bolum3.json'     = '7d51b3d443226917a51e4e23fd90f32f0f17fd30dc2aba6674cc89a95961b724'
  'mod/bin/S301Bridge.dll' = '0080c3598797b176bc2cf1ded04dbd06dfcaa9982b4b2df99052332b8ea52100'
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
  # Odalarda izlenecek yollar
  $guides = ' --guide yollar\bolum1.json'
  if ($Chapter2) {
    # Bolumler ayri ogrenilir, sonra tek modelde birlestirilir
    $route = '2:start,2:0,2:1,2:d0,2:d7,2:d8,2:d3,2:d3#2,2:d2,2:d0#2,2:1#2,2:0#2,2:3x,2:3,2:4,2:5,2:6,2:7,2:8,2:9,2:10,2:2,2:11,2:12b,2:12,2:13,2:end_0,2:end_1,2:end_2,2:end_3,2:end_4,2:end_3b,2:end_5,2:end_6,bitis'
    $paths = if (Test-Path 'runs\yollar2.json') { ' --paths 2:runs\yollar2.json' } else { '' }
    # Bu bolumde atilma cok daha gerekli, yerden atilmanin bedeli dusuk
    # Arama yolunun gectigi noktalar varsa uzun odalarda ilerleme onlarin sirasiyla olculur
    $ordered = if (Test-Path 'runs\sirali2.json') { ' runs\sirali2.json' } else { '' }
    $guides = " --guide yollar\bolum2.json$ordered --dash-cost 0.1"
    if ($Only) { $guides += " --only $Only --flow 0.2" }  # onceki oda calisilmadigi icin kosarak giris azaltilir
    if ($Focus) { $guides += " --focus $Focus --patience 750000" }
  }
  # Uzun bir odada rastgele tuslar denemelerin cogunu bozuyor, son calismada azaltilir
  $entropy = if ($Only) { '0.005' } else { '0.02' }
  @(
    '@echo off', 'title S301 egitim - kapatma', 'set PYTHONUTF8=1', "cd /d `"$root`"",
    ".venv\Scripts\python -u -m s301 train --route $route --unlock 0.7 --legs $legs --explore 0.7$paths$guides --entropy $entropy --learning-rate 0.00015 --envs $Copies --steps 30000000 --threads 8 --port 33021 --resume `"$resume`" --out runs\bolum1 --launch `"$game\Celeste.exe`" > runs\bolum1.log 2> runs\bolum1.err.log"
  ) | Set-Content $bat -Encoding Default
  Start-Process $bat -WindowStyle Minimized
}
function Stop-Training {
  Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -match '-m s301 (train|merge)' } |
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
function Copy-Code($from) { if (Test-Path "$from\yollar") { New-Item -ItemType Directory -Force "$root\yollar" | Out-Null; Copy-Item "$from\yollar\*.json" "$root\yollar\" -Force }; Copy-Item "$from\s301\*.py" "$root\s301\" -Force; Copy-Item "$from\mod\bin\S301Bridge.dll" $dll -Force }

# Current state, before anything is stopped
$found = Select-String -Path runs\bolum1.log -Pattern 'acik_oda\s*\|\s*(\d+)' | Select-Object -Last 1
if (-not $found) { throw 'Open room count not found in the log. Nothing was changed.' }
$legs = $found.Matches[0].Groups[1].Value
if ($Chapter2) { $legs = 1 }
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
  if ((Test-Path runs\bolum1.err.log) -and (Select-String -Path runs\bolum1.err.log -Pattern 'Traceback' -Quiet)) {
    # One hanging game is reopened by the training itself. Give up when it ended or had to reopen twice
    $alive = Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -match '-m s301 train' }
    if (-not $alive -or (Select-String -Path runs\bolum1.log -Pattern '\(([2-9]|\d\d)/\d+\)' -Quiet)) { break }
  }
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

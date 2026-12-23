param([string]$Out)
# Snapshot of every place outside the vault that an agent tool could touch.
$h = $env:USERPROFILE
$lines = New-Object System.Collections.Generic.List[string]
function Get-ShortHash($path) {
  $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256 -ErrorAction SilentlyContinue).Hash
  if ($hash) { $hash.Substring(0,12) } else { 'locked' }  # another program holds the file open
}
function Add-Dir($label, $path, $depth = 0) {
  if (-not (Test-Path -LiteralPath $path)) { $lines.Add("[$label] MISSING $path"); return }
  Get-ChildItem -LiteralPath $path -Force -Recurse -Depth $depth -ErrorAction SilentlyContinue | ForEach-Object {
    $hash = if (-not $_.PSIsContainer -and $_.Length -lt 5MB) { Get-ShortHash $_.FullName } else { '-' }
    $lines.Add("[$label] $($_.FullName) | $hash")
  }
}
Add-Dir 'home-top'     $h 0
Add-Dir 'localappdata' $env:LOCALAPPDATA 0
Add-Dir 'appdata'      $env:APPDATA 0
Add-Dir 'startup'      "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup" 1
Add-Dir 'startmenu'    "$env:APPDATA\Microsoft\Windows\Start Menu\Programs" 0
Add-Dir 'sendto'       "$env:APPDATA\Microsoft\Windows\SendTo" 0
Add-Dir 'desktop'      ([Environment]::GetFolderPath('Desktop')) 0
foreach ($d in '.claude','.codex','.gemini','.agents','.kiro','.omp','.pi','.config','.local') {
  $p = Join-Path $h $d
  if (Test-Path $p) {
    # top two levels, but skip bulky transcript/cache dirs' contents
    Get-ChildItem -LiteralPath $p -Force -Recurse -Depth 1 -ErrorAction SilentlyContinue |
      Where-Object { $_.FullName -notmatch '\\(projects|todos|shell-snapshots|statsig|cache|file-history|session-env|plugins)\\' } |
      ForEach-Object {
        $hash = if (-not $_.PSIsContainer -and $_.Length -lt 5MB) { Get-ShortHash $_.FullName } else { '-' }
        $lines.Add("[$d] $($_.FullName) | $hash")
      }
  } else { $lines.Add("[$d] MISSING") }
}
foreach ($f in '.claude.json','.gitconfig') {
  $p = Join-Path $h $f
  if (Test-Path $p) { $lines.Add("[file] $p | $(Get-ShortHash $p)") }
}
# Registry autoruns and user environment
foreach ($k in 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run','HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce') {
  $props = Get-ItemProperty $k -ErrorAction SilentlyContinue
  if ($props) { $props.PSObject.Properties | Where-Object Name -notlike 'PS*' | ForEach-Object { $lines.Add("[reg-run] $k $($_.Name) = $($_.Value)") } }
}
(Get-Item 'HKCU:\Environment').Property | ForEach-Object { $lines.Add("[env] $_ = " + (Get-ItemPropertyValue 'HKCU:\Environment' $_)) }
Get-ScheduledTask -ErrorAction SilentlyContinue | ForEach-Object { $lines.Add("[task] $($_.TaskPath)$($_.TaskName)") }
# Running python processes and listening ports
Get-CimInstance Win32_Process -Filter "Name like 'python%' or Name like 'pythonw%' or Name like 'py.exe'" | ForEach-Object { $lines.Add("[proc] $($_.ProcessId) $($_.CommandLine)") }
Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | ForEach-Object { $lines.Add("[listen] $($_.LocalAddress):$($_.LocalPort) pid=$($_.OwningProcess)") }
$lines | Sort-Object | Set-Content -LiteralPath $Out -Encoding utf8
"snapshot lines: $($lines.Count) -> $Out"

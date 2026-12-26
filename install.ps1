# Installs brain from its newest release (Windows):
#   irm https://raw.githubusercontent.com/LyeusV/brainDev/main/install.ps1 | iex
# Another folder than ~\brain: $env:BRAIN_DIR = 'D:\brain' before it.
# $env:BRAIN_NO_PATH = '1': leaves out the short `brain` command. Downloads go to a temporary folder that is removed at the end.
# Runs inside the user's own terminal (iex): no `exit`, it would close the window; `& { }` keeps every setting in here.
& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    $target = if ($env:BRAIN_DIR) { $env:BRAIN_DIR } else { Join-Path $HOME 'brain' }
    $target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($target)
    $api = if ($env:BRAIN_RELEASE_API) { $env:BRAIN_RELEASE_API } else { 'https://api.github.com/repos/LyeusV/brainDev/releases/latest' }

    $ok = $false
    # without Python, Windows has a python.exe that only opens the Store
    try { python -c 'import sys; sys.exit(sys.version_info < (3, 10))'; $ok = $LASTEXITCODE -eq 0 } catch { }
    if (-not $ok) { throw 'brain needs Python 3.10 or newer: winget install Python.Python.3.12, then a new terminal' }

    $tmp = Join-Path ([IO.Path]::GetTempPath()) "brainInstall-$([guid]::NewGuid().ToString('N'))"
    New-Item -ItemType Directory $tmp | Out-Null
    try {
        Write-Host 'downloading the newest brain ...'
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        $asset = (Invoke-RestMethod $api -UseBasicParsing).assets | Where-Object { $_.name -like '*.zip' } | Select-Object -First 1
        if (-not $asset) { throw 'the newest release has no zip' }
        Invoke-WebRequest $asset.browser_download_url -OutFile "$tmp\brain.zip" -UseBasicParsing
        # not Expand-Archive: Windows PowerShell does not load it while scripts are not allowed (the default)
        python -m zipfile -e "$tmp\brain.zip" "$tmp\source"
        if ($LASTEXITCODE -ne 0) { throw 'the download could not be unpacked' }
        $source = (Get-ChildItem "$tmp\source" -Directory | Select-Object -First 1).FullName
        python "$source\runtime\brain.py" init $target
        if ($LASTEXITCODE -ne 0) { throw 'brain was not installed, see above' }
    } finally {
        Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
    if (-not $env:BRAIN_NO_PATH -and -not (Get-Command brain -ErrorAction SilentlyContinue)) {
        python "$target\.brain\brain.py" path on
    }
}

# Gomi for Windows 10 and 11, in one line (press Win+R, or open PowerShell, and paste it):
#
#   powershell -c "irm https://raw.githubusercontent.com/zurgace/gomihyu/main/install.ps1 | iex"
#
# Puts Gomi and a Python of her own into %LOCALAPPDATA%\Gomihyu, so nothing needs an administrator. Installs
# Ollama, which runs her model, if it isn't there yet (its installer also installs for this user only). Adds
# her to the Start menu and the desktop, then opens her. Run the same line again to update: her Discord token
# (app\.env) and everything in app\data (her memory, diary, logs, your blocked words) are kept.
& {
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$Pbs = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261210'
$PbsTgz = 'cpython-3.12.16+20261210-x86_64-pc-windows-msvc-install_only_stripped.tar.gz'
$PbsSha = '5039be67784d9dbe0f4b91bca9a7031d1b0ad3b79cf36ce5798553fbdc3b41bb'  # AI-Melee pins the same one
$Archive = 'https://github.com/zurgace/gomihyu/archive/refs/heads/main.tar.gz'
$Model = 'gemma4:e4b'
$Dir = Join-Path $env:LOCALAPPDATA 'Gomihyu'
$App = Join-Path $Dir 'app'
$Py = Join-Path $Dir 'python\python.exe'
$Pyw = Join-Path $Dir 'python\pythonw.exe'
# Windows' own curl and tar (Windows 10 1803 and later): a Git or MSYS tar earlier in PATH reads C:\ as a host.
$Curl = Join-Path $env:SystemRoot 'System32\curl.exe'
$Tar = Join-Path $env:SystemRoot 'System32\tar.exe'
$Offline = 'the download failed. Check your internet connection, then run the same line again.'

function Say($text) { Write-Host $text -ForegroundColor Cyan }
function Fetch($url, $file) { & $Curl -fL --progress-bar -o $file $url; if ($LASTEXITCODE) { throw $Offline } }
function Up { try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 'http://127.0.0.1:11434' | Out-Null; $true } catch { $false } }

$tmp = Join-Path $env:TEMP "gomihyu-$([guid]::NewGuid())"
try {
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'this installer is for 64-bit Windows only.' }
    if (-not (Test-Path $Tar)) { throw 'this installer needs Windows 10 (version 1803 or later) or Windows 11.' }
    # Her files are in use while she runs, so an update can't replace them.
    if (Get-Process python, pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$Dir\python\*" }) {
        throw "she's already running. Right-click her icon in the system tray, choose Shut down, then run the same line again."
    }
    New-Item -ItemType Directory -Force $tmp, $App | Out-Null

    $stamp = Join-Path $Dir 'python\.gomi-build'
    if (-not (Test-Path $stamp) -or (Get-Content $stamp) -ne $PbsTgz) {
        Say "Downloading Gomi's own Python ..."
        Fetch "$Pbs/$PbsTgz" "$tmp\python.tar.gz"
        if ((Get-FileHash "$tmp\python.tar.gz" -Algorithm SHA256).Hash -ne $PbsSha) {
            throw "the Python download came out damaged (its checksum doesn't match). Run the same line again."
        }
        if (Test-Path "$Dir\python") { Remove-Item -Recurse -Force "$Dir\python" }
        & $Tar -xzf "$tmp\python.tar.gz" -C $Dir  # makes python\
        if ($LASTEXITCODE) { throw "couldn't unpack her Python (see above)." }
        Set-Content $stamp $PbsTgz
    }

    Say "Downloading Gomi into $App ..."
    Fetch $Archive "$tmp\gomi.tar.gz"
    & $Tar -tzf "$tmp\gomi.tar.gz" | Out-Null
    if ($LASTEXITCODE) { throw $Offline }
    # An update replaces her code (files the new version dropped go too), never .env or data\.
    Get-ChildItem -Force $App | Where-Object { $_.Name -notin '.env', 'data' } | Remove-Item -Recurse -Force
    & $Tar -xzf "$tmp\gomi.tar.gz" -C $App --strip-components=1
    if ($LASTEXITCODE) { throw "couldn't unpack Gomi's files (see above)." }

    # Before the big downloads (her Python's packages, Ollama, her model): does she fit the graphics card?
    Push-Location $App
    try { & $Py -m gomi.gpu } finally { Pop-Location }
    if ($LASTEXITCODE -eq 1 -and (Read-Host 'Install anyway? [y/N]') -notmatch '^[yY]') {
        throw "stopped. To remove what was downloaded, delete the folders $App and $Dir\python."
    }

    Say 'Installing what she needs (about 100 MB) ...'
    & $Py -m pip install -q --disable-pip-version-check --no-warn-script-location -r "$App\requirements.txt"
    if ($LASTEXITCODE) { throw 'installing her Python packages failed (see above). Check your internet connection, then run the same line again.' }

    # Full path: an Ollama installed a moment ago isn't on this window's PATH yet.
    $Ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    $onPath = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if ($onPath) { $Ollama = $onPath.Source }
    if (-not (Up)) {
        $ollamaApp = Join-Path (Split-Path $Ollama) 'ollama app.exe'
        if (Test-Path $Ollama) {
            if (Test-Path $ollamaApp) { Start-Process $ollamaApp }  # installed but not running: start it as the Start menu does
        } else {
            Say 'Installing Ollama, which runs her model ...'
            Fetch 'https://ollama.com/download/OllamaSetup.exe' "$tmp\OllamaSetup.exe"
            # Inno Setup's silent flags; it installs for this user and starts Ollama when done.
            Start-Process -Wait "$tmp\OllamaSetup.exe" '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'
        }
    }
    $tries = 0
    while (-not (Up)) {
        if (++$tries -gt 60) { throw "Ollama isn't running. Open Ollama from the Start menu, then run the same line again." }
        Start-Sleep 1
    }
    if (-not ((Invoke-RestMethod 'http://127.0.0.1:11434/api/tags').models | Where-Object { $_.name -eq $Model })) {
        Say "Downloading her model, $Model. It's big, so this takes a while ..."
        if (Test-Path $Ollama) {
            & $Ollama pull $Model
            if ($LASTEXITCODE) { throw "her model's download failed (see above). Check your internet connection, then run the same line again." }
        } else {  # Ollama in Docker has no ollama.exe here, only its web API
            Say "(No progress shows until it's done: Ollama runs without its program here, as in Docker.)"
            $ask = ConvertTo-Json @{ model = $Model; stream = $false }
            $said = try { Invoke-RestMethod -Method Post 'http://127.0.0.1:11434/api/pull' -Body $ask } catch { $_ }
            if ($said.status -ne 'success') { throw "her model's download failed ($said). Check your internet connection, then run the same line again." }
        }
    }

    $ico = Join-Path $Dir 'gomi.ico'  # outside app\, which an update empties
    & $Py -c 'import sys; from PIL import Image; Image.open(sys.argv[1]).save(sys.argv[2])' "$App\gomi\icon.png" $ico
    $shell = New-Object -ComObject WScript.Shell
    $links = foreach ($place in 'Programs', 'Desktop') {
        $lnk = Join-Path ([Environment]::GetFolderPath($place)) 'Gomi.lnk'
        $s = $shell.CreateShortcut($lnk)
        $s.TargetPath = $Pyw
        $s.Arguments = '-m gomi.tray'
        $s.WorkingDirectory = $App
        $s.IconLocation = $ico
        $s.Description = 'Gomihyu, the Discord bot, in the system tray'
        $s.Save()
        $lnk
    }

    Say 'Gomi is installed: open her from the Start menu or the desktop.'
    Say 'Opening her now: her icon is in the system tray (by the clock), and the first time she asks for her Discord bot token.'
    Start-Process $Pyw '-m', 'gomi.tray' -WorkingDirectory $App
    $gone = (@($App, "$Dir\python", $ico) + $links | ForEach-Object { "`"$_`"" }) -join ', '
    Write-Host "Gomi lives in $App. To remove her, run in PowerShell: Remove-Item -Recurse -Force $gone (and her model: ollama rm $Model)"
} catch {
    Write-Host "`nGomi: $($_.Exception.Message)" -ForegroundColor Red
} finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
Read-Host 'Press Enter to close'  # a window opened with Win+R closes as soon as this ends
}

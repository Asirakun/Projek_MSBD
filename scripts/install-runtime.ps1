# Run from an administrator PowerShell. Does not restart Windows or accept Docker terms.
[CmdletBinding()]
param([string]$RuntimeRoot = 'D:\CrossTickRuntime')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$RuntimeRoot = [IO.Path]::GetFullPath($RuntimeRoot)
if ([IO.Path]::GetPathRoot($RuntimeRoot) -ne 'D:\') {
    throw 'RuntimeRoot harus berada di drive D sesuai kebutuhan penyimpanan proyek.'
}
New-Item -ItemType Directory -Force -Path $RuntimeRoot | Out-Null
$statusPath = Join-Path $RuntimeRoot 'install-status.json'
function Write-InstallStatus([string]$State, [string]$Detail) {
    @{ state = $State; detail = $Detail; updated = (Get-Date).ToString('o') } |
        ConvertTo-Json | Set-Content -LiteralPath $statusPath -Encoding UTF8
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Buka PowerShell sebagai Administrator, lalu jalankan .\scripts\install-runtime.ps1.'
}
$installerDirectory = Join-Path $RuntimeRoot 'installers'
$temporaryDirectory = Join-Path $RuntimeRoot 'temp'
New-Item -ItemType Directory -Force -Path $installerDirectory,$temporaryDirectory | Out-Null
$previousTemp, $previousTmp = $env:TEMP, $env:TMP
$env:TEMP, $env:TMP = $temporaryDirectory, $temporaryDirectory
Start-Transcript -Path (Join-Path $RuntimeRoot 'install.log') -Append | Out-Null
try {
    if ((Get-PSDrive D).Free -lt 15GB) { throw 'Drive D memerlukan sedikitnya 15 GB kosong untuk runtime dan image awal.' }
    if ((Get-PSDrive C).Free -lt 2GB) { throw 'Windows memerlukan setidaknya 2 GB ruang C untuk komponen sistem WSL.' }
    # Keep the VM swap off C as well. Preserve other WSL settings and keep a backup.
    $wslConfigPath = Join-Path $env:USERPROFILE '.wslconfig'
    $swapSetting = 'swapFile=' + ((Join-Path $RuntimeRoot 'wsl-swap.vhdx').Replace('\','\\'))
    if (Test-Path -LiteralPath $wslConfigPath) {
        $wslConfiguration = Get-Content -LiteralPath $wslConfigPath -Raw
        Copy-Item -LiteralPath $wslConfigPath -Destination (Join-Path $RuntimeRoot ('.wslconfig.before-' + (Get-Date -Format yyyyMMddHHmmss)))
        $wslSection = [regex]::new('(?ims)(^\[wsl2\][^\r\n]*\r?\n)(.*?)(?=^\[|\z)')
        if ($wslSection.IsMatch($wslConfiguration)) {
            $wslConfiguration = $wslSection.Replace($wslConfiguration, {
                param($match)
                $section = $match.Groups[2].Value
                if ($section -match '(?im)^\s*swapFile\s*=') {
                    $section = [regex]::Replace($section, '(?im)^\s*swapFile\s*=.*$', $swapSetting)
                } else { $section += "`r`n$swapSetting`r`n" }
                $match.Groups[1].Value + $section
            })
        } else { $wslConfiguration += "`r`n[wsl2]`r`n$swapSetting`r`n" }
    } else { $wslConfiguration = "[wsl2]`r`nmemory=4GB`r`nswap=2GB`r`n$swapSetting`r`n" }
    [IO.File]::WriteAllText($wslConfigPath, $wslConfiguration)
    Write-InstallStatus 'installing_wsl' 'WSL runtime only; no Ubuntu distribution; no automatic restart.'
    & wsl.exe --install --no-distribution --no-launch --web-download
    if ($LASTEXITCODE -notin @(0, 3010)) { throw "Instalasi WSL gagal (exit $LASTEXITCODE)." }

    # Pinned official Docker release; verify its winget-published hash before executing.
    Write-InstallStatus 'downloading_docker' 'Docker Desktop 4.100.1; installer and temporary files on D.'
    $installerPath = Join-Path $installerDirectory 'Docker-Desktop-4.100.1.exe'
    $expectedHash = '98B24FD6F56313899953CA4D2ED05645D69963B598143B75C6585FA4F7F639B2'
    if (-not (Test-Path -LiteralPath $installerPath) -or (Get-FileHash -LiteralPath $installerPath -Algorithm SHA256).Hash -ne $expectedHash) {
        & curl.exe --fail --location --retry 2 --output $installerPath 'https://desktop.docker.com/win/main/amd64/247138/Docker%20Desktop%20Installer.exe'
        if ($LASTEXITCODE -ne 0) { throw 'Unduhan Docker gagal.' }
    }
    if ((Get-FileHash -LiteralPath $installerPath -Algorithm SHA256).Hash -ne $expectedHash) { throw 'Checksum installer Docker tidak sesuai; installer tidak dijalankan.' }
    Write-InstallStatus 'installing_docker' 'Application and WSL disks on D; Docker terms must be accepted by the user.'
    $dockerDirectory = Join-Path $RuntimeRoot 'Docker'
    $dataDirectory = Join-Path $RuntimeRoot 'DockerData'
    $installation = Start-Process -FilePath $installerPath -ArgumentList @('install','--quiet','--backend=wsl-2','--no-windows-containers',('--installation-dir="' + $dockerDirectory + '"'),('--wsl-default-data-root="' + $dataDirectory + '"')) -Wait -PassThru -WindowStyle Hidden
    if ($installation.ExitCode -notin @(0, 3010)) { throw "Installer Docker gagal (exit $($installation.ExitCode))." }
    Write-InstallStatus 'installed' 'Open Docker Desktop, accept its terms, and restart Windows if prompted; then run start.ps1.'
    Write-Host 'Docker terpasang di D. Buka Docker Desktop dan tinjau ketentuannya; restart jika diminta Windows.'
} catch {
    Write-InstallStatus 'failed' $_.Exception.Message
    throw
} finally {
    Stop-Transcript | Out-Null
    $env:TEMP, $env:TMP = $previousTemp, $previousTmp
}

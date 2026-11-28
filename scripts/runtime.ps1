# Shared Docker lookup. Paths include the installation selected for this computer.
function Invoke-CrossTickDocker {
    param([string]$Executable, [string[]]$Arguments)
    # Windows PowerShell 5 can turn ordinary native stderr progress into a terminating
    # NativeCommandError under Stop. Exit status, not stderr text, determines success.
    $ErrorActionPreference = 'Continue'
    $previousPath, $previousTemp, $previousTmp = $env:PATH, $env:TEMP, $env:TMP
    $taskTemp = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\.data\temp'))
    New-Item -ItemType Directory -Path $taskTemp -Force -ErrorAction Stop | Out-Null
    try {
        # A terminal opened before Docker installation can miss its credential helper.
        $env:PATH = (Split-Path -Parent $Executable) + [IO.Path]::PathSeparator + $previousPath
        $env:TEMP, $env:TMP = $taskTemp, $taskTemp
        & $Executable @Arguments 2>&1 | ForEach-Object { Write-Host $_.ToString() }
        return $LASTEXITCODE
    } finally {
        $env:PATH, $env:TEMP, $env:TMP = $previousPath, $previousTemp, $previousTmp
    }
}

function Find-CrossTickDocker {
    $command = Get-Command docker -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    foreach ($candidate in @('D:\CrossTickRuntime\Docker\resources\bin\docker.exe', 'C:\Program Files\Docker\Docker\resources\bin\docker.exe', (Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin\docker.exe'))) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    throw 'Docker belum terpasang. Jalankan .\scripts\install-runtime.ps1 dari PowerShell Administrator.'
}

function Assert-CrossTickStorage {
    $settingsPath = Join-Path $env:APPDATA 'Docker\settings-store.json'
    if (Test-Path -LiteralPath $settingsPath) {
        $desktopSettings = Get-Content -LiteralPath $settingsPath -Raw | ConvertFrom-Json
        if ($desktopSettings.dataFolder -and [IO.Path]::GetPathRoot($desktopSettings.dataFolder) -ne 'D:\') {
            throw 'Disk Docker masih di luar drive D. Pindahkan Disk image location ke D:\CrossTickRuntime\DockerData melalui Docker Desktop > Settings > Resources > Advanced sebelum menarik image.'
        }
    }
    $defaultDiskPath = Join-Path $env:LOCALAPPDATA 'Docker\wsl'
    if ((Test-Path -LiteralPath $defaultDiskPath) -and (Get-ChildItem -LiteralPath $defaultDiskPath -Recurse -Filter *.vhdx -ErrorAction SilentlyContinue)) {
        throw 'Ada virtual disk Docker di drive profil pengguna. Verifikasi Disk image location di Docker Desktop sebelum startup agar data tetap di D.'
    }
    if (-not (Test-Path -LiteralPath 'D:\CrossTickRuntime\DockerData\disk\docker_data.vhdx')) {
        if (-not $desktopSettings.dataFolder -or [IO.Path]::GetPathRoot($desktopSettings.dataFolder) -ne 'D:\') {
            throw 'Lokasi virtual disk Docker di D belum terverifikasi. Periksa Docker Desktop > Settings > Resources > Advanced.'
        }
    }
}

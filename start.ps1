[CmdletBinding()]
param([ValidateRange(1024,65535)][int]$Port = 8000)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'scripts\runtime.ps1')
$dockerExecutable = Find-CrossTickDocker
Assert-CrossTickStorage

if ((Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('info','--format','{{.OSType}}')) -ne 0) { throw 'Docker engine belum aktif. Buka Docker Desktop dan tunggu Running; restart jika WSL memintanya.' }
if ((Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('compose','version','--short')) -ne 0) { throw 'Docker Compose v2 diperlukan.' }

if (-not (Test-Path -LiteralPath '.env')) {
    $secretBytes = New-Object byte[] 32
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $generator.GetBytes($secretBytes) } finally { $generator.Dispose() }
    $databasePassword = -join ($secretBytes | ForEach-Object { $_.ToString('x2') })
    $configuration = (Get-Content -LiteralPath '.env.example' -Raw).Replace('crypto_local_dev', $databasePassword)
    [IO.File]::WriteAllText((Join-Path $PSScriptRoot '.env'), $configuration)
    Write-Host '.env dibuat dengan kata sandi database acak. Simpan file ini bersama backup.'
}

$previousPort = $env:API_PORT
if (Test-Path -LiteralPath '.venv\Scripts\python.exe') {
    & '.\.venv\Scripts\python.exe' -m scripts.prepare_extensions
    if ($LASTEXITCODE -ne 0) { throw 'Persiapan konfigurasi modul gagal.' }
} else {
    throw 'Jalankan uv sync --frozen terlebih dahulu untuk menyiapkan konfigurasi modul tambahan.'
}
try {
    $env:API_PORT = "$Port"
    # Keep resolved configuration (including credentials) in memory only.
    $resolved = & $dockerExecutable compose config --format json
    if ($LASTEXITCODE -ne 0) { throw 'Konfigurasi Compose tidak valid.' }
    $composeSettings = ($resolved -join "`n") | ConvertFrom-Json
    if ($composeSettings.services.api.environment.APP_MODE -ne 'live' -or $composeSettings.services.api.environment.DATA_SOURCE -ne 'exchange') {
        throw 'Startup live memerlukan APP_MODE=live dan DATA_SOURCE=exchange. Periksa .env dan environment terminal.'
    }
    Write-Host "Memulai pipeline data bursa di http://127.0.0.1:$Port ..."
    $buildExit = Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('compose','build','api')
    if ($buildExit -ne 0) { throw 'Build image aplikasi gagal.' }
    $upExit = Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('compose','up','--no-build','--detach','--wait','--wait-timeout','180')
    if ($upExit -ne 0) {
        throw 'Pipeline belum siap. Periksa docker compose logs --tail 60 dan jalankan docker compose exec api python -m scripts.check_feeds. Data tidak diubah menjadi simulasi.'
    }
    $verifyExit = Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('compose','exec','-T','api','python','-m','scripts.verify_pipeline','--base-url','http://127.0.0.1:8000')
    if ($verifyExit -ne 0) { throw 'Verifikasi alur data gagal. Periksa keluaran verifikasi sebelum menggunakan dashboard.' }
    Write-Host "Pipeline live terverifikasi: http://127.0.0.1:$Port"
    $extensionExit = Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('compose','exec','-T','api','python','-m','scripts.verify_extensions')
    if ($extensionExit -ne 0) { throw 'Modul MongoDB/transaksi belum siap; lihat hasil verifikasi modul.' }
    Write-Host 'Berita aktual memerlukan token CryptoPanic. Periksa news_live_verified pada hasil di atas.'
    Write-Host 'Hentikan dengan .\stop.ps1. Database tetap disimpan.'
} finally {
    $env:API_PORT = $previousPort
}

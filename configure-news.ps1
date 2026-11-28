$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'scripts\runtime.ps1')
$dockerExecutable = Find-CrossTickDocker
& '.\.venv\Scripts\python.exe' -c "from crypto.config import get_settings; s = get_settings(); raise SystemExit(0 if s.news_provider == 'coindesk' or s.cryptopanic_auth_token.get_secret_value().strip() else 1)"
if ($LASTEXITCODE -ne 0) { throw 'Periksa NEWS_PROVIDER dan token CryptoPanic jika penyedia tersebut dipilih.' }
$address = & $dockerExecutable compose port api 8000 2>$null
$previousPort = $env:API_PORT
try {
    if ($address -match ':(\d+)$') { $env:API_PORT = $Matches[1] }
    if ((Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('compose','up','--no-build','--no-deps','--detach','--force-recreate','news-producer','api')) -ne 0) { throw 'Konfigurasi berita gagal dimuat ulang.' }
} finally {
    $env:API_PORT = $previousPort
}
Write-Host 'Konfigurasi penyedia berita sudah dibaca ulang. Periksa hasilnya dengan:'
Write-Host '.\check-modules.ps1 -RequireNews'

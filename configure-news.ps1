$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'scripts\runtime.ps1')
$dockerExecutable = Find-CrossTickDocker
& '.\.venv\Scripts\python.exe' -c "from crypto.config import get_settings; raise SystemExit(0 if get_settings().cryptopanic_auth_token.get_secret_value().strip() else 1)"
if ($LASTEXITCODE -ne 0) { throw 'Isi CRYPTOPANIC_AUTH_TOKEN pada .env terlebih dahulu. Jangan kirim token lewat chat.' }
if ((Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('compose','up','--no-build','--no-deps','--detach','--force-recreate','news-producer')) -ne 0) { throw 'Worker berita gagal dibuat ulang.' }
Write-Host 'Konfigurasi token sudah dibaca ulang. Tunggu 20 detik lalu jalankan:'
Write-Host '.\check-modules.ps1 -RequireNews'

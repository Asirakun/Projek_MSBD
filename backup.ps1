[CmdletBinding()]
param([string]$BackupDirectory = (Join-Path $PSScriptRoot '.data\backups'))
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'scripts\runtime.ps1')
$dockerExecutable = Find-CrossTickDocker
$BackupDirectory = [IO.Path]::GetFullPath($BackupDirectory)
if ([IO.Path]::GetPathRoot($BackupDirectory) -ne 'D:\') { throw 'Simpan backup di drive D.' }
$destination = Join-Path $BackupDirectory (Get-Date -Format 'yyyyMMdd-HHmmss-fff')
New-Item -ItemType Directory -Path $destination -Force | Out-Null
$archive = '/tmp/crosstick-' + (Get-Date -Format 'yyyyMMddHHmmssfff') + '.dump'
$dump = 'pg_dump --username="$POSTGRES_USER" --dbname="$POSTGRES_DB" --format=custom --file=' + $archive
if ((Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('compose','exec','-T','timescaledb','sh','-c',$dump)) -ne 0) { throw 'pg_dump gagal; backup belum lengkap.' }
if ((Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('compose','exec','-T','timescaledb','pg_restore','--list',$archive)) -ne 0) { throw 'Arsip tidak valid.' }
if ((Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('compose','cp',('timescaledb:' + $archive),(Join-Path $destination 'timescale.dump'))) -ne 0) { throw 'Penyalinan arsip gagal.' }
if (Test-Path -LiteralPath '.env') { Copy-Item -LiteralPath '.env' -Destination (Join-Path $destination '.env') }
$publishedAddress = & $dockerExecutable compose port api 8000
if ($LASTEXITCODE -ne 0 -or -not $publishedAddress) { throw 'Port API yang sedang berjalan tidak ditemukan; ekspor threshold belum selesai.' }
$apiAddress = 'http://' + ($publishedAddress | Select-Object -First 1).Trim()
$catalog = Invoke-RestMethod -Uri ($apiAddress + '/api/assets') -TimeoutSec 10
$thresholds = @{}
foreach ($asset in $catalog.assets) { $thresholds[$asset.symbol] = Invoke-RestMethod -Uri ($apiAddress + '/api/settings?symbol=' + $asset.symbol) -TimeoutSec 10 }
$thresholds | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $destination 'thresholds.json') -Encoding UTF8
Get-FileHash -LiteralPath (Join-Path $destination 'timescale.dump') -Algorithm SHA256 |
    Select-Object Algorithm,Hash | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $destination 'checksum.json') -Encoding UTF8
Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('compose','exec','-T','timescaledb','rm','-f',$archive) | Out-Null
Write-Host "Backup dibuat dan daftar arsip diverifikasi: $destination"
Write-Host 'Backup memuat .env; simpan privat. Uji restore pada database terpisah sebelum upgrade.'

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'scripts\runtime.ps1')
$dockerExecutable = Find-CrossTickDocker
if ((Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments @('compose','stop','--timeout','15')) -ne 0) { throw 'Sebagian service gagal dihentikan. Periksa docker compose ps.' }
Write-Host 'Pipeline dihentikan. Container, image dan volume database dipertahankan.'

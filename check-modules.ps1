param([switch]$RequireNews)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'scripts\runtime.ps1')
$dockerExecutable = Find-CrossTickDocker
$arguments = @('compose','exec','-T','api','python','-m','scripts.verify_extensions')
if ($RequireNews) { $arguments += '--require-news' }
$result = Invoke-CrossTickDocker -Executable $dockerExecutable -Arguments $arguments
exit $result

param([int]$Port = 8000)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot '.cache\uv'
$env:APP_MODE = 'demo'
Write-Host "CrossTick demo: http://127.0.0.1:$Port"
if (Test-Path -LiteralPath '.venv\Scripts\python.exe') {
    & '.\.venv\Scripts\python.exe' -m uvicorn backend.app:app --host 127.0.0.1 --port $Port --timeout-graceful-shutdown 8
} elseif (Get-Command uv -ErrorAction SilentlyContinue) {
    uv run --frozen --python 3.12 python -m uvicorn backend.app:app --host 127.0.0.1 --port $Port --timeout-graceful-shutdown 8
} else {
    Write-Error 'Install uv atau Python 3.12, kemudian ikuti README.md.'
}

$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    docker compose up -d --build --wait --wait-timeout 120
    if ($LASTEXITCODE -ne 0) { throw '请确认 Docker Desktop 正在运行，并检查 docker compose logs --tail 60 的输出。' }
    $endpoint = (docker compose port web 80).Trim()
    $url = "http://$endpoint"
    $ready = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 10
    if (-not $ready.ok) { throw 'API health check failed.' }
    Write-Output "折页工作台  $url"
    Write-Output "接口文档    $url/api/docs"
} finally {
    Pop-Location
}

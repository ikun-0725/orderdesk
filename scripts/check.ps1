param([switch]$Browser)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $stack = if ($Browser) {
        @('-p','orderdesk-e2e','-f','compose.yaml','-f','compose.e2e.yaml')
    } else {
        @('-p','orderdesk-check','-f','compose.test.yaml')
    }
    $existing = docker compose @stack ps -a -q
    if ($LASTEXITCODE -ne 0) { throw '无法检查测试环境，请确认 Docker Desktop 和 Compose 配置。' }
    if ($existing) { throw '同名测试容器已存在，请先核对是否有其他测试正在运行。' }
    if ($Browser) {
        try {
            docker compose @stack up -d --build --wait --wait-timeout 120
            if ($LASTEXITCODE -ne 0) { throw '浏览器测试服务未就绪。' }
            if (-not (Test-Path -LiteralPath 'frontend/node_modules/.bin/playwright.cmd')) {
                npm.cmd --prefix frontend ci --no-audit --no-fund
                if ($LASTEXITCODE -ne 0) { throw '前端依赖安装失败。' }
            }
            npm.cmd --prefix frontend run test:e2e
            if ($LASTEXITCODE -ne 0) { throw '浏览器测试失败，请检查 frontend/test-results。' }
        } finally {
            docker compose @stack down
            if ($LASTEXITCODE) { Write-Warning '临时测试容器未完全关闭，请检查 Docker Desktop。' }
        }
    } else {
        try {
            docker compose @stack up --build --abort-on-container-exit --exit-code-from tests
            if ($LASTEXITCODE -ne 0) { throw '请在 tests 日志查找首条迁移错误、FAILED 或 Traceback。' }
        } finally {
            docker compose @stack down
            if ($LASTEXITCODE) { Write-Warning '临时测试容器未完全关闭，请检查 Docker Desktop。' }
        }
    }
} finally {
    Pop-Location
}

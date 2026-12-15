param([switch]$Browser)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    if ($Browser) {
        $stack = @('-p','orderdesk-e2e','-f','compose.yaml','-f','compose.e2e.yaml')
        # 每次运行前重建独立测试环境，避免上次数据影响断言。
        docker compose @stack down
        if ($LASTEXITCODE -ne 0) { throw '无法准备独立的端到端测试环境。' }
        try {
            docker compose @stack up -d --build --wait --wait-timeout 120
            if ($LASTEXITCODE -ne 0) { throw 'E2E services failed to start.' }
            if (-not (Test-Path -LiteralPath 'frontend/node_modules/.bin/playwright.cmd')) {
                npm.cmd --prefix frontend ci --no-audit --no-fund
                if ($LASTEXITCODE -ne 0) { throw '前端依赖安装失败。' }
            }
            npm.cmd --prefix frontend run test:e2e
            if ($LASTEXITCODE -ne 0) { throw '浏览器测试失败，请检查 frontend/test-results。' }
        } finally {
            docker compose @stack down
        }
    } else {
        $stack = @('-p','orderdesk-check','-f','compose.test.yaml')
        try {
            docker compose @stack up --build --abort-on-container-exit --exit-code-from tests
            if ($LASTEXITCODE -ne 0) { throw '数据库迁移或后端测试失败。' }
        } finally {
            docker compose @stack down
        }
    }
} finally {
    Pop-Location
}
